"""Import a table transcribed from a registered source, as provisional records.

Importing says only that a mapping was *transcribed* from a registered source.
It does not say the mapping was *checked*, and every record it produces is
``provisional`` whether the source is the most authoritative document in the
field or not.  Making that unarguable is the point of the script: the gap
between "a rulebook exists" and "this mapping is correct" is exactly where
Braille data quietly goes wrong.

Promotion is a separate, human decision -- see ``scripts/promote_verified.py``.

Usage::

    python scripts/import_standard_source.py \\
        --source ueb_rules_2024 \\
        --input build/ueb_letters.json \\
        --output build/imports/ueb_letters_import.json

The input is the transcription in the shape the registered source's table uses.
Rows without a page, rule or table cell are refused: a reviewer cannot check a
reading they cannot find.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.ingest import import_source_table, write_imported_table
from app.standards.sources import SourceRegistry, read_json_file
from app.utils.errors import StandardsDataError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Import transcribed source data as provisional records.",
    )
    parser.add_argument(
        "--source", required=True, help="source_id of the registered source this was read from."
    )
    parser.add_argument(
        "--input", required=True, type=Path, help="JSON file holding the transcribed table."
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="Where to write the provisional import."
    )
    parser.add_argument(
        "--table", default="", help="Table name, for provenance. Defaults to the input's."
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=REPO_ROOT / "sources" / "registry.json",
        help="Source registry. Defaults to sources/registry.json.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any row was refused. Use in CI once a transcription is clean.",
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
        known = ", ".join(sorted(registry.source_ids)) or "none"
        print(
            f"error: source_id {args.source!r} is not in {args.registry}\n"
            f"       registered sources: {known}\n"
            "       Register the document before importing from it, so its provenance exists "
            "before any mapping claims it.",
            file=sys.stderr,
        )
        return 2

    if not args.input.is_file():
        print(f"error: no such file: {args.input}", file=sys.stderr)
        return 2

    try:
        payload = read_json_file(args.input)
    except StandardsDataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not isinstance(payload, dict):
        print(f"error: {args.input} must contain a JSON object", file=sys.stderr)
        return 2

    result = import_source_table(
        payload, registry, source_id=args.source, table=args.table
    )

    source = registry.get(args.source)
    out = {
        "source_id": result.source_id,
        "source_title": source.title if source else "",
        "source_authority": source.authority if source else "",
        "source_version": source.edition if source else "",
        "source_year": str(source.publication_year or "") if source else "",
        "standard_id": result.standard_id,
        "table": result.table,
        "authority_level": source.authority_level.value if source else "unverified",
        "verification": "provisional",
        "import_note": (
            "Every record below was transcribed from the named source, not verified against "
            "it. Nothing here may be taught as official."
        ),
        "symbols": [record.to_dict() for record in result.records],
        "rejected": [
            {
                "symbol": rejection.symbol,
                "code": rejection.code,
                "message": rejection.message,
                "index": rejection.index,
            }
            for rejection in result.rejections
        ],
    }

    try:
        write_imported_table(args.output, out)
    except StandardsDataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(result.describe())
    for rejection in result.rejections:
        print(f"  refused {rejection.code}: {rejection}")
    print(f"wrote {args.output}")
    print(
        "These records are provisional. To make any of them official, a reviewer must read "
        "the source and run scripts/promote_verified.py."
    )

    if result.rejected and args.strict:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())