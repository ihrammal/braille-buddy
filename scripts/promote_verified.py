"""Explicit promotion of a single mapping to ``verified``.

Promotion turns a provisional mapping into a verified one *only* when a named
human has read a registered primary source, recorded the exact location, and
all required citation metadata is present.  It will not invent a reviewer, it
will not assume "today's date", it will not promote a batch, and it will not
accept agreement as evidence.

The approval gate consults the review log under the *dataset row id* (the
``id`` the review queue carries, e.g. ``letters-000-a``), not the
``standard/table/symbol`` spelling of ``--entry``.  The row is loaded first,
so the request uses the row's own id; an APPROVE recorded by the review
queue tool under that id becomes visible here automatically.

On success the promoted row is written back into its dataset table file
(``standards/<standard>/<table>.json``), one row, atomically staged, with the
``verification`` set to ``verified`` and the structured citation stored on the
row.  Nothing is written unless every gate passes.

Usage::

    python scripts/promote_verified.py \\
        --entry ueb/letters/a \\
        --source ueb_rules_2024 \\
        --location "4.1 English alphabet, printed p.45" \\
        --by "A. Reviewer" \\
        --date 2026-09-30 \\
        --review-status REVIEWED \\
        --out build/promoted.json

If the gates do not all pass, the script prints the exact failures and exits
non-zero.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.loader import load_standard
from app.standards.models import SymbolEntry, Verification
from app.standards.promotion import (
    PromotionOutcome,
    PromotionRequest,
    apply_promotion,
    evaluate_promotion,
)
from app.standards.review_decisions import RECORDS_FILENAME, ReviewLog
from app.standards.sources import SourceRegistry
from app.utils.errors import StandardsDataError

REVIEW_RECORDS = REPO_ROOT / "source_material" / "review" / RECORDS_FILENAME


def _load_entry(
    standard_id: str, table: str, symbol: str, category: str = ""
) -> tuple[SymbolEntry, Path | None]:
    standards_root = REPO_ROOT / "standards"
    user_root = REPO_ROOT / "user_standards"
    standard = load_standard(
        standard_id, standards_root, user_root if user_root.is_dir() else None
    )
    found = standard.table(table)
    if found is None:
        available = ", ".join(t.name for t in standard.iter_tables())
        raise SystemExit(f"error: table {table!r} not found in {standard_id} (available: {available})")

    candidates = [
        e
        for e in found.entries
        if e.symbol == symbol and (not category or (e.category or "") == category)
    ]
    if len(candidates) > 1:
        names = ", ".join(e.entry_id or f"{e.symbol}/{e.category}" for e in candidates)
        raise SystemExit(
            f"error: ambiguous entry for {symbol!r} in {standard_id}/{table}; specify --category. "
            f"Candidates: {names}"
        )
    if not candidates:
        raise SystemExit(f"error: no entry found for symbol {symbol!r} in {standard_id}/{table}")
    return candidates[0], found.path


def write_promoted_entry(table_path: Path, promoted: SymbolEntry) -> Path:
    """Persist ``promoted`` back into its dataset table file.

    The row is located by the dataset's stable ``id`` (``promoted.entry_id``,
    the same id the review queue records).  If the row is not present, the
    file is left untouched and an error is raised, so a stale export cannot
    silently modify a dataset.  The rewrite is staged and replaced atomically.
    """
    if table_path is None:
        raise StandardsDataError("cannot persist promotion: the table file is unknown")
    payload = json.loads(table_path.read_text(encoding="utf-8"))
    symbols = payload.get("symbols")
    if not isinstance(symbols, list):
        raise StandardsDataError(
            f"cannot persist promotion: {table_path} has no 'symbols' list"
        )
    matches = [
        index
        for index, row in enumerate(symbols)
        if isinstance(row, dict) and row.get("id") == promoted.entry_id
    ]
    if not matches:
        raise StandardsDataError(
            f"cannot persist promotion of {promoted.entry_id!r}: no such row in {table_path}"
        )
    updated = list(symbols)
    for index in matches:
        updated[index] = promoted.to_json()
    payload["symbols"] = updated
    staged = table_path.with_name(table_path.name + ".tmp")
    staged.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(staged, table_path)
    return table_path


def _parse_entry_id(entry_id: str) -> tuple[str, str, str, str]:
    """Parse ``standard/table/symbol[/category]``."""
    parts = entry_id.strip().split("/")
    if len(parts) < 3:
        raise SystemExit(
            f"error: --entry must be in the form standard/table/symbol or standard/table/symbol/category"
        )
    standard_id, table, symbol = parts[0], parts[1], parts[2]
    category = parts[3] if len(parts) > 3 else ""
    return standard_id, table, symbol, category


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Promote a single mapping to verified against a primary source.",
    )
    parser.add_argument(
        "--entry",
        required=True,
        help="Entry id like ueb/letters/a or ueb/letters/quote_open/quotation",
    )
    parser.add_argument("--source", required=True, help="Primary source_id to cite.")
    parser.add_argument("--location", required=True, help="Page, rule, or table cell read.")
    parser.add_argument("--by", required=True, help="Name of the human reviewer.")
    parser.add_argument("--date", required=True, help="Date of the review, ISO-8601.")
    parser.add_argument("--notes", default="", help="Optional review notes.")
    parser.add_argument("--category", default="", help="Category if the symbol is ambiguous.")
    parser.add_argument(
        "--review-status",
        default="",
        help=(
            "The review-queue status this decision came out of, e.g. "
            "NEEDS_VISUAL_CHECK or SOURCE_MATCH_READY_FOR_REVIEW. A status that "
            "means nobody has read the source is refused; use REVIEWED only once "
            "you have read it yourself."
        ),
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=REPO_ROOT / "sources" / "registry.json",
        help="Source registry. Defaults to sources/registry.json.",
    )
    parser.add_argument(
        "--review-log",
        type=Path,
        default=REVIEW_RECORDS,
        help=(
            "The permanent review-decision log. A promotion requires an "
            f"APPROVE recorded in it for this entry, by this reviewer, on this "
            f"date. Defaults to {REVIEW_RECORDS}."
        ),
    )
    parser.add_argument(
        "--out", type=Path, help="Write a record of the promoted entry to this JSON path."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        registry = SourceRegistry.load(args.registry)
    except StandardsDataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    standard_id, table, symbol, category = _parse_entry_id(args.entry)
    if args.category:
        category = args.category

    try:
        entry, table_path = _load_entry(standard_id, table, symbol, category)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    # The approval gate and the review-queue tool both key on the dataset row's
    # stable id (e.g. ``letters-000-a``), so the request must use that id, not
    # the ``standard/table/symbol`` spelling the CLI accepted.  An APPROVE that
    # a human recorded for ``letters-000-a`` is then found automatically.
    resolved_entry_id = entry.entry_id or args.entry
    request = PromotionRequest(
        entry_id=resolved_entry_id,
        source_id=args.source,
        source_location=args.location,
        verified_by=args.by,
        verification_date=args.date,
        notes=args.notes,
        standard_id=standard_id,
        review_status=args.review_status,
    )
    try:
        review_log = ReviewLog.load(args.review_log)
    except StandardsDataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    outcome = evaluate_promotion(request, registry, entry, review_log)

    if not outcome.approved:
        print(f"refused to promote {request.entry_id}:")
        for gate, reason in sorted(outcome.failures.items()):
            print(f"  - {gate}: {reason}")
        return 1

    try:
        promoted = apply_promotion(entry, outcome)
    except StandardsDataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # Persist the approved row back into its dataset table file, one row.
    # This is the only place in the project that changes verification: nothing
    # is written unless every gate above cleared, and never for a batch.
    if table_path is not None:
        try:
            write_promoted_entry(table_path, promoted)
            print(f"wrote {promoted.entry_id} -> {promoted.verification} in {table_path}")
        except StandardsDataError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    citation = promoted.source_records[0] if promoted.source_records else None
    print(f"approved: promoted {promoted.entry_id or args.entry} -> {promoted.verification}")
    approval = review_log.latest(request.entry_id)
    if approval is not None:
        print(
            f"  on the approval recorded {approval.review_date} by {approval.reviewer} "
            f"via {approval.review_method} @ {approval.source_location}"
        )
    if citation:
        print(
            f"  cited {citation.source_id} @ {citation.page_or_section} by {citation.verified_by} "
            f"on {citation.verification_date}"
        )

    if args.out:
        out_payload = {
            "entry_id": request.entry_id,
            "symbol": promoted.symbol,
            "cells": [[d for d in cell] for cell in promoted.cells],
            "verification": promoted.verification,
            "citation": {
                "source_id": citation.source_id if citation else "",
                "source_title": citation.source_title if citation else "",
                "source_authority": citation.source_authority if citation else "",
                "source_version": citation.source_version if citation else "",
                "source_year": citation.source_year if citation else "",
                "source_location": citation.source_location if citation else "",
                "page_or_section": citation.page_or_section if citation else "",
                "verified_by": citation.verified_by if citation else "",
                "verification_date": citation.verification_date if citation else "",
                "notes": citation.notes if citation else "",
            },
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())