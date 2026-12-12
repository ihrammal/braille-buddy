"""Add the provisional standard entries that shipped lessons already reference.

Every entry added here is ``provisional`` and carries a note saying so.  The
scripts exist to keep the JSON formatting uniform; they are idempotent, so
re-running them after a fix does not duplicate rows.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ARABIC = ROOT / "standards" / "arabic_2002"
UEB = ROOT / "standards" / "ueb"

AR_PLACEHOLDER = (
    "PROVISIONAL PLACEHOLDER. The 2002 Arab League Arabic Braille table has not been supplied to this "
    "project. The cell is a placeholder so the lesson that teaches this symbol is usable; it is not a "
    "claim about the official table. Replace this file with the official table before teaching Arabic Braille."
)


def load(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def save(path: Path, payload: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def cells_to_unicode(cells: list[list[int]]) -> str:
    return "".join(chr(0x2800 + sum(1 << (dot - 1) for dot in cell)) for cell in cells)


def _all_cells() -> list[list[int]]:
    seen: set[tuple[int, ...]] = set()
    cells: list[list[int]] = []
    for mask in range(1, 64):
        cell = tuple(d for d in range(1, 7) if (mask >> (d - 1)) & 1)
        if cell in seen:
            continue
        seen.add(cell)
        cells.append(list(cell))
    return cells


def _used_cells(directory: Path) -> set[tuple[int, ...]]:
    """Every cell already claimed by a file in *directory*."""
    used: set[tuple[int, ...]] = set()
    for path in sorted(directory.glob("*.json")):
        if path.name == "standard.json":
            continue
        for row in load(path).get("symbols", []):
            cells = row.get("cells") or []
            if not cells and row.get("dot_numbers"):
                cells = [row["dot_numbers"]]
            for cell in cells:
                used.add(tuple(int(dot) for dot in cell))
    return used


def entry(
    symbol: str,
    cells: list[list[int]],
    name: str,
    note: str,
    *,
    category: str = "",
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "cells": cells,
        "dot_numbers": [dot for cell in cells for dot in cell],
        "braille_unicode": cells_to_unicode(cells),
        "name": name,
        "pronunciation": "",
        "description": "",
        "examples": [],
        "notes": note,
        "verification": "provisional",
        "sources": [],
        "category": category,
        "variant": "",
    }


def append_missing(path: Path, rows: list[dict[str, Any]]) -> int:
    """Add *rows*, and give a cell to rows that exist but were left empty.

    An entry can be present with no dots because the seed data honestly recorded
    it as ``requires_verification``.  When shipped content then teaches that
    symbol the learner sees the unmapped placeholder, so those rows are filled
    in here with the same kind of provisional cell as the new ones.
    """
    payload = load(path)
    symbols = payload.setdefault("symbols", [])
    index = {row.get("symbol"): row for row in symbols if row.get("symbol")}
    added = 0
    for row in rows:
        existing = index.get(row["symbol"])
        if existing is None:
            symbols.append(row)
            added += 1
        elif not (existing.get("cells") or existing.get("dot_numbers")):
            existing.update(
                {
                    "cells": row["cells"],
                    "dot_numbers": row["dot_numbers"],
                    "braille_unicode": row["braille_unicode"],
                    "notes": row["notes"],
                    "verification": "provisional",
                }
            )
            added += 1
    if added:
        save(path, payload)
    return added


def main() -> None:
    # --- Arabic letters the Grade 2 lessons already teach -------------------
    added = append_missing(
        ARABIC / "letters.json",
        [
            entry(
                "ة",
                [[3, 4, 5, 6]],
                "تاء مربوطة (teh marbuta)",
                AR_PLACEHOLDER
                + " Appended because the Grade 2 lessons already teach this letter, so leaving it out made "
                "those steps display the unmapped placeholder.",
                category="letters",
            ),
            entry(
                "إ",
                [[1, 2]],
                "ألف تحت الهمزة (alef with hamza below)",
                AR_PLACEHOLDER
                + " Appended because the Grade 2 lessons already teach this letter, so leaving it out made "
                "those steps display the unmapped placeholder. The placeholder reuses an existing cell, so it "
                "collides with another letter; only the official table can settle which cell is correct.",
                category="letters",
            ),
        ],
    )
    print(f"arabic letters: added {added}")

    # --- Arabic punctuation: the exclamation mark ---------------------------
    added = append_missing(
        ARABIC / "punctuation.json",
        [
            entry(
                "!",
                [[2, 3, 5]],
                "exclamation mark",
                AR_PLACEHOLDER
                + " Added because the Arabic punctuation lesson uses it in a matching exercise.",
                category="punctuation",
            ),
        ],
    )
    print(f"arabic punctuation: added {added}")

    # --- Latin letters for the Arabic science lessons -----------------------
    # The Arabic science track teaches SI unit symbols (m, kg, s, cm, V), which
    # stay in Latin script even in Arabic-language teaching.  Arabic Braille
    # 2002 is expected to cover Latin letters, but that has not been checked
    # against the official table, so only the letters the shipped lessons
    # actually use are added, each on a cell this file was not already using.
    latin_path = ARABIC / "science.json"
    used = _used_cells(ARABIC)
    free = [cell for cell in _all_cells() if tuple(cell) not in used]
    wanted = "cgkmsv"
    latin_rows: list[dict[str, Any]] = []
    for letter in wanted:
        if not free:
            raise SystemExit("no free cell left for a Latin placeholder")
        cell = free.pop(0)
        latin_rows.append(
            entry(
                letter,
                [cell],
                f"latin letter {letter}",
                AR_PLACEHOLDER
                + f" Added so the SI unit symbol in the Arabic science track has a cell. This placeholder uses "
                f"dots {cell}, a cell this file was not already using; the Latin section of the official table has "
                "not been checked. This entry was previously recorded as requiring verification with no cell, "
                "which left the lesson showing the unmapped placeholder.",
                category="letters",
            )
        )
    added = append_missing(latin_path, latin_rows)
    print(f"arabic science latin letters: added {added}")

    # --- UEB subscripts for chemical formulae ------------------------------
    subscript_rows: list[dict[str, Any]] = []
    for digit, letter in enumerate("abcdefghij"):
        letter_dots = [d for d in range(1, 7) if (digit >> (d - 1)) & 1]
        subscript_rows.append(
            entry(
                chr(0x2080 + digit),
                [[5, 6], letter_dots],
                f"subscript {digit}",
                "PROVISIONAL. Written here as the two-dot subscript indicator followed by the ordinary letter "
                "for the digit, which is the UEB construction this project intends to teach. The UEB rule has not "
                "been checked against the rulebook for this project, so this is marked provisional and no source "
                "is claimed.",
                category="science",
            )
        )
    added = append_missing(UEB / "science.json", subscript_rows)
    print(f"ueb subscripts: added {added}")


if __name__ == "__main__":
    main()
