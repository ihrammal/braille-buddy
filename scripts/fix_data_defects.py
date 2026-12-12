"""Repair two data defects the Phase 2 validator found in the shipped datasets.

Both are recorded here, with the reason, rather than being edited silently in
place, because a silent data fix is a data fix nobody can audit.

1. ``standards/ueb/science.json`` - the row for U+2080 SUBSCRIPT ZERO declared
   ``cells: [[5, 6], []]``.  An empty cell is not a Braille cell; it is a bug
   that made the row's own ``braille_unicode`` contain a blank (U+2800), so
   the row claimed a two-cell mapping whose second half was nothing.  The
   project cannot verify what subscript zero should be, so the row is marked
   ``placeholder`` and its cell data is removed.  Marking it is the honest
   repair: the alternative - truncating it to the single valid cell - would
   assert "U+2080 is dots 5-6", which nobody has checked.

2. ``standards/ueb/punctuation.json`` - the two rows for the double quotation
   mark carry ``variant`` values ``"open"`` and ``"2"``.  The second is a
   generation artefact: the row's own ``name`` says "closing double quotation
   mark", so the intent is recorded in the data and repairing the label to
   ``"close"`` reads that intent rather than inventing one.  The two rows still
   disagree about the mapping and nothing in the project adjudicates between
   them, so *both* are marked ``conflicting``: a reviewer with the ICEB rulebook
   decides, and until then neither may be taught.

Run with ``--check`` to see what would change.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.models import Verification  # noqa: E402

__all__ = ["main", "apply_fixes"]


def _fix_subscript_zero(rows: list[dict]) -> int:
    """Drop the malformed subscript-zero row's cells and mark it a placeholder."""
    changed = 0
    for row in rows:
        if row.get("symbol") != "\u2080":
            continue
        cells = row.get("cells") or []
        if not any(isinstance(cell, list) and not cell for cell in cells):
            continue
        row["verification"] = Verification.PLACEHOLDER
        row.pop("cells", None)
        row.pop("dot_numbers", None)
        row.pop("braille_unicode", None)
        row["notes"] = (
            (row.get("notes", "") + " ").strip()
            + "PHASE 2 REPAIR: this row declared a cell with no dots, which made its "
            "Braille field contain a blank character. The intended mapping could not be "
            "verified against a source, so the cell data was removed rather than guessed."
        ).strip()
        changed += 1
    return changed


def _fix_double_quote_variants(rows: list[dict]) -> int:
    """Repair the variant label and mark the pair conflicting."""
    quotes = [row for row in rows if row.get("symbol") == '"']
    if len(quotes) < 2:
        return 0
    changed = 0
    for row in quotes:
        variant = str(row.get("variant", ""))
        if variant == "2":
            row["variant"] = "close"
            changed += 1
        row["verification"] = Verification.CONFLICTING
        row["notes"] = (
            (row.get("notes", "") + " ").strip()
            + "PHASE 2: the opening and closing double quotation marks are recorded with "
            "different cells and no source in the project adjudicates between them. Both "
            "rows are marked 'conflicting' so neither may be taught until a reviewer "
            "checks them against the ICEB rulebook."
        ).strip()
    return changed


def apply_fixes(root: Path, *, check_only: bool = False) -> dict[str, int]:
    """Apply every repair; return a per-file count of changed rows."""
    counts: dict[str, int] = {}
    for name, fixer in (
        ("standards/ueb/science.json", _fix_subscript_zero),
        ("standards/ueb/punctuation.json", _fix_double_quote_variants),
    ):
        path = root / name
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        changed = fixer(payload.get("symbols", []))
        if not changed:
            continue
        counts[name] = changed
        if not check_only:
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report without writing")
    args = parser.parse_args(argv)
    counts = apply_fixes(REPO_ROOT, check_only=args.check)
    if not counts:
        print("no repairs needed")
        return 0
    for name, changed in counts.items():
        print(f"{name}: {changed} row(s) {'would be ' if args.check else ''}repaired")
    return 0


if __name__ == "__main__":  # pragma: no cover - script entry point
    raise SystemExit(main())
