"""Build the Arabic 2002 verification queue from the page index.

The Arabic 2002 source is an image-only scan of an unverified reference,
so nothing here can compare dots: what this script builds is the
worklist that says *where a human should look*.  Candidate dots stay
null, every row keeps ``CURRENT_PLACEHOLDER``, and the page index it
consumes carries ``ocr_used: false`` because no OCR engine reads this
document.  It writes only under ``source_material/review/`` and never
touches ``standards/`` — promotion stays a one-entry, named-reviewer
act through ``scripts/promote_verified.py``.

Three files come out of a run:

=============================== ==============================================
``arabic_2002_verification_queue``  every placeholder row with a page pointer
``arabic_2002_verification_queue``  the same records as a CSV for spreadsheets
``arabic_2002_batches``            the AR-BATCH rollup with counts
=============================== ==============================================

Usage::

    python scripts/review_arabic_2002.py            # rebuild the queue
    python scripts/review_arabic_2002.py --check    # fail if it would change
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.review import (  # noqa: E402
    ARABIC_DATASET_STATES,
    ARABIC_REVIEW_STATUSES,
    build_arabic_queue,
    csv_text,
    json_text,
)

__all__ = ["main", "build_all", "render_documents", "load_arabic_rows"]

STANDARDS_DIR = REPO_ROOT / "standards" / "arabic_2002"
REVIEW_DIR = REPO_ROOT / "source_material" / "review"
PAGE_INDEX_PATH = REVIEW_DIR / "arabic_2002_page_index.json"

#: Files that describe the dataset rather than holding entries.
META_FILES = frozenset({"metadata.json", "standard.json"})

QUEUE_COLUMNS = (
    "entry_id", "arabic_symbol", "category", "source_page", "source_section",
    "candidate_dots", "candidate_braille", "dataset_state", "review_status",
    "current_dots", "current_braille", "current_verification", "extraction_method",
    "confidence", "batch_id", "reviewer", "review_date", "discrepancy", "notes",
)


def load_arabic_rows() -> list[tuple[str, dict]]:
    """Every Arabic 2002 entry as ``(table, entry)`` pairs.

    Table-level ``category`` is copied onto rows that do not carry
    their own, so a queue record never has to guess which dataset a
    row belongs to.
    """
    rows: list[tuple[str, dict]] = []
    for path in sorted(STANDARDS_DIR.glob("*.json")):
        if path.name in META_FILES:
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        table = str(payload.get("table") or path.stem)
        table_category = payload.get("category")
        for entry in payload.get("symbols", []):
            row = dict(entry)
            row.setdefault("category", table_category)
            rows.append((table, row))
    return rows


def load_page_index() -> dict:
    """The committed page index this queue is built from."""
    if not PAGE_INDEX_PATH.is_file():
        raise SystemExit(
            f"error: {PAGE_INDEX_PATH} not found; run scripts/index_arabic_2002.py first"
        )
    return json.loads(PAGE_INDEX_PATH.read_text(encoding="utf-8"))


def build_batches_document(queue: dict) -> dict:
    """Roll the Arabic queue's batches up with category and status counts."""
    records = queue["records"]
    batches: list[dict] = []
    for batch in queue["batches"]:
        members = [r for r in records if r["batch_id"] == batch["batch_id"]]
        status_counts = {name: 0 for name in ARABIC_REVIEW_STATUSES}
        category_counts: dict[str, int] = {}
        for member in members:
            status_counts[member["review_status"]] += 1
            category_counts[member["category"]] = (
                category_counts.get(member["category"], 0) + 1
            )
        batches.append({
            **batch,
            "queued_rows": len(members),
            "by_review_status": status_counts,
            "by_category": category_counts,
            "entry_ids": [member["entry_id"] for member in members],
        })
    return {
        "generated_by": "scripts/review_arabic_2002.py",
        "standard": queue["standard"],
        "source_id": queue["source_id"],
        "note": (
            "Batches follow the document's own sections, taken from the "
            "page index: a batch is a unit of human work, not of approval. "
            "reviewer and review_date stay null until the batch is actually "
            "worked, and rows inside it are promoted one at a time through "
            "scripts/promote_verified.py. Nothing on this page is evidence "
            "of the dots — the cells have not been transcribed."
        ),
        "counts": {
            "batches": len(batches),
            "queued_rows": len(records),
            "by_category": _count_by(records, "category"),
            "by_review_status": {
                name: sum(1 for r in records if r["review_status"] == name)
                for name in ARABIC_REVIEW_STATUSES
            },
            "dataset_states": _count_by(records, "dataset_state"),
        },
        "batches": batches,
    }


def _count_by(records: Sequence[dict], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        value = str(record.get(key))
        counts[value] = counts.get(value, 0) + 1
    return counts


def _queue_rows(queue: dict) -> list[dict]:
    rows: list[dict] = []
    for record in queue["records"]:
        current = record.get("current_project_value") or {}
        rows.append({
            "entry_id": record["entry_id"] or "",
            "arabic_symbol": record["arabic_symbol"],
            "category": record["category"],
            "source_page": record["source_page"]
            if record["source_page"] is not None else "",
            "source_section": record.get("source_section") or "",
            "candidate_dots": record["candidate_dots"]
            if record["candidate_dots"] is not None else "",
            "candidate_braille": record["candidate_braille_unicode"] or "",
            "dataset_state": record["dataset_state"],
            "review_status": record["review_status"],
            "current_dots": current.get("dots") if current.get("dots") else "",
            "current_braille": current.get("braille") or "",
            "current_verification": current.get("verification") or "",
            "extraction_method": record["extraction_method"],
            "confidence": record["confidence"],
            "batch_id": record["batch_id"] or "",
            "reviewer": record.get("reviewer") or "",
            "review_date": record.get("review_date") or "",
            "discrepancy": record["discrepancy"],
            "notes": record["notes"],
        })
    return rows


def build_all() -> tuple[dict[str, dict], dict[str, tuple[Sequence[dict], Sequence[str]]]]:
    """Build every workpaper: JSON documents and CSV row/column specs."""
    page_index = load_page_index()
    rows = load_arabic_rows()
    if not rows:
        raise SystemExit(f"error: no Arabic 2002 entries found under {STANDARDS_DIR}")

    queue = build_arabic_queue(rows, page_index)
    batches = build_batches_document(queue)

    json_docs: dict[str, dict] = {
        "arabic_2002_verification_queue.json": queue,
        "arabic_2002_batches.json": batches,
    }
    csv_docs: dict[str, tuple[Sequence[dict], Sequence[str]]] = {
        "arabic_2002_verification_queue.csv": (_queue_rows(queue), QUEUE_COLUMNS),
    }
    return json_docs, csv_docs


def render_documents(
    json_docs: dict[str, dict],
    csv_docs: dict[str, tuple[Sequence[dict], Sequence[str]]],
) -> dict[str, str]:
    """Render every workpaper to the exact text it would have on disk."""
    rendered = {name: json_text(payload) for name, payload in json_docs.items()}
    for name, (rows, columns) in csv_docs.items():
        rendered[name] = csv_text(rows, columns)
    return rendered


def _print_summary(
    json_docs: dict[str, dict],
    rendered: dict[str, str],
    page_index: dict,
    out_dir: Path,
) -> None:
    queue = json_docs["arabic_2002_verification_queue.json"]
    batches = json_docs["arabic_2002_batches.json"]
    counts = queue["counts"]

    print("ARABIC 2002 VERIFICATION QUEUE")
    print("=" * 72)
    print(f"  source            : {page_index['source_file']}")
    print(f"  authority         : {page_index['source_authority']} "
          f"(not a standard: cannot verify anything)")
    print(f"  pages indexed     : {counts['pages_indexed']} "
          f"({counts['braille_table_pages']} carry a braille table)")
    print(f"  ocr used          : no (image-only scan; no OCR engine reads these dots)")
    print()
    print(f"  QUEUE ({counts['queued']} rows)")
    for name in ARABIC_REVIEW_STATUSES:
        print(f"    {name:24} {counts['by_review_status'][name]:4}")
    print()
    print("  BY CATEGORY")
    for category, count in sorted(batches["counts"]["by_category"].items()):
        print(f"    {category:24} {count:4}")
    print()
    print("  DATASET STATE (this queue never changes it)")
    for state in ARABIC_DATASET_STATES:
        print(f"    {state:24} {batches['counts']['dataset_states'].get(state, 0):4}")
    print()
    print("  BATCHES")
    for batch in batches["batches"]:
        print(f"    {batch['batch_id']}  pages {batch['page_range']:8} "
              f"{batch['queued_rows']:4}  {batch['title']}")
    print()
    for name in sorted(rendered):
        print(f"wrote {out_dir / name}")
    print()
    print("  Candidate dots are null because no page has been transcribed, and")
    print("  every row stays CURRENT_PLACEHOLDER: this queue says where to")
    print("  look, never what the source says. Promotion happens one entry at")
    print("  a time via scripts/promote_verified.py.")


def main(argv: list[str | None] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the queue on disk differs from a fresh build.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Directory to write into (default: source_material/review).",
    )
    args = parser.parse_args(argv)

    out_dir = REVIEW_DIR
    if args.out:
        out_dir = Path(args.out)
        if not out_dir.is_absolute():
            out_dir = REPO_ROOT / out_dir

    json_docs, csv_docs = build_all()
    rendered = render_documents(json_docs, csv_docs)

    if args.check:
        stale = [
            name
            for name, text in sorted(rendered.items())
            if not (out_dir / name).is_file()
            or (out_dir / name).read_text(encoding="utf-8") != text
        ]
        if stale:
            for name in stale:
                print(f"error: {out_dir / name} is stale", file=sys.stderr)
            return 1
        print("the Arabic 2002 verification queue is current")
        return 0

    for name, text in sorted(rendered.items()):
        path = out_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")

    _print_summary(json_docs, rendered, load_page_index(), out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
