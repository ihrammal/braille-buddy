"""Apply source-backed draft corrections without claiming human verification.

The supplied UEB 2024 rulebook is the authority. Page numbers below identify
the actual source symbols. New rows remain provisional pending individual review.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def citation(page: int, section: str) -> dict:
    return {
        "source_id": "ueb_rules_2024", "source_title": "Rules of Unified English Braille",
        "source_authority": "International Council on English Braille",
        "source_version": "Third Edition", "source_year": "2024",
        "source_location": "braille references/Rules-of-Unified-English-Braille-2024.pdf",
        "page_or_section": f"{section}; printed p.{page - 28}; PDF p.{page}",
        "verification_status": "provisional", "verified_by": "", "verification_date": "",
        "notes": "Source transcription checked by Codex on 2026-10-14; individual human review pending.",
    }


PUNCTUATION = {
    ".": ("⠲", 103, "7"), ",": ("⠂", 103, "7"), ";": ("⠆", 103, "7"),
    ":": ("⠒", 103, "7"), "!": ("⠖", 103, "7"), "?": ("⠦", 103, "7.5"),
    "'": ("⠄", 103, "7.6"), "-": ("⠤", 103, "7.2"),
    "(": ("⠐⠣", 103, "7.1"), ")": ("⠐⠜", 103, "7.1"),
    "*": ("⠐⠔", 50, "3.3"), "&": ("⠈⠯", 49, "3.1"),
    "@": ("⠈⠁", 49, "3.7"), "$": ("⠈⠎", 49, "3.10"),
    "%": ("⠨⠴", 50, "3.21"), "/": ("⠸⠌", 103, "7.4"),
    "+": ("⠐⠖", 209, "11.2"), "=": ("⠐⠶", 209, "11.2"),
    "#": ("⠸⠹", 50, "3.19"), "<": ("⠈⠣", 209, "11.2"),
    ">": ("⠈⠜", 209, "11.2"), "_": ("⠨⠤", 104, "7.2"),
    "~": ("⠈⠔", 50, "3.25"), "\\": ("⠸⠡", 103, "7.1"),
    "[": ("⠨⠣", 103, "7.1"), "]": ("⠨⠜", 103, "7.1"),
    "{": ("⠸⠣", 103, "7.1"), "}": ("⠸⠜", 103, "7.1"),
    "^": ("⠈⠢", 50, "3.6 caret, not a superscript indicator"),
    "|": ("⠸⠳", 345, "Appendix 3 vertical bar"),
}

MATH = {
    **{s: PUNCTUATION[s] for s in ("+", "=", "<", ">", "(", ")", ".", "%", ":", "^", "_")},
    "−": ("⠐⠤", 209, "11.2"), "×": ("⠐⠦", 209, "11.2"),
    "÷": ("⠐⠌", 209, "11.2"), "≤": ("⠸⠈⠣", 347, "Appendix 3 symbols list"),
    "≥": ("⠸⠈⠜", 347, "Appendix 3 symbols list"), "±": ("⠸⠖", 345, "Appendix 3 symbols list"),
    "√": ("⠩", 214, "11.5 opening radical; must be paired with closing radical"),
    "∧": ("⠈⠦", 335, "Appendix 3 symbols list"), "∨": ("⠈⠖", 335, "Appendix 3 symbols list"),
    "∂": ("⠈⠙", 333, "Appendix 3 symbols list"), "∫": ("⠮", 324, "Appendix 3 integral; grade 1 mode"),
    "∞": ("⠼⠿", 332, "Appendix 3 symbols list"), "∈": ("⠘⠑", 338, "Appendix 3 symbols list"),
    "∠": ("⠸⠪", 345, "Appendix 3 symbols list"), "∥": ("⠼⠇", 332, "Appendix 3 symbols list"),
    "⟂": ("⠼⠤", 332, "Appendix 3 symbols list"),
    "△": ("⠫⠼⠉", 216, "11.7 regular triangle; shape mode"),
    "○": ("⠫⠿", 216, "11.7 circle; shape mode"),
}

GREEK = {"α": "a", "β": "b", "γ": "g", "δ": "d", "λ": "l", "μ": "m", "π": "p", "σ": "s", "φ": "f", "ω": "w"}


def apply() -> list[dict]:
    import sys
    sys.path.insert(0, str(ROOT))
    from app.braille.patterns import unicode_to_cells
    alphabet = json.loads((ROOT / "standards/ueb/letters.json").read_text(encoding="utf-8"))
    letters = {r["symbol"]: r["braille_unicode"] for r in alphabet["symbols"]}
    report = []
    for name in ("numbers", "punctuation", "math", "science"):
        path = ROOT / "standards/ueb" / f"{name}.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        if name == "science":
            for digit, symbol in enumerate("⁰¹²³⁴⁵⁶⁷⁸⁹"):
                if not any(row["symbol"] == symbol for row in payload["symbols"]):
                    payload["symbols"].append({"id": f"science-superscript-{digit}", "symbol": symbol,
                                               "name": f"superscript {digit}", "category": "science"})
        for row in payload["symbols"]:
            symbol = row["symbol"]
            if name == "math" and symbol == "∠°":
                row.update(cells=[], dot_numbers=[], braille_unicode="", verification="conflicting",
                           notes="The old composite angle/degrees mapping has no supporting source. Not teachable until resolved.")
                continue
            mapping = None
            if name == "numbers" and symbol in "0123456789":
                mapping = (letters["j" if symbol == "0" else chr(96 + int(symbol))], 93, "6.1 digits in numeric mode")
            elif name == "punctuation":
                mapping = PUNCTUATION.get(symbol)
            elif name == "math":
                mapping = MATH.get(symbol)
            elif name == "science":
                if symbol in GREEK:
                    mapping = ("⠨" + letters[GREEK[symbol]], 81 if symbol in "σφω" else 80, "4.5 Greek letters")
                elif symbol in ("H₂O", "CO₂"):
                    mapping = ("⠠⠓⠰⠢⠼⠃⠠⠕" if symbol == "H₂O" else "⠠⠉⠠⠕⠰⠢⠼⠃", 218, "11.9.1 chemistry; 11.4 subscripts")
                elif len(symbol) == 1 and symbol in "₀₁₂₃₄₅₆₇₈₉":
                    digit = "₀₁₂₃₄₅₆₇₈₉".index(symbol)
                    mapping = ("⠰⠢⠼" + letters["j" if digit == 0 else chr(96 + digit)], 213, "11.4.2 isolated subscript number")
                elif len(symbol) == 1 and symbol in "⁰¹²³⁴⁵⁶⁷⁸⁹":
                    digit = "⁰¹²³⁴⁵⁶⁷⁸⁹".index(symbol)
                    mapping = ("⠰⠔⠼" + letters["j" if digit == 0 else chr(96 + digit)], 213, "11.4.2 isolated superscript number")
                elif symbol.isascii() and symbol.isalpha():
                    braille = "".join(("⠠" if ch.isupper() else "") + letters[ch.lower()] for ch in symbol)
                    mapping = (braille, 218 if row.get("category") == "chemistry" else 73, "11.9.1 chemical elements" if row.get("category") == "chemistry" else "4.1 letters; section 8 capitals; ordinary unit abbreviations")
            if mapping is None:
                continue
            if row.get("verification") == "verified":
                raise SystemExit(f"Refusing to overwrite human-verified mapping {row['id']}")
            braille, page, section = mapping
            before = row.get("braille_unicode")
            cells = [list(c) for c in unicode_to_cells(braille)]
            row.update(cells=cells, dot_numbers=[d for c in cells for d in c], braille_unicode=braille,
                       verification="provisional", source=[citation(page, section)])
            if name == "math" and symbol in {"^", "_", "√"}:
                row["name"] = {"^": "caret (printed sign)", "_": "underscore (printed sign)", "√": "opening radical (square root)"}[symbol]
            row["notes"] = "Source-backed draft correction; individual human review pending."
            report.append({"entry_id": row["id"], "table": name, "symbol": symbol,
                           "previous_braille": before, "candidate_braille": braille,
                           "candidate_cells": cells, "source_page": page, "source_section": section,
                           "review_status": "AWAITING_HUMAN_REVIEW"})
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    indicators_path = ROOT / "standards/ueb/indicators.json"
    indicators = json.loads(indicators_path.read_text(encoding="utf-8"))
    if not any(row["symbol"] == "radical_end" for row in indicators["symbols"]):
        indicators["symbols"].append({"id": "indicators-radical-end", "symbol": "radical_end", "name": "closing radical",
                                      "cells": [[3, 4, 6]], "dot_numbers": [3, 4, 6], "braille_unicode": "⠬",
                                      "verification": "provisional", "source": [citation(214, "11.5 closing radical")]})
    indicator_mappings = {
        "capital": ("⠠", 117, "8.3.1 capital letter prefix"),
        "capital_word": ("⠠⠠", 117, "8 capitals word indicator"),
        "number": ("⠼", 93, "6 numeric mode"),
        "letter": ("⠰", 85, "5.2 grade 1 symbol indicator; letter disambiguation"),
        "grade1_symbol": ("⠰", 85, "5.2 grade 1 symbol indicator"),
        "grade1_passage": ("⠰⠰⠰", 85, "5 grade 1 passage indicator"),
        "radical_end": ("⠬", 214, "11.5 closing radical"),
    }
    for row in indicators["symbols"]:
        mapping = indicator_mappings.get(row["symbol"])
        if mapping is None:
            continue
        if row.get("verification") == "verified":
            raise SystemExit(f"Refusing to overwrite human-verified mapping {row['id']}")
        braille, page, section = mapping
        cells = [list(c) for c in unicode_to_cells(braille)]
        row.update(cells=cells, dot_numbers=[d for c in cells for d in c], braille_unicode=braille,
                   verification="provisional", source=[citation(page, section)])
        report.append({"entry_id": row["id"], "table": "indicators", "symbol": row["symbol"],
                       "candidate_braille": braille, "candidate_cells": cells, "source_page": page,
                       "source_section": section, "review_status": "AWAITING_HUMAN_REVIEW"})
    indicators_path.write_text(json.dumps(indicators, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    review = ROOT / "source_material/review/ueb_core_corrections_2026-10-14.json"
    review.write_text(json.dumps({"source_id": "ueb_rules_2024", "records": report}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(f"Applied {len(apply())} source-backed draft mappings; no new verified claims.")
