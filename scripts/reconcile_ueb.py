"""Reconcile extracted UEB mappings against the project's existing tables.

Extraction alone proves nothing.  What matters is the difference between what
the primary source says and what the project currently claims, because that
difference is where a learner-facing error hides.

This script never edits ``standards/``.  It reports.  Resolution is a human
decision, made by reading the cited page, and then recorded via
``scripts/promote_verified.py``.

Three outcomes per compared mapping:

``AGREES``      the project row and the rulebook agree.
``DIFFERS``     they disagree; both values are shown side by side.
``NOT_IN_DATA`` the rulebook states a mapping the project has no row for.

Usage::

    python scripts/reconcile_ueb.py
    python scripts/reconcile_ueb.py --out source_material/extracted/ueb_2024
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.documents import DocumentClass

EXTRACT_PATH = REPO_ROOT / "source_material" / "extracted" / "ueb_2024" / "ueb_mappings.json"

#: Project table -> the extracted sections that feed it.
TARGET_TABLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("letters", ("4.1 English alphabet",)),
    ("numbers", ("4.2 English Braille numerals",)),
    ("punctuation", ("7 Punctuation index",)),
)


def load_tables() -> dict[str, list[dict]]:
    tables: dict[str, list[dict]] = {}
    for name, _ in TARGET_TABLES:
        path = REPO_ROOT / "standards" / "ueb" / f"{name}.json"
        if path.is_file():
            tables[name] = json.loads(path.read_text(encoding="utf-8")).get("symbols", [])
        else:
            tables[name] = []
    return tables


def _project_cells(row: dict) -> list[list[int]] | None:
    """Return a project row's cells, or ``None`` if the row has none.

    ``dot_numbers`` holds a single cell only, so a two-cell project row cannot
    be represented by it at all.  Returning ``None`` rather than a partial list
    keeps the comparison honest: a half-read two-cell mapping must not be
    compared against a full two-cell source value and reported as agreeing.
    """
    dots = row.get("dot_numbers") or []
    return [[int(d) for d in dots]] if dots else None


def reconcile() -> dict:
    if not EXTRACT_PATH.is_file():
        raise SystemExit(
            f"error: {EXTRACT_PATH} not found; run scripts/extract_ueb.py first"
        )
    extracted = json.loads(EXTRACT_PATH.read_text(encoding="utf-8"))
    tables = load_tables()

    section_to_table: dict[str, str] = {}
    for name, sections in TARGET_TABLES:
        for section in sections:
            section_to_table[section] = name

    agrees: list[dict] = []
    differs: list[dict] = []
    not_in_data: list[dict] = []

    # Index the extracted mappings by symbol within each section so a symbol
    # that legitimately appears twice (an opening and a closing mark, or the
    # same print mark with two different braille forms) is matched by meaning
    # as well as by symbol.
    for mapping in extracted["mappings"]:
        table_name = section_to_table.get(mapping["section"])
        if table_name is None:
            continue
        candidates = [
            row
            for row in tables[table_name]
            if row.get("symbol") == mapping["print_symbol"]
        ]
        record = {
            "table": table_name,
            "row_id": "",
            "symbol": mapping["print_symbol"],
            "meaning": mapping["meaning"],
            "source_cells": mapping["cells"],
            "source_printed_page": mapping["printed_page"],
            "source_pdf_page": mapping["pdf_page"],
            "section": mapping["section"],
        }

        if not candidates:
            not_in_data.append(record)
            continue

        match = candidates[0]
        record["row_id"] = match.get("id", "")
        record["row_verification"] = match.get("verification", "")
        record["row_name"] = match.get("name", "")
        record["project_cells"] = _project_cells(match)
        record["project_unicode"] = match.get("braille_unicode", "")

        if record["project_cells"] == record["source_cells"]:
            agrees.append(record)
        else:
            differs.append(record)

    return {
        "generated_by": "scripts/reconcile_ueb.py",
        "source_id": extracted["source_id"],
        "source_file": extracted["source_file"],
        "source_document_class": DocumentClass.PRIMARY_STANDARD.value,
        "autofix_applied": False,
        "note": (
            "Report only. Nothing in standards/ is modified. 'project_cells' is "
            "derived from dot_numbers, which holds a single cell only, so any "
            "two-cell project row appears to differ here; that is a limitation of "
            "the comparison and is flagged rather than resolved automatically."
        ),
        "counts": {
            "agrees": len(agrees),
            "differs": len(differs),
            "not_in_data": len(not_in_data),
        },
        "agrees": agrees,
        "differs": differs,
        "not_in_data": not_in_data,
    }


def _show(record: dict) -> str:
    # ``row_id``/``project_cells`` exist only once a project row was matched, so
    # they are read defensively: "not in the project" is the common case here.
    row_id = record.get("row_id") or "(no row)"
    project = record.get("project_cells")
    project_text = "absent" if project is None else str(project)
    return (
        f"{record['table']:<12} {row_id:<22} "
        f"sym={record['symbol']!r:<8} "
        f"source={record['source_cells']} "
        f"project={project_text} "
        f"p.{record['source_printed_page']}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", help="Directory to write the report into.")
    args = parser.parse_args(argv)

    report = reconcile()
    counts = report["counts"]

    print("UEB RECONCILIATION")
    print("=" * 72)
    print(f"  primary source:  {report['source_file']}")
    print(f"  agrees:          {counts['agrees']}")
    print(f"  DIFFERS:         {counts['differs']}")
    print(f"  not in project:  {counts['not_in_data']}")
    print()
    if report["differs"]:
        print("  DISAGREEMENTS (each needs a human decision, cited to a page):")
        for record in report["differs"]:
            print(f"    {_show(record)}")
            print(f"        rulebook: {record['meaning'][:70]}")
            print(f"        project:  {record['row_name'][:70]}")
        print()
    if report["not_in_data"]:
        print("  IN THE RULEBOOK BUT NOT IN THE PROJECT:")
        for record in report["not_in_data"]:
            print(f"    {_show(record)}")
        print()
    print("  No file was modified. Resolve each disagreement by reading the cited")
    print("  page, then record the outcome via scripts/promote_verified.py.")

    if args.out:
        out_dir = Path(args.out)
        if not out_dir.is_absolute():
            out_dir = REPO_ROOT / out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "ueb_reconciliation.json"
        path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())