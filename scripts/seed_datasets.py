"""One-off authoring aid that writes the bundled standards datasets.

The JSON files under ``standards/`` are the authoritative source of truth.
This script exists only to make the initial tables easy to write and to keep
Braille Patterns code points computed rather than hand-typed.  After the first
run the script must not be used to overwrite corrected tables - edit the JSON
directly (or use ``scripts/import_standards.py`` for an official dataset).

Usage::

    python scripts/seed_datasets.py            # only create missing files
    python scripts/seed_datasets.py --force    # overwrite everything
    python scripts/seed_datasets.py --check    # report what would be written

Verification policy implemented here
------------------------------------
* Every entry carries a ``verification`` field.
* ``verified``           - checked against an authoritative published table.
* ``provisional``        - usable and internally consistent, NOT yet checked.
* ``requires_verification`` - placeholder, no cell data, must not be taught.

Nothing in this file is treated as an official standard by the application
unless it is marked ``verified``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
STANDARDS_DIR = ROOT / "standards"

VERIFIED = "verified"
PROVISIONAL = "provisional"
NEEDS = "requires_verification"

UEB_SOURCE = "Unified English Braille (UEB) rulebook, alphabetic and numeric cells"
ARABIC_NOTE = (
    "PROVISIONAL PLACEHOLDER. The 2002 Arab League Arabic Braille table has not been "
    "supplied to this project. The cells below are a deterministic placeholder "
    "(Arabic alphabet in order mapped onto the alphabetic cell inventory a-z, then 16, 126) "
    "that exists only so the application is demonstrable. Replace this file with the "
    "official table before teaching Arabic Braille."
)


def _split_group(group: str) -> list[int]:
    """Split one cell: ``"1-2-4"`` and ``"124"`` both mean dots 1, 2, 4."""
    if "-" in group:
        return [int(part) for part in group.split("-") if part]
    return [int(char) for char in group if char.isdigit()]


def cell(dots: str) -> list[int]:
    """Turn ``"1-2-4"`` (or ``"124"``) into ``[1, 2, 4]``.

    Cells are separated by a comma (``"13,134"`` is the two-cell pattern for
    *km*); dots inside a cell may be written hyphenated or run together.
    """
    out: list[int] = []
    for group in dots.split(","):
        out.extend(_split_group(group))
    return out


def braille(dots: str) -> str:
    """Return the Braille Patterns string for a cell or comma-separated cells."""
    chars: list[str] = []
    for group in dots.split(","):
        mask = 0
        for dot in _split_group(group):
            if not 1 <= dot <= 8:
                raise ValueError(f"dot out of range: {dot!r}")
            mask |= 1 << (dot - 1)
        chars.append(chr(0x2800 + mask))
    return "".join(chars)


def _join_dots(dot_list: list[int]) -> str:
    """Re-render a flat dot list using the comma-joined multi-cell form."""
    if not dot_list:
        return ""
    cells: list[str] = []
    current: list[str] = []
    for dot in dot_list:
        if dot > 6:
            cells.append("-".join(current))
            current = []
        current.append(str(dot))
    cells.append("-".join(current))
    return ",".join(part for part in cells if part)


# --------------------------------------------------------------------- UEB
UEB_LETTERS: list[tuple[str, str, str]] = [
    # (letter, dots, note)
    ("a", "1", ""),
    ("b", "12", ""),
    ("c", "14", ""),
    ("d", "145", ""),
    ("e", "15", ""),
    ("f", "124", ""),
    ("g", "1245", ""),
    ("h", "125", ""),
    ("i", "24", ""),
    ("j", "245", ""),
    ("k", "13", ""),
    ("l", "123", ""),
    ("m", "134", ""),
    ("n", "1345", ""),
    ("o", "135", ""),
    ("p", "1234", ""),
    ("q", "12345", ""),
    ("r", "1235", ""),
    ("s", "234", ""),
    ("t", "2345", ""),
    ("u", "136", ""),
    ("v", "1236", ""),
    ("w", "2456", ""),
    ("x", "1346", ""),
    ("y", "13456", ""),
    ("z", "1356", ""),
]

UEB_PUNCTUATION: list[tuple[str, str, str, str]] = [
    # (print, dots, name, status)
    (".", "256", "period", VERIFIED),
    (",", "2", "comma", VERIFIED),
    (";", "23", "semicolon", VERIFIED),
    (":", "25", "colon", VERIFIED),
    ("!", "235", "exclamation mark", VERIFIED),
    ("?", "236", "question mark", VERIFIED),
    ("'", "3", "apostrophe", VERIFIED),
    ("-", "36", "hyphen", VERIFIED),
    ("(", "126", "opening parenthesis", VERIFIED),
    (")", "345", "closing parenthesis", VERIFIED),
    ('"', "2356", "opening double quotation mark", VERIFIED, "open"),
    ('"', "356", "closing double quotation mark", VERIFIED, "close"),
    ("*", "35", "asterisk", PROVISIONAL),
    ("&", "12346", "ampersand", PROVISIONAL),
    ("@", "4", "at sign", PROVISIONAL),
    ("$", "1246", "dollar sign", PROVISIONAL),
    ("%", "146", "percent sign", PROVISIONAL),
    ("/", "456", "solidus", PROVISIONAL),
    ("+", "346", "plus sign", PROVISIONAL),
    ("=", "123456", "equals sign", PROVISIONAL),
    ("#", "3456", "number sign", NEEDS),
    ("<", "126", "less-than sign (mathematics notation)", NEEDS),
    (">", "345", "greater-than sign (mathematics notation)", NEEDS),
    ("_", "36", "underline", NEEDS),
    ("|", "1256", "vertical bar", NEEDS),
    ("~", "345", "tilde", NEEDS),
    ("\\", "456", "reverse solidus", NEEDS),
    ("[", "235", "opening square bracket", NEEDS),
    ("]", "2356", "closing square bracket", NEEDS),
    ("{", "1236", "opening curly bracket", NEEDS),
    ("}", "3456", "closing curly bracket", NEEDS),
    ("^", "26", "caret", NEEDS),
]

UEB_INDICATORS: list[tuple[str, str, str, str]] = [
    ("capital", "6", "capitalization indicator (single capital letter)", VERIFIED),
    ("capital_word", "6-6", "capital word indicator (a whole word in capitals)", VERIFIED),
    ("letter", "56", "letter indicator (also the Grade 1 symbol indicator)", VERIFIED),
    ("number", "3456", "numeric indicator", VERIFIED),
    ("grade1_symbol", "56", "Grade 1 symbol indicator", VERIFIED),
    ("grade1_passage", "56,56,56", "Grade 1 passage indicator", VERIFIED),
    ("group", "456", "Braille group indicator (before a multi-cell sign)", PROVISIONAL),
    ("numeric_item", "45", "numeric item indicator (digit followed by a letter)", PROVISIONAL),
]

UEB_GRADE2_GROUPSIGNS: list[tuple[str, str, str, str, str, str]] = [
    # (print, dots, type, condition, join_next, example)
    ("ch", "16", "groupsign", "any", "false", "child chair lunch"),
    ("sh", "146", "groupsign", "any", "false", "she ship shop"),
    ("th", "1456", "strong_groupsign", "not_word_start", "false", "mother three bath"),
    ("wh", "156", "groupsign", "word_start", "false", "when which white"),
    ("ou", "1256", "groupsign", "any", "false", "house out sound"),
    ("ow", "246", "groupsign", "any", "false", "down town flower"),
    ("ed", "1246", "groupsign", "not_word_start", "false", "asked wanted played"),
    ("er", "12456", "groupsign", "any", "false", "other teacher over"),
    ("en", "26", "groupsign", "not_word_start", "false", "seven taken men"),
    ("in", "35", "groupsign", "any", "false", "inside interest print"),
    ("st", "34", "strong_groupsign", "any", "false", "student last stand"),
    ("ar", "345", "groupsign", "any", "false", "start car far"),
    ("ing", "346", "groupsign", "not_word_end", "false", "going sing bring"),
    ("ea", "2", "initial_letter_sign", "any", "true", "each bread head"),
    ("bb", "23", "initial_letter_sign", "any", "true", "rabbit cabbage hobby"),
    ("cc", "25", "initial_letter_sign", "any", "true", "correct coffee account"),
    ("dd", "256", "initial_letter_sign", "any", "true", "address pudding"),
    ("ff", "124", "initial_letter_sign", "any", "true", "office coffee off"),
    ("gg", "1245", "initial_letter_sign", "any", "true", "egg eggnog"),
]

UEB_GRADE2_WORDSIGNS: list[tuple[str, str, str]] = [
    ("the", "2346", "the top word"),
    ("and", "12346", "and sign"),
    ("for", "123456", "for sign"),
    ("of", "12356", "of sign"),
    ("with", "23456", "with sign"),
]

UEB_MATH: list[tuple[str, str, str, str, str]] = [
    # (print, dots, name, category, status)
    ("+", "346", "plus, addition of", "arithmetic", PROVISIONAL),
    ("\u2212", "36", "minus, subtraction of, dash", "arithmetic", PROVISIONAL),
    ("\u00d7", "236", "times, multiplication of", "arithmetic", PROVISIONAL),
    ("\u00f7", "34", "divided by, division of", "arithmetic", PROVISIONAL),
    ("=", "123456", "equals, equal to, as", "relations", PROVISIONAL),
    ("<", "126", "less than", "relations", PROVISIONAL),
    (">", "345", "greater than", "relations", PROVISIONAL),
    ("\u2264", "126,126", "less than or equal to", "relations", PROVISIONAL),
    ("\u2265", "345,345", "greater than or equal to", "relations", PROVISIONAL),
    ("\u00b1", "36,36", "plus or minus", "arithmetic", NEEDS),
    ("(", "126", "opening parenthesis", "grouping", VERIFIED),
    (")", "345", "closing parenthesis", "grouping", VERIFIED),
    (".", "256", "decimal point in a number", "numbers", PROVISIONAL),
    ("%", "146", "percent", "percent", PROVISIONAL),
    (":", "25", "ratio", "ratio", PROVISIONAL),
    ("\u221a", "345,126", "radical, square root", "roots", PROVISIONAL),
    ("\u221b", "345,1256", "cube root", "roots", NEEDS),
    ("^", "46", "power, exponent marker", "exponents", PROVISIONAL),
    ("_", "456", "subscript marker", "exponents", PROVISIONAL),
    ("\u2212", "36", "negative sign in a numeral", "numbers", PROVISIONAL),
    ("\u2227", "1236", "and (logic), wedge", "logic", NEEDS),
    ("\u2228", "1235", "or (logic), wedge", "logic", NEEDS),
    ("\u2202", "145", "partial derivative, differential", "calculus", NEEDS),
    ("\u222b", "1234", "integral", "calculus", NEEDS),
    ("\u221e", "1235", "element of", "sets", NEEDS),
    ("\u2208", "1235", "member of (set theory)", "sets", NEEDS),
    ("\u22a5", "1236", "therefore", "logic", NEEDS),
    ("\u2220", "245", "angle", "geometry", PROVISIONAL),
    ("\u2225", "245", "parallel to", "geometry", PROVISIONAL),
    ("\u27c2", "1245", "perpendicular to", "geometry", NEEDS),
    ("\u25b3", "245", "triangle", "geometry", PROVISIONAL),
    ("\u25cb", "12345", "circle", "geometry", NEEDS),
    ("\u2220\u00b0", "245,245", "degree", "geometry", PROVISIONAL),
    ("a", "1", "variable a", "variables", PROVISIONAL),
    ("b", "12", "variable b", "variables", PROVISIONAL),
    ("c", "14", "variable c", "variables", PROVISIONAL),
    ("x", "1346", "variable x", "variables", PROVISIONAL),
    ("y", "13456", "variable y", "variables", PROVISIONAL),
    ("z", "1356", "variable z", "variables", PROVISIONAL),
]

UEB_SCIENCE: list[tuple[str, str, str, str, str]] = [
    # (print, dots, name, category, status)
    ("m", "134", "metre", "units", PROVISIONAL),
    ("km", "13,134", "kilometre", "units", PROVISIONAL),
    ("cm", "14,134", "centimetre", "units", PROVISIONAL),
    ("mm", "134,134", "millimetre", "units", PROVISIONAL),
    ("kg", "13,1245", "kilogram", "units", PROVISIONAL),
    ("g", "1245", "gram", "units", PROVISIONAL),
    ("s", "234", "second", "units", PROVISIONAL),
    ("A", "1", "ampere", "units", PROVISIONAL),
    ("V", "1236", "volt", "units", PROVISIONAL),
    ("W", "2456", "watt", "units", PROVISIONAL),
    ("J", "245", "joule", "units", PROVISIONAL),
    ("N", "1345", "newton", "units", PROVISIONAL),
    ("K", "13", "kelvin", "units", PROVISIONAL),
    ("\u03b1", "1", "alpha", "greek", PROVISIONAL),
    ("\u03b2", "12", "beta", "greek", PROVISIONAL),
    ("\u03b3", "1245", "gamma", "greek", PROVISIONAL),
    ("\u03b4", "145", "delta", "greek", PROVISIONAL),
    ("\u03bb", "123", "lambda", "greek", PROVISIONAL),
    ("\u03bc", "134", "mu", "greek", PROVISIONAL),
    ("\u03c0", "1234", "pi", "greek", PROVISIONAL),
    ("\u03c3", "234", "sigma", "greek", PROVISIONAL),
    ("\u03c6", "124", "phi", "greek", PROVISIONAL),
    ("\u03c9", "2456", "omega", "greek", PROVISIONAL),
    ("H", "125", "hydrogen", "chemistry", PROVISIONAL),
    ("O", "135", "oxygen", "chemistry", PROVISIONAL),
    ("C", "14", "carbon", "chemistry", PROVISIONAL),
    ("N", "1345", "nitrogen", "chemistry", PROVISIONAL),
    ("Na", "1345,1", "sodium", "chemistry", PROVISIONAL),
    ("Cl", "14,123", "chlorine", "chemistry", PROVISIONAL),
    ("H\u2082O", "125,12,135", "water", "chemistry", PROVISIONAL),
    ("CO\u2082", "14,135,12", "carbon dioxide", "chemistry", PROVISIONAL),
]

# ------------------------------------------------------------------ Arabic
# Provisional placeholder only - see ARABIC_NOTE. Names and examples are correct
# Arabic vocabulary and are useful even after the cells are replaced.
ARABIC_LETTERS: list[tuple[str, str, str]] = [
    # (letter, provisional dots, Arabic name)
    ("\u0627", "1", "\u0623\u0644\u0641"),
    ("\u0628", "12", "\u0628\u0627\u0621"),
    ("\u062a", "14", "\u062a\u0627\u0621"),
    ("\u062b", "145", "\u062b\u0627\u0621"),
    ("\u062c", "15", "\u062c\u064a\u0645"),
    ("\u062d", "124", "\u062d\u0627\u0621"),
    ("\u062e", "1245", "\u062e\u0627\u0621"),
    ("\u062f", "125", "\u062f\u0627\u0644"),
    ("\u0631", "24", "\u0631\u0627\u0621"),
    ("\u0632", "245", "\u0632\u0627\u064a"),
    ("\u0633", "13", "\u0633\u064a\u0646"),
    ("\u0634", "123", "\u0634\u064a\u0646"),
    ("\u0635", "134", "\u0635\u0627\u062f"),
    ("\u0636", "1345", "\u0636\u0627\u062f"),
    ("\u0637", "135", "\u0637\u0627\u0621"),
    ("\u0638", "1234", "\u0638\u0627\u0621"),
    ("\u0639", "12345", "\u0639\u064a\u0646"),
    ("\u063a", "1235", "\u063a\u064a\u0646"),
    ("\u0641", "234", "\u0641\u0627\u0621"),
    ("\u0642", "2345", "\u0642\u0627\u0641"),
    ("\u0643", "136", "\u0643\u0627\u0641"),
    ("\u0644", "1236", "\u0644\u0627\u0645"),
    ("\u0645", "2456", "\u0645\u064a\u0645"),
    ("\u0646", "1346", "\u0646\u0648\u0646"),
    ("\u0647", "13456", "\u0647\u0627\u0621"),
    ("\u0648", "1356", "\u0648\u0627\u0643"),
    ("\u0649", "16", "\u0627\u0644\u0623\u0644\u0641 \u0627\u0644\u0645\u062f\u0648\u0639\u0629"),
    ("\u064a", "126", "\u064a\u0627\u0621"),
]

ARABIC_PUNCTUATION: list[tuple[str, str, str, str]] = [
    ("\u060c", "2", "Arabic comma", PROVISIONAL),
    ("\u061b", "23", "Arabic semicolon", PROVISIONAL),
    ("\u061f", "236", "Arabic question mark", PROVISIONAL),
    ("\u061b", "25", "Arabic colon", NEEDS),
    (".", "256", "full stop", PROVISIONAL),
    ("-", "36", "hyphen", PROVISIONAL),
    ("(", "126", "opening parenthesis", PROVISIONAL),
    (")", "345", "closing parenthesis", PROVISIONAL),
    ("\u00ab", "2356", "opening guillemet", NEEDS),
    ("\u00bb", "356", "closing guillemet", NEEDS),
    ("\u201c", "2356", "opening quotation mark", PROVISIONAL),
    ("\u201d", "356", "closing quotation mark", PROVISIONAL),
    ("\u2018", "3", "apostrophe", PROVISIONAL),
    ("\u2026", "256,256,256", "ellipsis", NEEDS),
]

ARABIC_INDICATORS: list[tuple[str, str, str, str]] = [
    ("capital", "6", "does the Arabic Braille 2002 standard define a capital indicator?", NEEDS),
    ("number", "3456", "numeric indicator", PROVISIONAL),
    ("letter", "56", "letter indicator", PROVISIONAL),
    ("group", "456", "Braille group indicator", PROVISIONAL),
]

ARABIC_MATH: list[tuple[str, str, str, str, str]] = [
    ("+", "346", "plus, addition of", "arithmetic", PROVISIONAL),
    ("\u2212", "36", "minus, subtraction of", "arithmetic", PROVISIONAL),
    ("\u00d7", "236", "multiplication sign", "arithmetic", PROVISIONAL),
    ("\u00f7", "34", "division sign", "arithmetic", PROVISIONAL),
    ("=", "123456", "equals", "relations", PROVISIONAL),
    ("<", "126", "less than", "relations", PROVISIONAL),
    (">", "345", "greater than", "relations", PROVISIONAL),
    ("(", "126", "opening parenthesis", "grouping", PROVISIONAL),
    (")", "345", "closing parenthesis", "grouping", PROVISIONAL),
    (".", "256", "decimal point", "numbers", PROVISIONAL),
    ("%", "146", "percent", "percent", PROVISIONAL),
    ("\u221a", "345,126", "root", "roots", NEEDS),
    ("^", "46", "exponent", "exponents", NEEDS),
]

ARABIC_SCIENCE: list[tuple[str, str, str, str, str]] = [
    ("\u0623\u0644\u0641", "1", "Arabic letter alif (element symbol placeholder)", "general", NEEDS),
    ("N", "1345", "newton", "units", NEEDS),
    ("m", "134", "metre", "units", NEEDS),
    ("s", "234", "second", "units", NEEDS),
    ("A", "1", "ampere", "units", NEEDS),
    ("V", "1236", "volt", "units", NEEDS),
    ("\u03b1", "1", "alpha", "greek", NEEDS),
    ("\u03b2", "12", "beta", "greek", NEEDS),
    ("H\u2082O", "125,12,135", "water", "chemistry", NEEDS),
]


# ------------------------------------------------------------------ builders
def entry(
    symbol: str,
    dots: str,
    name: str,
    *,
    status: str,
    pronunciation: str = "",
    description: str = "",
    examples: tuple[str, ...] | list[str] = (),
    notes: str = "",
    sources: tuple[str, ...] = (),
    **extra: Any,
) -> dict[str, Any]:
    dots_list = cell(dots)
    row: dict[str, Any] = {
        "symbol": symbol,
        "dot_numbers": dots_list,
        "braille_unicode": braille(dots) if dots else "",
        "name": name,
        "pronunciation": pronunciation,
        "description": description,
        "examples": list(examples),
        "notes": notes,
        "verification": status,
        "sources": list(sources),
    }
    row.update(extra)
    return row


def dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Give rows that share a print symbol a distinct ``variant`` key.

    Opening and closing quotation marks print identically but are different
    Braille cells.  The ``variant`` field keeps both rows in the dataset
    without triggering the loader's duplicate warning.
    """
    seen: dict[str, int] = {}
    for row in rows:
        symbol = str(row.get("symbol", ""))
        count = seen.get(symbol, 0)
        seen[symbol] = count + 1
        if count:
            row["variant"] = f"{count + 1}"
    return rows


def table(
    name: str,
    language: str,
    level: str,
    category: str,
    status: str,
    symbols: list[dict[str, Any]],
    notes: str = "",
    sources: list[str] | None = None,
) -> dict[str, Any]:
    # A row that still requires verification must not carry cell data, so the
    # application can never present a guess as a standard mapping.
    for row in symbols:
        if row.get("verification") == NEEDS:
            row["dot_numbers"] = []
            row["braille_unicode"] = ""
    return {
        "table": name,
        "language": language,
        "level": level,
        "category": category,
        "verification": status,
        "notes": notes,
        "sources": sources or [],
        "symbols": dedupe(symbols),
    }


def build_ueb() -> dict[str, dict[str, Any]]:
    letters = [
        entry(
            letter,
            dots,
            f"letter {letter}",
            status=VERIFIED,
            description=f"The letter {letter} occupies a single cell.",
            pronunciation=letter,
            examples=[letter * 2, f"{letter}{letter}{letter}"],
            sources=[UEB_SOURCE],
        )
        for letter, dots, _ in UEB_LETTERS
    ]

    digits = [("1", "1"), ("2", "12"), ("3", "14"), ("4", "145"), ("5", "15"),
              ("6", "124"), ("7", "1245"), ("8", "125"), ("9", "24"), ("0", "245")]
    numbers = [
        entry(
            digit,
            dots,
            f"digit {digit}",
            status=VERIFIED,
            description=(
                f"After the numeric indicator, the digit {digit} is written with the cell that "
                f"carries the letter {chr(ord('a') + int(digit) - 1) if digit != '0' else 'j'}."
            ),
            examples=[f"{digit}{digit}", f"1{digit}"],
            notes="Written only in numeric mode, i.e. directly after the numeric indicator.",
            sources=[UEB_SOURCE],
        )
        for digit, dots in digits
    ]

    punctuation = []
    for row in UEB_PUNCTUATION:
        print_text, dots, name, status = row[0], row[1], row[2], row[3]
        variant = row[4] if len(row) > 4 else ""
        punctuation.append(
            entry(
                print_text,
                dots,
                name,
                status=status,
                examples=[f"a{print_text}b"] if print_text.strip() else [],
                notes="" if status == VERIFIED else "Confirm against the official UEB punctuation rules before teaching.",
                sources=[UEB_SOURCE] if status == VERIFIED else [],
                variant=variant,
            )
        )

    indicators = [
        entry(
            key,
            dots,
            name,
            status=status,
            description=f"Indicator that precedes a related group of cells.",
            examples=[],
            notes="" if status == VERIFIED else "Confirm before teaching.",
            sources=[UEB_SOURCE] if status == VERIFIED else [],
        )
        for key, dots, name, status in UEB_INDICATORS
    ]

    grade1 = [
        entry(
            entry_row["symbol"],
            _join_dots(entry_row["dot_numbers"]),
            entry_row["name"],
            status=VERIFIED,
            description="Grade 1 (uncontracted) cell.",
            sources=[UEB_SOURCE],
        )
        for entry_row in letters
    ]
    grade1 += [
        entry("0-9", "3456,1,12,14,145,15,124,1245,125,24,245", "numeric mode", status=VERIFIED,
              description="Numeric indicator followed by digits 1-0.", sources=[UEB_SOURCE])
    ]

    grade2_rows: list[dict[str, Any]] = []
    for symbol, dots, kind, condition, join_next, examples in UEB_GRADE2_GROUPSIGNS:
        grade2_rows.append(
            entry(
                symbol,
                dots,
                f"{kind.replace('_', ' ')} {symbol}",
                status=PROVISIONAL,
                description=(
                    "Indicates the letter combination shown in its print form. "
                    f"It may be used {condition.replace('_', ' ')} of a word."
                ),
                examples=examples.split(),
                notes="Provisional: check the exact UEB conditions and lower-cell signs against the rulebook.",
                contraction_type=kind,
                condition=condition,
                join_next=join_next.lower() == "true",
                sources=[],
            )
        )
    for symbol, dots, name in UEB_GRADE2_WORDSIGNS:
        grade2_rows.append(
            entry(
                symbol,
                dots,
                name,
                status=PROVISIONAL,
                description="Represents the whole word and may not be used inside another word.",
                examples=[],
                notes="Provisional: check against the UEB rulebook.",
                contraction_type="wordsign",
                condition="standalone_word",
                sources=[],
            )
        )

    math_rows = []
    for row in UEB_MATH:
        symbol, dots, name, category, status = row[0], row[1], row[2], row[3], row[4]
        variant = row[5] if len(row) > 5 else ""
        math_rows.append(
            entry(
                symbol,
                dots,
                name,
                status=status,
                examples=[],
                notes="" if status != NEEDS else "No mapping supplied; add the official UEB technical mapping.",
                category=category,
                sources=[],
                variant=variant,
            )
        )
    science_rows = []
    for row in UEB_SCIENCE:
        symbol, dots, name, category, status = row[0], row[1], row[2], row[3], row[4]
        variant = row[5] if len(row) > 5 else ""
        science_rows.append(
            entry(
                symbol,
                dots,
                name,
                status=status,
                examples=[],
                category=category,
                sources=[],
                variant=variant,
                notes="" if status != NEEDS else "No mapping supplied; add the official UEB technical mapping.",
            )
        )

    meta = {
        "id": "ueb",
        "name": "Unified English Braille",
        "language": "en",
        "version": "UEB rulebook (2012/2018 consolidated revision)",
        "description": "Unified English Braille, the English literary braille standard.",
        "notes": (
            "Alphabetic cells and the numeric system are marked verified. Punctuation, Grade 2 "
            "contractions, mathematics and science tables are partial and must be checked against "
            "an official UEB reference before being used for certification-level teaching."
        ),
        "sources": [UEB_SOURCE],
        "languages": {
            "en": {"standard": "ueb", "default": True, "native_name": "English"}
        },
        "tables": {
            "letters": "letters.json",
            "numbers": "numbers.json",
            "punctuation": "punctuation.json",
            "indicators": "indicators.json",
            "grade1": "grade1.json",
            "grade2": "grade2.json",
            "math": "math.json",
            "science": "science.json",
        },
    }

    return {
        "standard.json": meta,
        "letters.json": table(
            "letters", "en", "grade1", "letters", VERIFIED, letters,
            notes="The canonical alphabetic cell inventory.",
            sources=[UEB_SOURCE],
        ),
        "numbers.json": table(
            "numbers", "en", "grade1", "numbers", VERIFIED, numbers,
            notes="Digits reuse letters a-j and are only valid in numeric mode.",
            sources=[UEB_SOURCE],
        ),
        "punctuation.json": table(
            "punctuation", "en", "grade1", "punctuation", PROVISIONAL, punctuation,
            notes="Rows marked requires_verification intentionally carry no cell.",
        ),
        "indicators.json": table(
            "indicators", "en", "grade1", "indicators", PROVISIONAL, indicators,
            notes="Indicator names are referenced by the engine (capital, capital_word, number, letter, group).",
        ),
        "grade1.json": table(
            "grade1", "en", "grade1", "grade1", VERIFIED, grade1,
            notes=(
                "Mirrors letters.json for level filtering and lesson authoring. "
                "letters.json remains the canonical inventory; tests assert the two agree."
            ),
            sources=[UEB_SOURCE],
        ),
        "grade2.json": table(
            "grade2", "en", "grade2", "contractions", PROVISIONAL, grade2_rows,
            notes=(
                "Starter set of groupsigns, lower-cell signs and wordsigns. Conditions are data, "
                "so context-dependent behaviour requires no code change."
            ),
        ),
        "math.json": table("math", "en", "math", "math", PROVISIONAL, math_rows,
                           notes="UEB technical (mathematical) notation."),
        "science.json": table("science", "en", "science", "science", PROVISIONAL, science_rows,
                              notes="UEB technical notation for units, Greek letters and chemical formulas."),
    }


def build_arabic() -> dict[str, dict[str, Any]]:
    letters = [
        entry(
            letter,
            dots,
            name,
            status=PROVISIONAL,
            pronunciation=name,
            description=f"The Arabic letter {name} written in one cell.",
            notes=ARABIC_NOTE,
            examples=[],
            sources=[],
        )
        for letter, dots, name in ARABIC_LETTERS
    ]
    letters.append(
        entry(
            "\u0644\u0627",
            "123456",
            "\u0644\u0627\u0645 \u0623\u0644\u0641 (lam-alef ligature)",
            status=PROVISIONAL,
            description="The lam-alef ligature occupies one full cell.",
            notes=ARABIC_NOTE,
            sources=[],
        )
    )

    digits = [("1", "1"), ("2", "12"), ("3", "14"), ("4", "145"), ("5", "15"),
              ("6", "124"), ("7", "1245"), ("8", "125"), ("9", "24"), ("0", "245")]
    numbers = [
        entry(
            digit,
            dots,
            f"digit {digit}",
            status=PROVISIONAL,
            description="Numeric mode cell.",
            notes=ARABIC_NOTE,
            sources=[],
        )
        for digit, dots in digits
    ]

    punctuation = []
    for row in ARABIC_PUNCTUATION:
        symbol, dots, name, status = row[0], row[1], row[2], row[3]
        variant = row[4] if len(row) > 4 else ""
        punctuation.append(
            entry(symbol, dots, name, status=status, examples=[], sources=[], variant=variant,
                 notes=ARABIC_NOTE if status == PROVISIONAL else "No official mapping supplied.")
        )
    indicators = [
        entry(key, dots, name, status=status, examples=[], sources=[],
             notes="Confirm against the official Arabic Braille 2002 indicator list.")
        for key, dots, name, status in ARABIC_INDICATORS
    ]
    grade1 = [
        entry(
            row["symbol"],
            _join_dots(row["dot_numbers"]),
            row["name"],
            status=PROVISIONAL,
            description="Grade 1 (uncontracted) cell.",
            notes=ARABIC_NOTE,
            sources=[],
        )
        for row in letters
    ]
    grade2 = [
        entry(
            "\u0644\u0627",
            "123456",
            "\u0627\u062e\u062a\u0635\u0627\u0631 lam-alef",
            status=PROVISIONAL,
            description="Abbreviation for the lam-alef ligature.",
            examples=["\u0648\u0644\u0627", "\u0644\u0627\u0645\u0627"],
            notes="Confirm the full Arabic Grade 2 abbreviation list against the official table.",
            contraction_type="abbreviation",
            condition="any",
            sources=[],
        )
    ]
    math_rows = []
    for row in ARABIC_MATH:
        symbol, dots, name, category, status = row[0], row[1], row[2], row[3], row[4]
        math_rows.append(
            entry(symbol, dots, name, status=status, category=category, examples=[], sources=[],
                 notes=ARABIC_NOTE if status == PROVISIONAL else "No official mapping supplied.")
        )
    science_rows = []
    for row in ARABIC_SCIENCE:
        symbol, dots, name, category, status = row[0], row[1], row[2], row[3], row[4]
        science_rows.append(
            entry(symbol, dots, name, status=status, category=category, examples=[], sources=[],
                 notes="No official Arabic scientific notation table was supplied. Requires verification.")
        )

    meta = {
        "id": "arabic_2002",
        "name": "Arabic Braille 2002",
        "language": "ar",
        "version": "2002 (Arab League Braille standard) - DATASET NOT YET SUPPLIED",
        "description": "Arabic literary braille as standardised in 2002.",
        "notes": ARABIC_NOTE,
        "sources": [],
        "languages": {
            "ar": {"standard": "arabic_2002", "default": True, "native_name": "\u0627\u0644\u0639\u0631\u0628\u064a\u0629"}
        },
        "tables": {
            "letters": "letters.json",
            "numbers": "numbers.json",
            "punctuation": "punctuation.json",
            "indicators": "indicators.json",
            "grade1": "grade1.json",
            "grade2": "grade2.json",
            "math": "math.json",
            "science": "science.json",
        },
    }

    return {
        "standard.json": meta,
        "letters.json": table("letters", "ar", "grade1", "letters", PROVISIONAL, letters, notes=ARABIC_NOTE),
        "numbers.json": table("numbers", "ar", "grade1", "numbers", PROVISIONAL, numbers, notes=ARABIC_NOTE),
        "punctuation.json": table("punctuation", "ar", "grade1", "punctuation", PROVISIONAL, punctuation,
                                  notes=ARABIC_NOTE),
        "indicators.json": table("indicators", "ar", "grade1", "indicators", PROVISIONAL, indicators,
                                 notes=ARABIC_NOTE),
        "grade1.json": table("grade1", "ar", "grade1", "grade1", PROVISIONAL, grade1, notes=ARABIC_NOTE),
        "grade2.json": table("grade2", "ar", "grade2", "contractions", PROVISIONAL, grade2,
                             notes="Placeholder. The official Arabic Grade 2 abbreviation table is required."),
        "math.json": table("math", "ar", "math", "math", PROVISIONAL, math_rows, notes=ARABIC_NOTE),
        "science.json": table("science", "ar", "science", "science", PROVISIONAL, science_rows,
                              notes="No official Arabic science notation table supplied."),
    }


def write_tree(base: Path, files: dict[str, dict[str, Any]], *, force: bool, check_only: bool) -> list[str]:
    written: list[str] = []
    for filename, payload in files.items():
        target = base / filename
        if target.exists() and not force:
            continue
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if check_only:
            written.append(str(target.relative_to(ROOT)))
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.append(str(target.relative_to(ROOT)))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="overwrite existing dataset files")
    parser.add_argument("--check", action="store_true", help="list files that would be written")
    args = parser.parse_args(argv)

    report: list[str] = []
    report += write_tree(STANDARDS_DIR / "ueb", build_ueb(), force=args.force, check_only=args.check)
    report += write_tree(
        STANDARDS_DIR / "arabic_2002", build_arabic(), force=args.force, check_only=args.check
    )
    if report:
        for line in report:
            print(("would write " if args.check else "wrote ") + line)
    else:
        print("All dataset files already exist. Use --force to overwrite (this discards edits).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
