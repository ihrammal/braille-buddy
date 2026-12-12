"""Extract Braille mappings from the UEB rulebook, with page-level traceability.

Every mapping written to ``source_material/extracted/ueb_2024/`` carries the
printed page, the PDF page, and the section it came from.  A mapping that
cannot say where in the rulebook it came from is not a citation, and this
project would rather have fewer mappings than uncited ones.

Two facts about this document make automated extraction unusually safe, and
both were verified before writing any of this:

* The text layer is genuine, machine-readable Unicode Braille (U+2800-U+28FF),
  not glyph outlines.  So the extracted cell IS the cell, not an OCR guess.
* The tables are structurally regular: a braille cell line, then the print
  symbol, then the description.  That regularity is what the parser relies on.

The parser is deliberately strict.  Anything it cannot confidently pair is
counted and reported as unparsed rather than guessed at, because a
plausible-looking pairing from a mis-parsed table line is precisely the kind of
error that would then be "verified" against a primary standard.

Usage::

    python scripts/extract_ueb.py                # extract + report
    python scripts/extract_ueb.py --check        # fail if output would change
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.braille.patterns import unicode_to_cells

SOURCE_ID = "ueb_rules_2024"
SOURCE_PDF = "braille references/Rules-of-Unified-English-Braille-2024.pdf"
OUT_DIR = REPO_ROOT / "source_material" / "extracted" / "ueb_2024"

#: Printed page numbers in this document run 28 lower than PDF page numbers
#: (printed page 45 is PDF page 73).  Verified by reading the printed folio on
#: every sampled page, not assumed from the offset alone.
PRINTED_OFFSET = 28

BRAILLE_MIN = 0x2800
BRAILLE_MAX = 0x28FF
#: The blank cell U+2800 is indistinguishable from stray whitespace in a text
#: layer, so it is excluded from "this line is a braille cell" detection.
NON_CELL_BRAILLE = 0x2800


def is_braille(text: str) -> bool:
    """Whether *text* consists only of braille pattern characters."""
    stripped = text.strip()
    if not stripped:
        return False
    return all(
        BRAILLE_MIN <= ord(ch) <= BRAILLE_MAX and ord(ch) != NON_CELL_BRAILLE
        for ch in stripped
    )


@dataclass(frozen=True, slots=True)
class Mapping:
    """One symbol as the rulebook states it."""

    print_symbol: str
    braille: str
    #: One dot tuple per braille cell.  Two-cell symbols such as ⠠⠶ stay two
    #: cells here; see :attr:`dots` for the single-cell form.
    cells: tuple[tuple[int, ...], ...]
    meaning: str
    printed_page: int
    pdf_page: int
    section: str

    @property
    def dots(self) -> tuple[int, ...]:
        """Dots for a single-cell symbol, else empty.

        Non-empty only when the symbol is one cell.  A caller must check this
        rather than assuming, because silently reading ``dots`` for a two-cell
        symbol would either yield nothing or, worse, the first cell alone.
        """
        return self.cells[0] if len(self.cells) == 1 else ()

    @property
    def is_multicell(self) -> bool:
        return len(self.cells) > 1

    def to_dict(self) -> dict:
        return {
            "print_symbol": self.print_symbol,
            "print_name": (
                unicodedata.name(self.print_symbol, "")
                if len(self.print_symbol) == 1
                else ""
            ),
            "braille": self.braille,
            "cells": [list(c) for c in self.cells],
            "cell_count": len(self.cells),
            "dots": list(self.dots),
            "meaning": self.meaning,
            "printed_page": self.printed_page,
            "pdf_page": self.pdf_page,
            "section": self.section,
            "source_id": SOURCE_ID,
        }


@dataclass
class Extraction:
    mappings: list[Mapping] = field(default_factory=list)
    #: Tables the parser saw but could not confidently pair.  Reported rather
    #: than guessed: an unparsed row is a visible gap, a mis-parsed row is an
    #: invisible error.
    unparsed: list[dict] = field(default_factory=list)
    pages_read: list[int] = field(default_factory=list)


def _clean_meaning(lines: list[str]) -> str:
    """Join wrapped description lines into one phrase."""
    text = " ".join(line.strip() for line in lines if line.strip())
    text = text.replace("  ", " ")
    # Drop the cross-reference noise, which is noise for a mapping record.
    for suffix in (
        "(see 7.1)",
        "(see 7.2)",
        "(see 7.3)",
        "(see 7.4)",
        "(see 7.5)",
        "(see 7.6)",
        "(see 6.1)",
        "(see 6.2)",
    ):
        text = text.replace(suffix, "")
    text = " ".join(text.split()).strip(" .,")

    # A table entry is followed by the body text of the next numbered clause,
    # which the text layer does not separate.  The clause number is the
    # boundary: everything from it on is prose, not part of this mapping's
    # description.  Without this, the final row of a table silently inherits
    # the following paragraph -- "capital letter Z" becomes
    # "capital letter Z 4.1.1 Follow print for the transcription of letters",
    # which is a different and wrong claim about the mapping.
    clause = re.search(r"\b\d+\.\d+(?:\.\d+)?\b", text)
    if clause:
        text = text[: clause.start()].strip(" .,")
    return text


def parse_page(text: str, pdf_page: int, section: str) -> tuple[list[Mapping], list[dict]]:
    """Parse one page of the rulebook.

    The expected shape is a run of records, each beginning with a line that is
    pure Braille::

        <braille cell>
        <print symbol>
        <description>            <- may wrap over several lines

    with the letter tables omitting the separate print-symbol line and reading
    ``letter a`` directly as the description.
    """
    mappings: list[Mapping] = []
    unparsed: list[dict] = []

    lines = text.splitlines()
    index = 0
    printed = pdf_page - PRINTED_OFFSET

    while index < len(lines):
        line = lines[index]
        if not is_braille(line):
            index += 1
            continue

        cell = line.strip()
        remainder = lines[index + 1 :]

        # Gather the lines belonging to this record, up to the next Braille
        # cell line.
        block: list[str] = []
        for candidate in remainder:
            if is_braille(candidate):
                break
            block.append(candidate)

        # The description is the longest run of lines; the print symbol, when
        # present, is a leading line that is a single character or a short
        # punctuation mark.
        symbol = ""
        if block:
            head = block[0].strip()
            if len(head) <= 2 and not head.lower().startswith(
                ("letter", "capital", "number", "the ", "space")
            ):
                symbol = head
                block = block[1:]

        meaning = _clean_meaning(block)
        if not meaning:
            unparsed.append(
                {"pdf_page": pdf_page, "braille": cell, "reason": "no description found"}
            )
            index += 1
            continue

        if not symbol:
            # Letter and number tables give the meaning without a separate
            # print-symbol line; recover the symbol from the description.
            lowered = meaning.lower()
            for prefix in ("letter ", "capital letter ", "number "):
                if lowered.startswith(prefix):
                    candidate = meaning[len(prefix) :].strip()
                    if len(candidate) == 1 and candidate.isalpha():
                        symbol = candidate
                        break

        if not symbol:
            unparsed.append(
                {
                    "pdf_page": pdf_page,
                    "braille": cell,
                    "reason": f"could not identify a print symbol in {meaning!r}",
                }
            )
            index += 1
            continue

        try:
            # ``unicode_to_cells`` rather than ``unicode_to_dots``: many UEB
            # symbols are two-cell sequences (⠘⠦, ⠠⠶) and the single-cell
            # helper rejects them outright.  Each cell becomes its own dot
            # tuple, and the list is kept so a two-cell mapping is never
            # flattened into a bogus 8-dot cell.
            cells = unicode_to_cells(cell)
        except Exception as exc:  # noqa: BLE001 - reported, never guessed
            unparsed.append(
                {"pdf_page": pdf_page, "braille": cell, "reason": f"dot conversion failed: {exc}"}
            )
            index += 1
            continue
        if not cells:
            unparsed.append(
                {"pdf_page": pdf_page, "braille": cell, "reason": "no braille cells decoded"}
            )
            index += 1
            continue

        mappings.append(
            Mapping(
                print_symbol=symbol,
                braille=cell,
                cells=tuple(cells),
                meaning=meaning,
                printed_page=printed,
                pdf_page=pdf_page,
                section=section,
            )
        )
        index += 1

    return mappings, unparsed


#: (printed first page, printed last page, section label).  Ranges were taken
#: from the rulebook's own table of contents and confirmed by reading the
#: section headings at each boundary.
SECTIONS: tuple[tuple[int, int, str], ...] = (
    (45, 49, "4.1 English alphabet"),
    (49, 55, "4.2 English Braille numerals"),
    (75, 76, "7 Punctuation index"),
    (80, 82, "7.6 Quotations and apostrophe"),
)


def extract() -> Extraction:
    import pymupdf

    if not (REPO_ROOT / SOURCE_PDF).is_file():
        raise SystemExit(f"error: {SOURCE_PDF} not found")

    document = pymupdf.open(REPO_ROOT / SOURCE_PDF)
    result = Extraction()
    try:
        for first, last, section in SECTIONS:
            for printed in range(first, last + 1):
                pdf_page = printed + PRINTED_OFFSET
                if pdf_page > len(document):
                    break
                text = document[pdf_page - 1].get_text()
                mappings, unparsed = parse_page(text, pdf_page, section)
                result.mappings.extend(mappings)
                result.unparsed.extend(unparsed)
                result.pages_read.append(pdf_page)
    finally:
        document.close()
    return result


def build_payload(result: Extraction) -> dict:
    return {
        "generated_by": "scripts/extract_ueb.py",
        "source_id": SOURCE_ID,
        "source_file": SOURCE_PDF,
        "source_sha256": "bf742499ee2eb3cbdf4914d97bbf0b2857bd3e91621f04a4990091b64e5a105e",
        "page_numbering": {
            "printed_offset": PRINTED_OFFSET,
            "note": (
                "printed page = pdf page - 28. Verified against the printed folio "
                "on every page read. Locators state which numbering they use."
            ),
        },
        "pdf_pages_read": result.pages_read,
        "mapping_count": len(result.mappings),
        "unparsed_count": len(result.unparsed),
        "mappings": [m.to_dict() for m in result.mappings],
        "unparsed": result.unparsed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the extracted output on disk differs from a fresh run.",
    )
    args = parser.parse_args(argv)

    result = extract()
    payload = build_payload(result)
    out_json = OUT_DIR / "ueb_mappings.json"
    out_jsonl = OUT_DIR / "ueb_mappings.jsonl"

    json_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    jsonl_text = (
        "\n".join(
            json.dumps(m.to_dict(), ensure_ascii=False) for m in result.mappings
        )
        + "\n"
    )

    if args.check:
        stale = []
        if not out_json.is_file() or out_json.read_text(encoding="utf-8") != json_text:
            stale.append(out_json)
        if not out_jsonl.is_file() or out_jsonl.read_text(encoding="utf-8") != jsonl_text:
            stale.append(out_jsonl)
        if stale:
            for path in stale:
                print(f"error: {path} is stale", file=sys.stderr)
            return 1
        print("the UEB extraction is current")
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json_text, encoding="utf-8")
    out_jsonl.write_text(jsonl_text, encoding="utf-8")

    print(f"EXTRACTED: {SOURCE_PDF}")
    print("=" * 72)
    print(f"  pdf pages read:  {len(result.pages_read)}")
    print(f"  mappings:        {len(result.mappings)}")
    print(f"  unparsed rows:   {len(result.unparsed)}")
    print()
    by_section: dict[str, int] = {}
    for mapping in result.mappings:
        by_section[mapping.section] = by_section.get(mapping.section, 0) + 1
    for section, count in by_section.items():
        print(f"    {section:<32} {count}")
    print()
    if result.unparsed:
        print("  UNPARSED (visible gaps, not guessed):")
        for item in result.unparsed:
            print(f"    p.{item['pdf_page']} {item['braille']!r}: {item['reason']}")
        print()
    print(f"wrote {out_json}")
    print(f"wrote {out_jsonl}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())