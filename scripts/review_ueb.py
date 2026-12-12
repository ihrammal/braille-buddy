"""Build the UEB review workpapers: extraction QA, source comparison, queue.

Extraction produced records; verification needs evidence.  This script is
the bridge between the two, and it stops well short of verification: it
audits what the extractor wrote, compares it with what the project
currently claims, and lays both out as a grouped human worklist.  It
writes only under ``source_material/review/`` and never touches
``standards/`` — promotion stays a one-entry, named-reviewer act through
``scripts/promote_verified.py``.

Six files come out of a run, four of them paired JSON + CSV so the JSON
carries everything and the CSV opens in a spreadsheet:

=========================== =================================================
``ueb_extraction_qa``       per-record audit of the extracted source rows
``ueb_project_vs_source``   every project row vs the source, one class each
``ueb_verification_queue``  the grouped worklist with null reviewer/date
``ueb_batches``             the six first review batches, with group rollups
=========================== =================================================

Usage::

    python scripts/review_ueb.py             # rebuild the workpapers
    python scripts/review_ueb.py --check     # fail if they would change
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.review import (  # noqa: E402
    COMPARISON_CLASSES,
    QA_CLASSES,
    UEB_BATCHES,
    UEB_GROUPS,
    UEB_REVIEW_STATUSES,
    build_extraction_qa,
    build_project_vs_source,
    build_verification_queue,
    csv_text,
    json_text,
)

__all__ = ["main", "build_all", "render_all", "load_project_rows"]

EXTRACT_PATH = REPO_ROOT / "source_material" / "extracted" / "ueb_2024" / "ueb_mappings.json"
STANDARDS_DIR = REPO_ROOT / "standards" / "ueb"
REVIEW_DIR = REPO_ROOT / "source_material" / "review"

#: Files that describe the dataset rather than holding entries.
META_FILES = frozenset({"metadata.json", "standard.json"})

QA_COLUMNS = (
    "record_id", "print_symbol", "print_name", "section", "printed_page",
    "pdf_page", "braille", "cell_count", "dots", "classification", "issue_codes",
)
COMPARISON_COLUMNS = (
    "entry_id", "table", "symbol", "name", "classification",
    "current_dots", "current_braille", "source_cells", "source_braille",
    "source_printed_page", "source_pdf_page", "source_section", "source_id",
    "current_status", "proposed_action", "detail",
)
QUEUE_COLUMNS = (
    "entry_id", "group_id", "batch_id", "table", "symbol", "category", "level",
    "dots", "braille", "braille_unicode", "source_id", "source_page", "source_section",
    "current_status", "review_status", "comparison", "reviewer", "review_date",
    "notes",
)


def section_headings(extraction: dict) -> dict[str, str | None] | None:
    """Read the rulebook's own heading for every section label in use.

    A section label is half of a citation, so it is checked against the
    document rather than trusted.  ``None`` means the source could not be
    read at all, which is "not checked" — a different claim from "checked
    and uncorroborated", and the report keeps them apart.
    """
    try:
        import pymupdf
    except ImportError:  # pragma: no cover - pymupdf ships with this project
        return None
    source = REPO_ROOT / str(extraction.get("source_file") or "")
    if not source.is_file():
        return None
    try:
        document = pymupdf.open(source)
        try:
            text = re.sub(r"\s+", " ", " ".join(page.get_text() for page in document))
        finally:
            document.close()
    except Exception:  # noqa: BLE001 - reported as "not checked", never guessed
        return None

    headings = _parse_headings(text)
    labels = sorted({
        str(mapping.get("section") or "")
        for mapping in extraction.get("mappings") or ()
    } - {""})
    return {label: headings.get(label.split(" ", 1)[0]) for label in labels}


def _parse_headings(text: str) -> dict[str, str]:
    """Section number -> the heading the rulebook gives that number.

    Two shapes are read: the body form ``Section 7: Punctuation`` and the
    contents-list form ``4.2 Modifiers ...... 46``.  Whichever appears
    first in the document wins, and the contents list is what carries the
    decimal section numbers.
    """
    headings: dict[str, str] = {}
    for pattern in (
        r"Section\s+(\d+):\s+([A-Za-z][A-Za-z ,'\-/()]{1,60})",
        r"(?:Section\s+)?(\d+(?:\.\d+)*)\s*:?\s+"
        r"([A-Za-z][A-Za-z ,'\-/()]{1,60}?)\s*\.{3,}",
    ):
        for match in re.finditer(pattern, text):
            headings.setdefault(match.group(1), match.group(2).strip())
    return headings


def load_project_rows() -> list[tuple[str, dict]]:
    """Every UEB entry in ``standards/ueb/`` as ``(table, entry)`` pairs.

    Table-level ``category`` and ``level`` are copied onto rows that do
    not carry their own, so a queue record never has to guess which
    dataset a row belongs to.
    """
    rows: list[tuple[str, dict]] = []
    for path in sorted(STANDARDS_DIR.glob("*.json")):
        if path.name in META_FILES:
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        table = str(payload.get("table") or path.stem)
        table_category = payload.get("category")
        table_level = payload.get("level")
        for entry in payload.get("symbols", []):
            row = dict(entry)
            row.setdefault("category", table_category)
            row.setdefault("level", table_level)
            rows.append((table, row))
    return rows


def reextraction_check() -> str:
    """Ask the extractor whether the records on disk still reproduce.

    The answer is recorded, not assumed: an extraction that no longer
    matches a fresh parse of the rulebook is exactly the situation in
    which an audit of the old records would be misleading.
    """
    try:
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "extract_ueb.py"), "--check"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        return "failed"
    return "passed" if proc.returncode == 0 else "failed"


def _qa_rows(qa: dict) -> list[dict]:
    rows: list[dict] = []
    for record in qa["records"]:
        cells = record.get("cells") or []
        rows.append({
            "record_id": f"map-{record['index']:03d}",
            "print_symbol": record["print_symbol"],
            "print_name": record.get("print_name") or "",
            "section": record["section"],
            "printed_page": record["printed_page"],
            "pdf_page": record["pdf_page"],
            "braille": record["braille"],
            "cell_count": record["cell_count"],
            "dots": [dot for cell in cells for dot in cell],
            "classification": record["classification"],
            "issue_codes": ";".join(issue["code"] for issue in record["issues"]),
        })
    for index, record in enumerate(qa["unparsed"]):
        rows.append({
            "record_id": f"unparsed-{index:03d}",
            "print_symbol": "",
            "print_name": "",
            "section": "",
            "printed_page": "",
            "pdf_page": record["pdf_page"],
            "braille": record["braille"],
            "cell_count": "",
            "dots": "",
            "classification": record["classification"],
            "issue_codes": ";".join(issue["code"] for issue in record["issues"]),
        })
    return rows


def _comparison_rows(comparison: dict) -> list[dict]:
    rows: list[dict] = []
    for record in list(comparison["rows"]) + list(comparison["source_only"]):
        current = record.get("current") or {}
        source = record.get("source") or {}
        rows.append({
            "entry_id": record.get("entry_id") or "",
            "table": record.get("table") or "",
            "symbol": record.get("symbol") or "",
            "name": record.get("name") or "",
            "classification": record["classification"],
            "current_dots": current.get("dots") if current else "",
            "current_braille": current.get("braille") if current else "",
            "source_cells": source.get("cells") if source else "",
            "source_braille": source.get("braille") if source else "",
            "source_printed_page": record.get("source_page"),
            "source_pdf_page": record.get("source_pdf_page"),
            "source_section": record.get("source_section") or "",
            "source_id": record.get("source_id") or "",
            "current_status": record.get("current_status") or "",
            "proposed_action": record["proposed_action"],
            "detail": record["detail"],
        })
    return rows


def _queue_rows(queue: dict) -> list[dict]:
    return [
        {
            "entry_id": record["entry_id"],
            "group_id": record["group_id"],
            "batch_id": record["batch_id"],
            "table": record["table"],
            "symbol": record["symbol"],
            "category": record["category"] or "",
            "level": record["level"] or "",
            "dots": record["dots"],
            "braille": record["braille"],
            "braille_unicode": record.get("braille_unicode", ""),
            "source_id": record["source_id"] or "",
            "source_page": record["source_page"],
            "source_section": record["source_section"] or "",
            "current_status": record["current_status"],
            "review_status": record["review_status"],
            "comparison": record["comparison"],
            # Read from the record rather than blanked here: the empty string
            # is what a row *without* a review carries, not a constant.  A
            # reviewer who has actually signed off must appear in both files.
            "reviewer": record.get("reviewer") or "",
            "review_date": record.get("review_date") or "",
            "notes": record["notes"],
        }
        for record in queue["records"]
    ]


def build_batches_document(queue: dict) -> dict:
    """Roll the queue's batches up with their groups and status counts."""
    groups = {group["group_id"]: group for group in queue["groups"]}
    records = queue["records"]
    batches: list[dict] = []
    for batch in queue["batches"]:
        members = [r for r in records if r["batch_id"] == batch["batch_id"]]
        status_counts = {name: 0 for name in UEB_REVIEW_STATUSES}
        current_counts: dict[str, int] = {}
        for member in members:
            status_counts[member["review_status"]] += 1
            current_counts[member["current_status"]] = (
                current_counts.get(member["current_status"], 0) + 1
            )
        batches.append({
            "batch_id": batch["batch_id"],
            "title": batch["title"],
            "review_status": batch["review_status"],
            "reviewer": batch["reviewer"],
            "review_date": batch["review_date"],
            "count": len(members),
            "by_review_status": status_counts,
            "by_current_status": current_counts,
            "groups": [
                {
                    "index": groups[group_id]["index"],
                    "group_id": group_id,
                    "title": groups[group_id]["title"],
                    "count": groups[group_id]["count"],
                }
                for group_id in batch["group_ids"]
            ],
            "entry_ids": batch["entry_ids"],
        })
    return {
        "generated_by": "scripts/review_ueb.py",
        "note": (
            "The first six review batches. A batch is a unit of human work, "
            "not of approval: reviewer and review_date stay null until the "
            "batch is actually worked, and entries inside it are promoted "
            "one at a time through scripts/promote_verified.py."
        ),
        "counts": {
            "batches": len(batches),
            "entries": len(records),
            "groups": len(queue["groups"]),
            "empty_groups": [g["group_id"] for g in queue["groups"] if g["count"] == 0],
        },
        "batches": batches,
    }


def build_all(reextract: str) -> tuple[dict[str, dict], dict[str, tuple[Sequence[dict], Sequence[str]]]]:
    """Build every workpaper: JSON documents and CSV row/column specs."""
    if not EXTRACT_PATH.is_file():
        raise SystemExit(
            f"error: {EXTRACT_PATH} not found; run scripts/extract_ueb.py first"
        )
    extraction = json.loads(EXTRACT_PATH.read_text(encoding="utf-8"))
    project_rows = load_project_rows()

    qa = build_extraction_qa(
        extraction,
        reextraction_check=reextract,
        section_headings=section_headings(extraction),
    )
    comparison = build_project_vs_source(extraction, project_rows, qa=qa)
    queue = build_verification_queue(
        project_rows, comparison, qa, extraction=extraction
    )
    batches = build_batches_document(queue)

    json_docs: dict[str, dict] = {
        "ueb_extraction_qa.json": qa,
        "ueb_project_vs_source.json": comparison,
        "ueb_verification_queue.json": queue,
        "ueb_batches.json": batches,
    }
    csv_docs: dict[str, tuple[Sequence[dict], Sequence[str]]] = {
        "ueb_extraction_qa.csv": (_qa_rows(qa), QA_COLUMNS),
        "ueb_project_vs_source.csv": (_comparison_rows(comparison), COMPARISON_COLUMNS),
        "ueb_verification_queue.csv": (_queue_rows(queue), QUEUE_COLUMNS),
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


def render_all(reextract: str) -> dict[str, str]:
    """Render every workpaper to the exact text it would have on disk."""
    return render_documents(*build_all(reextract))


def _print_summary(json_docs: dict[str, dict], out_dir: Path) -> None:
    qa = json_docs["ueb_extraction_qa.json"]
    comparison = json_docs["ueb_project_vs_source.json"]
    queue = json_docs["ueb_verification_queue.json"]
    batches = json_docs["ueb_batches.json"]

    print("UEB REVIEW WORKPAPERS")
    print("=" * 72)
    print(f"  source              : {qa['source_file']}")
    print(f"  re-extraction check : {qa['reextraction_check']}")
    print()
    print(f"  EXTRACTION QA ({qa['record_count']} records, {qa['unparsed_count']} unparsed)")
    for name in QA_CLASSES:
        print(f"    {name:18} {qa['counts'][name]:4}")
    labels = qa.get("section_labels") or {}
    if labels:
        print("    section labels vs the rulebook's own headings:")
        for label in sorted(labels):
            block = labels[label]
            checked = block.get("checked")
            heading = block.get("document_heading")
            if not checked:
                verdict = "not checked (source unreadable)"
            elif block.get("corroborated"):
                verdict = f"ok (heading {heading!r})"
            else:
                verdict = f"NOT IN SOURCE (heading is {heading!r})"
            print(f"      {label!r}: {verdict}")
    print()
    print(f"  PROJECT vs SOURCE ({len(comparison['rows'])} rows, "
          f"{len(comparison['source_only'])} source-only)")
    for name in COMPARISON_CLASSES:
        count = comparison["counts"][name]
        if count:
            print(f"    {name:24} {count:4}")
    for prefix, label in (
        ("CITATION_UNTRUSTED", "source-only rows blocked: bad section label"),
        ("MODEL_DIFFERENCE_NOT_A_GAP", "source-only rows the model already covers"),
    ):
        count = sum(
            1 for row in comparison["source_only"]
            if row["proposed_action"].startswith(prefix)
        )
        if count:
            print(f"    {label:24} {count:4}")
    print()
    counts = queue["counts"]
    print(f"  VERIFICATION QUEUE ({counts['queued']} queued, "
          f"{counts['excluded_no_verifiable_source']} excluded)")
    for name in UEB_REVIEW_STATUSES:
        print(f"    {name:32} {counts['by_review_status'][name]:4}")
    if counts["excluded_by_table"]:
        for table, count in sorted(counts["excluded_by_table"].items()):
            print(f"    excluded {table:24} {count:4}")
    print()
    print("  GROUPS")
    for group in queue["groups"]:
        marker = "" if group["count"] else "   (empty: no source covers this group yet)"
        print(f"    {group['index']:2}. {group['group_id']:22} {group['count']:4}"
              f"  -> {group['batch_id']}{marker}")
    print()
    print("  BATCHES")
    for batch in batches["batches"]:
        print(f"    {batch['batch_id']}  {batch['title']:36} {batch['count']:4}")
    print()
    for name in sorted(json_docs):
        stem = name[:-5]
        print(f"wrote {out_dir / name}")
        print(f"wrote {out_dir / (stem + '.csv')}")
    print()
    print("  Nothing was verified. A row that matches the source is ready for")
    print("  a human to read the cited page, not finished: promotion happens")
    print("  one entry at a time via scripts/promote_verified.py.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the workpapers on disk differ from a fresh build.",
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

    reextract = reextraction_check()
    json_docs, csv_docs = build_all(reextract)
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
        print("the UEB review workpapers are current")
        return 0

    for name, text in sorted(rendered.items()):
        path = out_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")

    _print_summary(json_docs, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
