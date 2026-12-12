"""Compare an imported source table against the project standard data.

Reports *discrepancies* and stops.  It does not decide which side is right: a
difference means somebody has to open the source text, and the source text is
the only thing that settles it.  Agreement is not evidence either -- if three
implementations say the same thing, that is three transcriptions, not a
citation.

Two reports are written from the same comparison, so they cannot disagree:
a CSV for reading during a review session, and JSON for diffing between runs.

Blocking discrepancies are the ones that bear on correctness: dot
disagreements, mappings in only one of the two, and project rows the source
table does not mention.  Naming differences are reported but not counted as
blocking, since the dots agreeing means the mapping itself is not in question.

Usage::

    python scripts/compare_standard_sources.py \\
        --source ueb_rules_2024 --import build/imports/ueb_letters_import.json \\
        --outdir build/reports

Exits non-zero when a blocking discrepancy is found, so CI can catch a
transcription that drifted away from the project data.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.comparison import compare_records, write_reports
from app.standards.ingest import ImportedRecord, load_imported_table
from app.standards.loader import load_standard
from app.standards.sources import SourceRegistry
from app.utils.errors import StandardsDataError


def _load_project_entries(standard_id: str, table: str) -> list:
    """Load the project's rows for one table.

    Standard data is loaded from the same paths the application uses, so the
    comparison is against what the app would actually teach rather than against
    a separate copy.
    """
    standards_root = REPO_ROOT / "standards"
    user_root = REPO_ROOT / "user_standards"
    standard = load_standard(
        standard_id, standards_root, user_root if user_root.is_dir() else None
    )
    found = standard.table(table) if table else None
    if found is None:
        available = ", ".join(t.name for t in standard.iter_tables())
        raise SystemExit(
            f"error: table {table!r} not found in {standard_id}. Available: {available}"
        )
    return list(found.entries)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compare an imported source table against project standard data.",
    )
    parser.add_argument("--source", required=True, help="source_id that was imported.")
    parser.add_argument(
        "--import", dest="import_path", required=True, type=Path, help="Import file to compare."
    )
    parser.add_argument(
        "--outdir", required=True, type=Path, help="Directory for the CSV and JSON reports."
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=REPO_ROOT / "sources" / "registry.json",
        help="Source registry. Defaults to sources/registry.json.",
    )
    parser.add_argument(
        "--json", action="store_true", help="Print the summary as JSON instead of text."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        registry = SourceRegistry.load(args.registry)
    except StandardsDataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.source not in registry:
        print(
            f"error: source_id {args.source!r} is not in {args.registry}", file=sys.stderr
        )
        return 2

    try:
        payload = load_imported_table(args.import_path)
    except Exception as exc:  # StandardsDataError, or a path problem
        print(f"error: {exc}", file=sys.stderr)
        return 2

    source = registry.get(args.source)
    standard_id = str(payload.get("standard_id") or (source.standard_id if source else ""))
    table = str(payload.get("table") or "")

    if not table:
        print(f"error: {args.import_path} names no table", file=sys.stderr)
        return 2

    records = [
        ImportedRecord.from_dict(row) for row in payload.get("symbols", []) if isinstance(row, dict)
    ]
    if not records:
        print(
            f"error: {args.import_path} holds no records, so there is nothing to compare",
            file=sys.stderr,
        )
        return 2

    entries = _load_project_entries(standard_id, table)

    summary = compare_records(
        records,
        entries,
        standard_id=standard_id,
        source_id=args.source,
        table=table,
    )
    csv_path, json_path = write_reports(summary, args.outdir)

    if args.json:
        print(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(summary.describe())
        for item in summary.blocking:
            print(f"  [blocking] {item.kind} {item.symbol}: {item.detail}")
        cosmetic = [d for d in summary.discrepancies if d.kind == "name_differs"]
        for item in cosmetic:
            print(
                f"  [cosmetic] {item.kind} {item.symbol}: "
                f"{item.project_name!r} vs {item.source_name!r} (dots agree)"
            )
        print(f"wrote {csv_path}")
        print(f"wrote {json_path}")
        if summary.blocking:
            print(
                f"{len(summary.blocking)} blocking discrepanc"
                f"{'y' if len(summary.blocking) == 1 else 'ies'} to resolve against the source."
            )
        else:
            print("No blocking discrepancies. Agreement is not verification; nothing was promoted.")

    return 1 if summary.blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())