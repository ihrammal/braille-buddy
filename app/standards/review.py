"""Phase 3C review data: extraction QA, source comparison, and review queues.

Extraction is not verification, and this module keeps the two apart in
data as sharply as the project keeps them apart in policy.  Everything it
builds is *candidate* material: reports a human reads, queues a human
works through, batches a human signs off one entry at a time.  Nothing
here writes to ``standards/``, and nothing here may set a status to
``verified`` — the only path to ``verified`` in this project is
:func:`app.standards.promotion.evaluate_promotion`, one named reviewer,
one cited location, one entry at a time.

Four vocabularies are defined here because the reports and queues must
say exactly what they mean:

* **Extraction QA classes** — how trustworthy an extracted record is
  (``CRITICAL``, ``WARNING``, ``REVIEW_REQUIRED``, ``MATCH``).
* **Comparison classes** — how a current project row relates to the
  extracted primary source (``EXACT_MATCH`` ... ``EXTRACTION_UNCERTAIN``).
* **Review statuses** — where a queue record sits in the human workflow.
  The stored dataset status stays whatever it already is (usually
  ``provisional`` or ``placeholder``); ``review_status`` lives only in
  the queue files.
* **Arabic dataset states** — the distinction the placeholder safety
  rule depends on: ``CURRENT_PLACEHOLDER`` (what ships today),
  ``SOURCE_CANDIDATE`` (extracted but unchecked), ``REVIEWED`` (a human
  read the source for it), ``VERIFIED`` (promoted through the explicit
  workflow).

The queues record ``reviewer`` and ``review_date`` as null until a real
review has happened.  A queue that invents a reviewer is fabricated
provenance with extra steps, so the builders refuse to populate those
fields at all.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "QA_CRITICAL",
    "QA_WARNING",
    "QA_REVIEW_REQUIRED",
    "QA_MATCH",
    "QA_CLASSES",
    "COMPARISON_CLASSES",
    "UEB_REVIEW_STATUSES",
    "ARABIC_REVIEW_STATUSES",
    "ARABIC_DATASET_STATES",
    "ARABIC_CONTENT_TYPES",
    "ARABIC_PAGE_FLAGS",
    "ARABIC_FLAG_TO_CATEGORIES",
    "OCR_CONFIDENCE",
    "UEB_GROUPS",
    "UEB_BATCHES",
    "UEB_GROUP_BATCH",
    "SECTION_TO_TABLE",
    "EXCLUDED_TABLES",
    "ueb_group_for",
    "section_label_corroborated",
    "build_extraction_qa",
    "build_project_vs_source",
    "build_verification_queue",
    "build_arabic_page_index",
    "build_arabic_queue",
    "build_arabic_batches",
    "section_titles",
    "json_text",
    "csv_text",
    "write_json",
    "write_csv",
]

# --------------------------------------------------------------- vocabularies

QA_CRITICAL = "CRITICAL"
QA_WARNING = "WARNING"
QA_REVIEW_REQUIRED = "REVIEW_REQUIRED"
QA_MATCH = "MATCH"
#: Worst first: a record's classification is its worst issue.
QA_CLASSES = (QA_CRITICAL, QA_WARNING, QA_REVIEW_REQUIRED, QA_MATCH)
_QA_RANK = {name: rank for rank, name in enumerate(QA_CLASSES)}

CMP_EXACT_MATCH = "EXACT_MATCH"
CMP_SOURCE_DIFFERS = "SOURCE_DIFFERS"
CMP_PROJECT_ONLY = "PROJECT_ONLY"
CMP_SOURCE_ONLY = "SOURCE_ONLY"
CMP_CONTEXT_DIFFERENCE = "CONTEXT_DIFFERENCE"
CMP_RULE_DIFFERENCE = "RULE_DIFFERENCE"
CMP_EXTRACTION_UNCERTAIN = "EXTRACTION_UNCERTAIN"
COMPARISON_CLASSES = (
    CMP_EXACT_MATCH,
    CMP_SOURCE_DIFFERS,
    CMP_PROJECT_ONLY,
    CMP_SOURCE_ONLY,
    CMP_CONTEXT_DIFFERENCE,
    CMP_RULE_DIFFERENCE,
    CMP_EXTRACTION_UNCERTAIN,
)

# Queue-side workflow states.  These never enter standards/; they live in
# source_material/review/ and describe the *review*, not the data.
UEB_PENDING_REVIEW = "PENDING_REVIEW"
UEB_SOURCE_MATCH_READY = "SOURCE_MATCH_READY_FOR_REVIEW"
UEB_DISAGREEMENT_REVIEW = "DISAGREEMENT_REVIEW"
UEB_SOURCE_LOCATION_MISSING = "SOURCE_LOCATION_MISSING"
UEB_EXTRACTION_UNCERTAIN = "EXTRACTION_UNCERTAIN"
UEB_REVIEW_STATUSES = (
    UEB_PENDING_REVIEW,
    UEB_SOURCE_MATCH_READY,
    UEB_DISAGREEMENT_REVIEW,
    UEB_SOURCE_LOCATION_MISSING,
    UEB_EXTRACTION_UNCERTAIN,
)

ARABIC_NEEDS_VISUAL_CHECK = "NEEDS_VISUAL_CHECK"
ARABIC_OCR_CANDIDATE = "OCR_CANDIDATE"
ARABIC_SOURCE_MATCH_PENDING = "SOURCE_MATCH_PENDING_REVIEW"
ARABIC_VERIFIED = "VERIFIED"
ARABIC_REJECTED = "REJECTED"
ARABIC_CONFLICTING = "CONFLICTING"
ARABIC_REVIEW_STATUSES = (
    ARABIC_NEEDS_VISUAL_CHECK,
    "REVIEWED",
    ARABIC_OCR_CANDIDATE,
    ARABIC_SOURCE_MATCH_PENDING,
    ARABIC_VERIFIED,
    ARABIC_REJECTED,
    ARABIC_CONFLICTING,
)

ARABIC_CURRENT_PLACEHOLDER = "CURRENT_PLACEHOLDER"
ARABIC_SOURCE_CANDIDATE = "SOURCE_CANDIDATE"
ARABIC_REVIEWED = "REVIEWED"
ARABIC_VERIFIED_STATE = "VERIFIED"
ARABIC_DATASET_STATES = (
    ARABIC_CURRENT_PLACEHOLDER,
    ARABIC_SOURCE_CANDIDATE,
    ARABIC_REVIEWED,
    ARABIC_VERIFIED_STATE,
)

#: Page content types recorded in the Arabic page index.
ARABIC_CONTENT_TYPES = (
    "unclassified",
    "cover",
    "front_matter",
    "arabic_text_explanation",
    "braille_table",
    "mixed_text_and_table",
    "braille_practice",
    "blank",
    "other_notation",
)

#: Flags a visual triage pass may set on one page.  ``braille_table``
#: is computed from the content type, so it is never a triage input.
ARABIC_PAGE_FLAGS: tuple[str, ...] = (
    "arabic_letters",
    "punctuation",
    "numbers",
    "indicators",
    "grade2_abbreviations",
    "mathematics",
    "science",
    "other_notation",
)

#: Page flag -> the project tables that flag can point at.  One flag
#: may feed more than one table: the Arabic letters table and the
#: Grade 1 table are the same alphabet seen from two directions, and
#: a page may carry indicator rows inside another table.
ARABIC_FLAG_TO_CATEGORIES: dict[str, tuple[str, ...]] = {
    "arabic_letters": ("letters", "grade1"),
    "punctuation": ("punctuation",),
    "numbers": ("numbers",),
    "indicators": ("indicators",),
    "grade2_abbreviations": ("grade2",),
    "mathematics": ("math",),
    "science": ("science",),
}

#: How sure an extraction claim is.  Nothing an unreviewed extraction
#: produces may exceed ``none``: confidence is a review outcome, not a
#: property of running a parser.
OCR_CONFIDENCE = ("none", "low", "medium", "high")

# ------------------------------------------------------------ UEB queue shape

#: The eleven groups, in the order a reviewer walks them.
UEB_GROUPS: tuple[tuple[int, str, str], ...] = (
    (1, "cell-fundamentals", "Braille cell fundamentals"),
    (2, "alphabet", "alphabet"),
    (3, "punctuation", "punctuation"),
    (4, "capitalization", "capitalization"),
    (5, "numbers", "numbers"),
    (6, "indicators", "indicators"),
    (7, "grade-1", "Grade 1"),
    (8, "grade-2-foundations", "Grade 2 foundations"),
    (9, "contractions", "contractions"),
    (10, "shortforms", "shortforms"),
    (11, "contextual-rules", "contextual rules"),
)

#: The first review batches, named in the phase plan.
UEB_BATCHES: tuple[tuple[str, str], ...] = (
    ("UEB-BATCH-001", "Braille cell + alphabet"),
    ("UEB-BATCH-002", "Punctuation + capitalization"),
    ("UEB-BATCH-003", "Numbers + indicators"),
    ("UEB-BATCH-004", "Grade 1"),
    ("UEB-BATCH-005", "Grade 2 foundations"),
    ("UEB-BATCH-006", "Contractions and shortforms"),
)

#: Which group each batch collects.  Groups 9, 10 and 11 are all
#: contraction behaviour, so they share the batch the plan names for
#: contractions and shortforms; groups 1 and 2 share the first batch.
UEB_GROUP_BATCH: dict[str, str] = {
    "cell-fundamentals": "UEB-BATCH-001",
    "alphabet": "UEB-BATCH-001",
    "punctuation": "UEB-BATCH-002",
    "capitalization": "UEB-BATCH-002",
    "numbers": "UEB-BATCH-003",
    "indicators": "UEB-BATCH-003",
    "grade-1": "UEB-BATCH-004",
    "grade-2-foundations": "UEB-BATCH-005",
    "contractions": "UEB-BATCH-006",
    "shortforms": "UEB-BATCH-006",
    "contextual-rules": "UEB-BATCH-006",
}

#: Extracted section -> the project table it describes.  The extraction
#: covers three sections of the rulebook; every other table has no
#: primary-source coverage yet, which is a fact about the extraction and
#: never a fact about the data.
SECTION_TO_TABLE: dict[str, str] = {
    "4.1 English alphabet": "letters",
    "4.2 English Braille numerals": "numbers",
    "7 Punctuation index": "punctuation",
}

#: Tables held in the project that the primary extraction cannot speak
#: to.  Their technical sources are unverified references, so they are
#: reported as "awaiting a verifiable source" rather than queued against
#: one.
EXCLUDED_TABLES: dict[str, str] = {
    "math": "the mathematics mappings wait on ueb_technical_mathematics, "
            "which is an unverified reference and cannot verify anything",
    "science": "the science mappings wait on ueb_technical_science, "
               "which is an unverified reference and cannot verify anything",
}


def ueb_group_for(entry: Mapping[str, Any]) -> str | None:
    """Return the review group for one UEB project row, or ``None``.

    ``None`` means the row belongs to no group because no verifiable
    source covers it (the technical tables).  The rules are ordered and
    each row lands in exactly one group, so batches never double-book an
    entry.
    """
    entry_id = str(entry.get("id") or entry.get("entry_id") or "")
    prefix = entry_id.split("-", 1)[0]
    name = str(entry.get("name") or "").lower()
    contraction = str(entry.get("contraction_type") or "")
    condition = str(entry.get("condition") or "")

    if prefix == "cell" or name in ("the braille cell", "braille cell"):
        return "cell-fundamentals"
    if contraction == "shortform" or "shortform" in name:
        return "shortforms"
    if prefix == "letters":
        return "alphabet"
    if prefix == "punctuation":
        return "punctuation"
    if prefix == "indicators":
        if entry_id in ("indicators-000-capital", "indicators-001-capital_word"):
            return "capitalization"
        return "indicators"
    if prefix == "numbers":
        return "numbers"
    if prefix == "grade1":
        return "grade-1"
    if prefix == "grade2":
        # Wordsigns are the small whole-word core of Grade 2, a sign
        # whose condition restricts where it may be used is a contextual
        # rule, and the rest are the contraction set.
        if contraction == "wordsign":
            return "grade-2-foundations"
        if condition in ("word_start", "not_word_start", "not_word_end"):
            return "contextual-rules"
        return "contractions"
    return None


# ------------------------------------------------------------------ writers

def json_text(payload: Mapping[str, Any]) -> str:
    """Render *payload* as UTF-8 JSON with a trailing newline.

    Renderers and writers share this one definition so a ``--check`` run
    and a writing run can never disagree about what the file says.
    """
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def csv_text(rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> str:
    """Render *rows* as UTF-8 CSV with a fixed header.

    A fixed header keeps the file diffable and lets a reviewer sort it in
    a spreadsheet without the columns moving between runs.  Line endings
    are ``\\n`` in every mode, so a file written on one platform compares
    equal to a fresh render on another.
    """
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=list(columns), extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    for row in rows:
        cooked = {
            key: (
                json.dumps(value, ensure_ascii=False)
                if isinstance(value, (list, dict))
                else value
            )
            for key, value in row.items()
        }
        writer.writerow(cooked)
    return buffer.getvalue()


def write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    """Write *payload* as UTF-8 JSON with a trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json_text(payload), encoding="utf-8")
    return path


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> Path:
    """Write *rows* as UTF-8 CSV with a fixed header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(csv_text(rows, columns), encoding="utf-8", newline="")
    return path


# ------------------------------------------------------------- UEB extraction QA


def _flat_dots(cells: Sequence[Sequence[int]]) -> list[int]:
    return [int(dot) for cell in cells for dot in cell]


def _cell_char(dots: Sequence[int]) -> str:
    value = 0
    for dot in dots:
        value |= 1 << (int(dot) - 1)
    return chr(0x2800 + value)


def _qa_add(issues: list[dict], severity: str, code: str, detail: str) -> None:
    issues.append({"class": severity, "code": code, "detail": detail})


#: Section number -> the words of the label's own heading.  A heading of
#: ``None`` means the source document has no heading for that number.
SectionHeadings = Mapping[str, "str | None"]


def section_label_corroborated(label: str, heading: str | None) -> bool:
    """Whether *label* agrees with the document's own heading for it.

    A section label is half of a citation: the page says where, the
    section says what.  A label is corroborated when the words of the
    document's heading for that section number all appear in the label,
    which tolerates an additive paraphrase ("7 Punctuation index" over a
    heading of "Punctuation") while rejecting a label that names a
    different section outright ("4.2 English Braille numerals" over a
    heading of "Modifiers").  No heading at all is not corroboration.
    """
    if not heading:
        return False
    label_words = set(re.findall(r"[a-z]+", label.lower()))
    heading_words = set(re.findall(r"[a-z]+", heading.lower()))
    return bool(heading_words) and heading_words <= label_words


def build_extraction_qa(extraction: Mapping[str, Any],
                        reextraction_check: str = "not_run",
                        section_headings: SectionHeadings | None = None) -> dict:
    """Audit one extraction payload for verification-quality defects.

    The extractor was written to be strict, but "the parser looked
    right" is not evidence: this walks every record and classifies what
    it finds without repairing anything.  A record's classification is
    its worst issue; a record with no issues is ``MATCH``, which in the
    report means "source match — ready for review", never "verified".

    ``section_headings`` is the document's own heading for each section
    label, read out of the source by the caller.  When it is supplied,
    a record whose label the document does not corroborate is flagged:
    an unciteable section number is an extraction defect even when every
    cell on the row is right.
    """
    records: list[dict] = []
    counts = {name: 0 for name in QA_CLASSES}

    mappings: Sequence[Mapping[str, Any]] = list(extraction.get("mappings") or ())
    unparsed: Sequence[Mapping[str, Any]] = list(extraction.get("unparsed") or ())

    labels = sorted({str(m.get("section") or "") for m in mappings} - {""})
    label_blocks: dict[str, dict] = {}
    for label in labels:
        if section_headings is None:
            label_blocks[label] = {
                "label": label,
                "checked": False,
                "document_heading": None,
                "corroborated": None,
            }
        else:
            heading = section_headings.get(label)
            label_blocks[label] = {
                "label": label,
                "checked": True,
                "document_heading": heading,
                "corroborated": section_label_corroborated(label, heading),
            }

    symbol_sections: dict[str, set[str]] = {}
    symbol_pairs: dict[tuple[str, str], int] = {}
    for mapping in mappings:
        symbol = str(mapping.get("print_symbol"))
        symbol_sections.setdefault(symbol, set()).add(str(mapping.get("section")))
        pair = (str(mapping.get("section")), symbol)
        symbol_pairs[pair] = symbol_pairs.get(pair, 0) + 1

    for index, mapping in enumerate(mappings):
        issues: list[dict] = []
        cells = mapping.get("cells") or []
        braille = str(mapping.get("braille") or "")
        section = str(mapping.get("section") or "")
        symbol = str(mapping.get("print_symbol") or "")
        cell_count = mapping.get("cell_count")

        # --- citations: a record without a location cannot be reviewed.
        if mapping.get("printed_page") in (None, ""):
            _qa_add(issues, QA_CRITICAL, "missing_printed_page",
                    "no printed page, so a reviewer cannot turn to the rulebook")
        if mapping.get("pdf_page") in (None, ""):
            _qa_add(issues, QA_CRITICAL, "missing_pdf_page",
                    "no PDF page, so the locator cannot be reproduced")
        if not section:
            _qa_add(issues, QA_CRITICAL, "missing_section",
                    "no section, so the record cannot be placed in the rulebook")
        elif section in label_blocks and label_blocks[section]["checked"]:
            block = label_blocks[section]
            if not block["corroborated"]:
                heading = block["document_heading"]
                if heading is None:
                    detail = (
                        f"the source document has no heading for the section "
                        f"number in {section!r}, so the label cannot be confirmed"
                    )
                else:
                    detail = (
                        f"the source document heads this section as "
                        f"{heading!r}, not {section!r}; the label is not a "
                        f"citation a reviewer can follow"
                    )
                _qa_add(issues, QA_REVIEW_REQUIRED, "section_label_not_in_source", detail)


        # --- values: the cell itself.
        if not cells or not braille:
            _qa_add(issues, QA_CRITICAL, "missing_braille_cell",
                    "no cell or no braille character: there is nothing to check")
        else:
            dots = _flat_dots(cells)
            if any(not isinstance(dot, int) or dot < 1 or dot > 6 for dot in dots):
                _qa_add(issues, QA_CRITICAL, "invalid_dot_pattern",
                        f"dots outside 1-6 in cells {cells!r}")
            derived = "".join(_cell_char(cell) for cell in cells)
            if derived != braille:
                _qa_add(issues, QA_CRITICAL, "braille_cell_disagrees",
                        f"cells {cells!r} spell {derived!r} but the record says {braille!r}")

        # --- internal consistency.
        if cell_count is not None and cells and int(cell_count) != len(cells):
            _qa_add(issues, QA_WARNING, "cell_count_mismatch",
                    f"cell_count={cell_count} but {len(cells)} cell(s) present")
        if braille and cells and len(braille) != len(cells):
            _qa_add(issues, QA_WARNING, "braille_length_mismatch",
                    f"{len(braille)} braille character(s) for {len(cells)} cell(s)")
        if not str(mapping.get("meaning") or "").strip():
            _qa_add(issues, QA_WARNING, "missing_meaning",
                    "the row has no meaning text to disambiguate it")
        if len(cells) == 1 and not mapping.get("dots"):
            _qa_add(issues, QA_WARNING, "empty_dots_field",
                    "single-cell record with an empty top-level dots list")

        # --- context: the places a simple mapping stops being simple.
        if symbol_pairs.get((section, symbol), 0) > 1:
            _qa_add(issues, QA_REVIEW_REQUIRED, "duplicate_symbol_in_section",
                    f"{symbol!r} appears {symbol_pairs[(section, symbol)]} times in "
                    f"{section!r}; several readings are possible, meaning decides")
        if len(symbol_sections.get(symbol, ())) > 1:
            _qa_add(issues, QA_REVIEW_REQUIRED, "symbol_in_multiple_contexts",
                    f"{symbol!r} occurs in sections {sorted(symbol_sections[symbol])!r}")
        if len(cells) > 1:
            _qa_add(issues, QA_REVIEW_REQUIRED, "contextual_composition",
                    "multi-cell record: an indicator composition (capital sign, "
                    "number sign, quotation indicator) rather than an atomic symbol "
                    "mapping, so Grade 1, Grade 2 and position rules apply")

        classification = QA_MATCH
        for issue in issues:
            if _QA_RANK[issue["class"]] < _QA_RANK[classification]:
                classification = issue["class"]
        counts[classification] += 1
        records.append({
            "index": index,
            "print_symbol": symbol,
            "print_name": mapping.get("print_name"),
            "meaning": mapping.get("meaning"),
            "section": section,
            "printed_page": mapping.get("printed_page"),
            "pdf_page": mapping.get("pdf_page"),
            "cells": cells,
            "cell_count": cell_count,
            "braille": braille,
            "classification": classification,
            "issues": issues,
        })

    # Rows the extractor saw but could not confidently pair.  They are
    # part of the audit: a source claim that silently never became a
    # record is exactly what a verification-quality audit must surface.
    unparsed_records: list[dict] = []
    for entry in unparsed:
        unparsed_records.append({
            "pdf_page": entry.get("pdf_page"),
            "braille": entry.get("braille"),
            "reason": entry.get("reason"),
            "classification": QA_REVIEW_REQUIRED,
            "issues": [{
                "class": QA_REVIEW_REQUIRED,
                "code": "source_row_not_extracted",
                "detail": str(entry.get("reason") or "could not be parsed"),
            }],
        })
        counts[QA_REVIEW_REQUIRED] += 1

    return {
        "generated_by": "app.standards.review.build_extraction_qa",
        "source_id": extraction.get("source_id"),
        "source_file": extraction.get("source_file"),
        "source_sha256": extraction.get("source_sha256"),
        "reextraction_check": reextraction_check,
        "note": (
            "Audit only. Nothing is repaired here and nothing is verified: "
            "MATCH means the record survived every structural check and is "
            "ready for a human to compare against the cited page, not that "
            "anyone has compared it yet. Multi-cell records carry an empty "
            "top-level dots list by design (dots describes one cell); they "
            "are flagged REVIEW_REQUIRED for their indicator composition, "
            "not for the empty field."
        ),
        "counts": counts,
        "record_count": len(records),
        "unparsed_count": len(unparsed_records),
        "section_labels": label_blocks,
        "records": records,
        "unparsed": unparsed_records,
    }


# ------------------------------------------------- UEB project vs source


def _project_cells(entry: Mapping[str, Any]) -> list[list[int]] | None:
    """The project row's cells, or ``None`` when the row has no value.

    A row with an explicit multi-cell ``cells`` field is used as-is.
    Otherwise ``dot_numbers`` is consulted, and because it holds a single
    cell only, a row without dots is reported as having no value rather
    than as an empty one — an unpriced price tag is not zero.
    """
    cells = entry.get("cells")
    if cells:
        return [[int(d) for d in cell] for cell in cells]
    dots = entry.get("dot_numbers") or []
    return [[int(d) for d in dots]] if dots else None


def _no_coverage_action(table: str) -> str:
    """What to do about a project row the extraction never spoke to.

    Three situations, three sentences, because conflating them is how a
    gap quietly becomes "agrees": a table the extraction was pointed at
    but did not cover, a table whose rulebook sections were never read,
    and a table whose only sources are unverified technical references.
    """
    if table in EXCLUDED_TABLES:
        return "NO_PRIMARY_SOURCE_COVERAGE: " + EXCLUDED_TABLES[table]
    if table in SECTION_TO_TABLE.values():
        detail = (
            "the extraction covers only sections 4.1, 4.2 and 7; read the "
            "rulebook for this row before treating the gap as agreement"
        )
        if table == "numbers":
            detail = (
                "the numerals live in Section 6 (Numeric Mode, printed 65 "
                "onward), which the extraction never read; " + detail
            )
        return "NO_PRIMARY_SOURCE_COVERAGE: " + detail
    return (
        "NO_PRIMARY_SOURCE_COVERAGE: the rulebook sections behind this table "
        "were never extracted, so the source cannot speak to it; cite the "
        "rulebook page directly or extend scripts/extract_ueb.py first"
    )


def _source_only_action(section: str, meaning: str, uncorroborated_sections: set[str]) -> str:
    """What to do about a source row no project row claimed."""
    if section in uncorroborated_sections:
        return (
            "CITATION_UNTRUSTED: the extraction labels this row "
            f"{section!r}, a heading the rulebook does not carry, so its "
            "section cannot be cited; re-locate the row in the rulebook and "
            "correct the label in scripts/extract_ueb.py before importing "
            "it anywhere"
        )
    if meaning.lower().startswith("capital letter"):
        return (
            "MODEL_DIFFERENCE_NOT_A_GAP: the project records capitalisation "
            "through the capital indicator (indicators-000-capital) rather "
            "than a row per capital letter; compare that indicator's cell "
            "with the composition on the cited page instead of adding a row"
        )
    return (
        "CONSIDER_ADDING_PROVISIONAL_ROW: the rulebook states this mapping "
        "and the project has no row; first check the table for an existing "
        "row that already represents this mark under a different print form, "
        "then import it as provisional via scripts/import_standard_source.py "
        "and let human review do the rest"
    )


def build_project_vs_source(
    extraction: Mapping[str, Any],
    project_rows: Sequence[tuple[str, Mapping[str, Any]]],
    qa: Mapping[str, Any] | None = None,
) -> dict:
    """Compare every current UEB row against the extracted primary source.

    One classification per current row, plus the source records no row
    claimed.  Proposed actions are written down and never applied: the
    point of the comparison is to hand a human the decisions, in one
    place, with both values and the page they disagree on.
    """
    qa = qa or build_extraction_qa(extraction)
    uncertain_keys: set[tuple[str, str]] = set()
    uncorroborated_sections: set[str] = set()
    for label, block in (qa.get("section_labels") or {}).items():
        if block.get("checked") and block.get("corroborated") is False:
            uncorroborated_sections.add(str(label))
    for record in qa.get("records", ()):
        if record["classification"] in (QA_CRITICAL, QA_WARNING) or any(
            issue["code"] in (
                "duplicate_symbol_in_section",
                "symbol_in_multiple_contexts",
                "section_label_not_in_source",
            )
            for issue in record.get("issues", ())
        ):
            uncertain_keys.add((str(record.get("section")), str(record.get("print_symbol"))))

    source_by_table: dict[str, list[Mapping[str, Any]]] = {}
    for mapping in extraction.get("mappings") or ():
        table = SECTION_TO_TABLE.get(str(mapping.get("section")))
        if table:
            source_by_table.setdefault(table, []).append(mapping)

    rows_out: list[dict] = []
    claimed: dict[int, set[str]] = {}

    for table, entry in project_rows:
        entry_id = str(entry.get("id") or "")
        symbol = str(entry.get("symbol") or "")
        candidates = [
            m for m in source_by_table.get(table, ())
            if str(m.get("print_symbol")) == symbol
        ]
        for candidate in candidates:
            claimed.setdefault(id(candidate), set()).add(entry_id)

        current = {
            "dots": entry.get("dot_numbers"),
            "braille": entry.get("braille_unicode"),
            "cells": _project_cells(entry),
            "verification": entry.get("verification"),
        }
        record: dict[str, Any] = {
            "entry_id": entry_id,
            "table": table,
            "symbol": symbol,
            "name": entry.get("name"),
            "current": current,
            "current_status": entry.get("verification"),
            "source": None,
            "source_page": None,
            "source_pdf_page": None,
            "source_section": None,
            "source_id": None,
        }

        if not candidates:
            action = _no_coverage_action(table)
            record.update(classification=CMP_PROJECT_ONLY, proposed_action=action,
                          detail="the extracted source has no row for this symbol")
            rows_out.append(record)
            continue

        if len(candidates) > 1 or sum(
            1 for t, e in project_rows
            if t == table and str(e.get("symbol")) == symbol
        ) > 1:
            record.update(
                source=_source_view(candidates[0]),
                source_page=candidates[0].get("printed_page"),
                source_pdf_page=candidates[0].get("pdf_page"),
                source_section=candidates[0].get("section"),
                source_id=candidates[0].get("source_id"),
                classification=CMP_CONTEXT_DIFFERENCE,
                proposed_action="DISAMBIGUATE_BY_MEANING: the same print symbol "
                                "has more than one row or one source reading; "
                                "read the cited page and decide which row is which",
                detail=f"{len(candidates)} source reading(s) and/or more than one "
                       "project row share this symbol",
            )
            rows_out.append(record)
            continue

        candidate = candidates[0]
        key = (str(candidate.get("section")), str(candidate.get("print_symbol")))
        record.update(
            source=_source_view(candidate),
            source_page=candidate.get("printed_page"),
            source_pdf_page=candidate.get("pdf_page"),
            source_section=candidate.get("section"),
            source_id=candidate.get("source_id"),
        )

        if key in uncertain_keys:
            record.update(
                classification=CMP_EXTRACTION_UNCERTAIN,
                proposed_action="RECHECK_EXTRACTION_AGAINST_PAGE: the extracted "
                                "record itself is flagged by the QA audit; do not "
                                "use it as evidence until the page is re-read",
                detail="the matching extraction record carries a QA issue",
            )
            rows_out.append(record)
            continue

        source_cells = [[int(d) for d in cell] for cell in (candidate.get("cells") or [])]
        project = current["cells"]
        if project == source_cells:
            record.update(
                classification=CMP_EXACT_MATCH,
                proposed_action="SOURCE MATCH — READY FOR REVIEW: the values agree; "
                                "a human still reads the cited page and promotes "
                                "through scripts/promote_verified.py",
                detail="project cells and source cells are identical",
            )
        elif project is None:
            record.update(
                classification=CMP_SOURCE_DIFFERS,
                proposed_action="READ_SOURCE_PAGE_AND_DECIDE: the project row holds "
                                "no value while the source states one",
                detail="the project row has no cell at all",
            )
        elif len(project) == 1 and len(source_cells) > 1:
            record.update(
                classification=CMP_RULE_DIFFERENCE,
                proposed_action="REVIEW_REPRESENTATION: the source states an "
                                "indicator composition while dot_numbers stores a "
                                "single cell; decide how the row should record it",
                detail="project stores one cell, source states "
                       f"{len(source_cells)} cells",
            )
        elif project != source_cells:
            record.update(
                classification=CMP_SOURCE_DIFFERS,
                proposed_action="READ_SOURCE_PAGE_AND_DECIDE: the values disagree; "
                                "the page in source_page decides, not this script",
                detail=f"project {project!r} vs source {source_cells!r}",
            )
        rows_out.append(record)

    source_only: list[dict] = []
    for table, mappings in source_by_table.items():
        project_symbols = {str(e.get("symbol")) for t, e in project_rows if t == table}
        for mapping in mappings:
            if str(mapping.get("print_symbol")) in project_symbols:
                continue
            source_only.append({
                "entry_id": None,
                "table": table,
                "symbol": mapping.get("print_symbol"),
                "current": None,
                "current_status": None,
                "source": _source_view(mapping),
                "source_page": mapping.get("printed_page"),
                "source_pdf_page": mapping.get("pdf_page"),
                "source_section": mapping.get("section"),
                "source_id": mapping.get("source_id"),
                "classification": CMP_SOURCE_ONLY,
                "proposed_action": _source_only_action(
                    str(mapping.get("section") or ""),
                    str(mapping.get("meaning") or ""),
                    uncorroborated_sections,
                ),
                "detail": "the extracted source states a mapping with no project row",
            })

    counts = {name: 0 for name in COMPARISON_CLASSES}
    for record in rows_out + source_only:
        counts[record["classification"]] += 1
    return {
        "generated_by": "app.standards.review.build_project_vs_source",
        "source_id": extraction.get("source_id"),
        "note": (
            "Report only. Proposed actions are never applied; nothing in "
            "standards/ changes because of this file. Every classification "
            "carries both values and the source location a human must read."
        ),
        "counts": counts,
        "rows": rows_out,
        "source_only": source_only,
    }


def _source_view(mapping: Mapping[str, Any]) -> dict:
    return {
        "cells": mapping.get("cells"),
        "braille": mapping.get("braille"),
        "meaning": mapping.get("meaning"),
        "printed_page": mapping.get("printed_page"),
        "pdf_page": mapping.get("pdf_page"),
        "section": mapping.get("section"),
    }


# ------------------------------------------------------- UEB verification queue

_CMP_TO_REVIEW_STATUS = {
    CMP_EXACT_MATCH: UEB_SOURCE_MATCH_READY,
    CMP_SOURCE_DIFFERS: UEB_DISAGREEMENT_REVIEW,
    CMP_RULE_DIFFERENCE: UEB_DISAGREEMENT_REVIEW,
    CMP_CONTEXT_DIFFERENCE: UEB_DISAGREEMENT_REVIEW,
    CMP_PROJECT_ONLY: UEB_SOURCE_LOCATION_MISSING,
    CMP_SOURCE_ONLY: UEB_SOURCE_LOCATION_MISSING,
    CMP_EXTRACTION_UNCERTAIN: UEB_EXTRACTION_UNCERTAIN,
}


def build_verification_queue(
    project_rows: Sequence[tuple[str, Mapping[str, Any]]],
    comparison: Mapping[str, Any],
    qa: Mapping[str, Any],
    extraction: Mapping[str, Any] | None = None,
) -> dict:
    """Build the grouped UEB verification queue.

    The queue is a worklist, not a verdict: every record keeps its
    current status, carries the comparison outcome as its
    ``review_status``, and records null reviewer and date until a person
    fills them in through the promotion workflow.  Entries the primary
    source cannot speak to (the technical tables) are excluded and
    counted, never queued against a source that cannot verify them.
    """
    by_entry: dict[str, Mapping[str, Any]] = {}
    for record in comparison.get("rows", ()):
        if record.get("entry_id"):
            by_entry[str(record["entry_id"])] = record

    records: list[dict] = []
    excluded: dict[str, int] = {}
    for table, entry in project_rows:
        group = ueb_group_for(entry)
        if group is None:
            excluded[table] = excluded.get(table, 0) + 1
            continue
        entry_id = str(entry.get("id") or "")
        cmp_record = by_entry.get(entry_id)
        classification = cmp_record["classification"] if cmp_record else CMP_PROJECT_ONLY
        review_status = _CMP_TO_REVIEW_STATUS.get(classification, UEB_PENDING_REVIEW)
        source_page = cmp_record.get("source_page") if cmp_record else None
        notes: list[str] = []
        if cmp_record and cmp_record.get("source_section"):
            notes.append(
                f"source: {cmp_record['source_section']} "
                f"(printed p.{cmp_record['source_page']}, pdf p.{cmp_record['source_pdf_page']})"
            )
        if cmp_record:
            notes.append(cmp_record["detail"])
            notes.append(cmp_record["proposed_action"])
        else:
            notes.append("no comparison record; treated as having no source location")
        records.append({
            "entry_id": entry_id,
            "symbol": entry.get("symbol"),
            "category": entry.get("category") or _TABLE_CATEGORY.get(table),
            "level": entry.get("level") or _TABLE_LEVEL.get(table),
            "dots": entry.get("dot_numbers"),
            "braille": entry.get("braille_unicode"),
            # Named field for the Braille Unicode.  Kept alongside ``braille``
            # because a reviewer scanning a queue column should not have to
            # guess which of two spellings holds the character they are about
            # to read off a refreshable display.
            "braille_unicode": entry.get("braille_unicode"),
            "source_id": (cmp_record or {}).get("source_id"),
            "source_page": source_page,
            "source_section": (cmp_record or {}).get("source_section"),
            "current_status": entry.get("verification"),
            "review_status": review_status,
            "reviewer": None,
            "review_date": None,
            "notes": " | ".join(notes),
            "group_id": group,
            "batch_id": UEB_GROUP_BATCH[group],
            "table": table,
            "comparison": classification,
        })

    groups_out: list[dict] = []
    for index, group_id, title in UEB_GROUPS:
        members = [r for r in records if r["group_id"] == group_id]
        members.sort(key=lambda r: (
            r["source_page"] is None,
            r["source_page"] if r["source_page"] is not None else 0,
            str(r["entry_id"]),
        ))
        groups_out.append({
            "index": index,
            "group_id": group_id,
            "title": title,
            "batch_id": UEB_GROUP_BATCH[group_id],
            "count": len(members),
            "records": members,
        })

    batches_out: list[dict] = []
    for batch_id, title in UEB_BATCHES:
        member_records = [r for r in records if r["batch_id"] == batch_id]
        member_records.sort(key=lambda r: (
            r["group_id"], r["source_page"] is None,
            r["source_page"] if r["source_page"] is not None else 0,
            str(r["entry_id"]),
        ))
        batches_out.append({
            "batch_id": batch_id,
            "title": title,
            "group_ids": [g for _, g, _ in UEB_GROUPS if UEB_GROUP_BATCH[g] == batch_id],
            "count": len(member_records),
            "review_status": "PENDING",
            "reviewer": None,
            "review_date": None,
            "entry_ids": [r["entry_id"] for r in member_records],
        })

    review_counts: dict[str, int] = {name: 0 for name in UEB_REVIEW_STATUSES}
    status_counts: dict[str, int] = {}
    source_backed = 0
    for record in records:
        review_counts[record["review_status"]] += 1
        status_counts[record["current_status"]] = (
            status_counts.get(record["current_status"], 0) + 1
        )
        if record["source_id"]:
            source_backed += 1

    return {
        "generated_by": "app.standards.review.build_verification_queue",
        "standard": "ueb",
        "source_id": (extraction or {}).get("source_id", "ueb_rules_2024"),
        "note": (
            "Human review worklist. reviewer and review_date are null by "
            "design until a real review happens; promotion happens only "
            "through scripts/promote_verified.py, one entry at a time. A "
            "review_status of SOURCE_MATCH_READY_FOR_REVIEW means the "
            "extracted source agrees with the project row — the stored "
            "status stays provisional until a named human says otherwise."
        ),
        "counts": {
            "queued": len(records),
            "excluded_no_verifiable_source": sum(excluded.values()),
            "excluded_by_table": excluded,
            "source_backed": source_backed,
            "by_review_status": review_counts,
            "by_current_status": status_counts,
        },
        "batches": batches_out,
        "groups": groups_out,
        "records": records,
    }


#: Table-level fallbacks for category and level, read from the shipped
#: tables themselves (the entries do not repeat them).
_TABLE_CATEGORY = {
    "letters": "letters",
    "numbers": "numbers",
    "punctuation": "punctuation",
    "indicators": "indicators",
    "grade1": "grade1",
    "grade2": "contractions",
}
_TABLE_LEVEL = {
    "letters": "grade1",
    "numbers": "grade1",
    "punctuation": "grade1",
    "indicators": "grade1",
    "grade1": "grade1",
    "grade2": "grade2",
}


# ------------------------------------------------------- Arabic 2002 review


def build_arabic_page_index(
    source: Mapping[str, Any],
    page_facts: Sequence[Mapping[str, Any]],
    triage: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict:
    """Assemble the Arabic 2002 page index from render facts and triage.

    The source is an image-only scan, so every content claim in this
    index names how it was decided: ``render_triage`` for a page a
    human-facing visual pass classified, ``automated`` for computed
    facts only.  No OCR engine is available here, so nothing on this
    index may claim OCR text, and ``ocr_used`` stays false throughout.
    """
    triage = triage or {}
    pages_out: list[dict] = []
    totals = {
        "pages": len(page_facts),
        "braille_tables": 0,
        "arabic_text_explanation": 0,
        "arabic_letters": 0,
        "punctuation": 0,
        "numbers": 0,
        "indicators": 0,
        "grade2_abbreviations": 0,
        "mathematics": 0,
        "science": 0,
        "other_notation": 0,
        "visual_review_required": 0,
        "ocr_used": 0,
    }
    for fact in page_facts:
        number = int(fact["page"])
        overrides = dict(triage.get(str(number), {}))
        content_type = str(overrides.pop("content_type", "unclassified"))
        if content_type not in ARABIC_CONTENT_TYPES:
            content_type = "unclassified"
        flags = dict(overrides.pop("content_flags", {}) or {})
        title = overrides.pop("title", None)
        visual_required = overrides.pop("visual_review_required", None)
        if visual_required is None:
            visual_required = content_type in ("unclassified", "braille_table",
                                               "mixed_text_and_table", "other_notation")
        page = {
            "page": number,
            "title": title,
            "content_type": content_type,
            "content_flags": {
                "arabic_letters": bool(flags.get("arabic_letters")),
                "punctuation": bool(flags.get("punctuation")),
                "numbers": bool(flags.get("numbers")),
                "indicators": bool(flags.get("indicators")),
                "grade2_abbreviations": bool(flags.get("grade2_abbreviations")),
                "mathematics": bool(flags.get("mathematics")),
                "science": bool(flags.get("science")),
                "other_notation": bool(flags.get("other_notation")),
                "braille_table": content_type in ("braille_table", "mixed_text_and_table"),
            },
            "extraction_quality": str(
                overrides.pop(
                    "extraction_quality",
                    "needs_visual_check" if visual_required else "visually_triaged",
                )
            ),
            "visual_review_required": bool(visual_required),
            "triage_method": str(overrides.pop("triage_method", "automated")),
            "ocr_used": False,
            "render": fact.get("render"),
            "text_layer_chars": fact.get("text_layer_chars", 0),
            "image_count": fact.get("image_count", 0),
        }
        pages_out.append(page)
        totals["braille_tables"] += 1 if page["content_flags"]["braille_table"] else 0
        totals["arabic_text_explanation"] += 1 if content_type in (
            "arabic_text_explanation", "mixed_text_and_table") else 0
        for flag_name in ARABIC_PAGE_FLAGS:
            totals[flag_name] += 1 if page["content_flags"][flag_name] else 0
        totals["visual_review_required"] += 1 if page["visual_review_required"] else 0

    return {
        "generated_by": "app.standards.review.build_arabic_page_index",
        "source_id": source.get("source_id"),
        "source_file": source.get("local_path"),
        "source_authority": source.get("authority_level"),
        "page_count": len(pages_out),
        "note": (
            "Index of an image-only scan. The original document is never "
            "modified; renders under source_material/review/images/ are "
            "derived copies for visual inspection. No OCR engine was "
            "used, so no page claims OCR text: content types come from "
            "automated render facts and an explicit visual triage pass, "
            "and extraction_quality says which. The source is an "
            "unverified reference — nothing here can verify a mapping."
        ),
        "totals": totals,
        "pages": pages_out,
    }


def section_titles(page_index: Mapping[str, Any]) -> dict[int, str | None]:
    """Map every page to the section heading it sits under.

    A page that carries a heading reports its own; the pages after it
    inherit the last heading seen.  Chapter-opening pages are often
    plain text, so without the carry-forward the table pages that do
    the work would all report no section at all.
    """
    titles: dict[int, str | None] = {}
    carry: str | None = None
    pages = sorted(page_index.get("pages", ()), key=lambda p: int(p["page"]))
    for page in pages:
        if page.get("title"):
            carry = str(page["title"])
        titles[int(page["page"])] = carry
    return titles


def build_arabic_queue(
    arabic_rows: Sequence[tuple[str, Mapping[str, Any]]],
    page_index: Mapping[str, Any],
    triage_categories: Mapping[str, Sequence[int]] | None = None,
) -> dict:
    """Build the Arabic 2002 verification queue from the page index.

    Every record starts as what it honestly is: a *candidate worklist*
    entry pointing a human at the page that appears to contain its
    table.  Candidate dots stay null because no transcription has
    happened — an untranscribed page supports "look here", never
    "the dots are 1-4".  The shipped placeholder rows keep their
    ``CURRENT_PLACEHOLDER`` state and stay blocked from teaching.
    """
    triage_categories = triage_categories or {}
    category_pages: dict[str, list[int]] = {}
    for flag, categories in ARABIC_FLAG_TO_CATEGORIES.items():
        pages = [
            int(page["page"])
            for page in page_index.get("pages", ())
            if page.get("content_flags", {}).get(flag)
        ]
        for category in categories:
            bucket = category_pages.setdefault(category, [])
            for page in pages:
                if page not in bucket:
                    bucket.append(page)
    for category, pages in (triage_categories or {}).items():
        bucket = category_pages.setdefault(category, [])
        for page in pages:
            if page not in bucket:
                bucket.append(int(page))

    section_by_page = section_titles(page_index)

    records: list[dict] = []
    for table, entry in arabic_rows:
        pages = sorted(category_pages.get(table, []))
        source_page = pages[0] if pages else None
        flags = next(
            (p.get("content_flags", {}) for p in page_index.get("pages", ())
             if int(p["page"]) == source_page),
            {},
        )
        current_value = {
            "dots": entry.get("dot_numbers"),
            "braille": entry.get("braille_unicode"),
            "verification": entry.get("verification"),
        }
        if source_page is None:
            notes = ("no page in the index carries this table yet; find or "
                     "transcribe it before any comparison is possible")
            review_status = ARABIC_NEEDS_VISUAL_CHECK
        else:
            pages_text = ", ".join(str(p) for p in pages[:8])
            if len(pages) > 8:
                pages_text += ", …"
            notes = (
                f"table appears on page(s) {pages_text}; candidate dots are "
                "null because no transcription of the braille cells has been "
                "done — the placeholder below is not evidence of the source"
            )
            review_status = ARABIC_NEEDS_VISUAL_CHECK
        records.append({
            "entry_id": entry.get("id"),
            "arabic_symbol": entry.get("symbol"),
            "candidate_dots": None,
            "candidate_braille_unicode": None,
            "category": table,
            "source_page": source_page,
            "source_section": section_by_page.get(source_page) if source_page else None,
            "extraction_method": "page_triage",
            "confidence": "none",
            "current_project_value": current_value,
            "discrepancy": "unknown — the source cells have not been transcribed, "
                           "so no comparison exists yet",
            "review_status": review_status,
            "dataset_state": (
                ARABIC_REVIEWED if entry.get("verification") == "provisional"
                and any(isinstance(s, dict) and s.get("verified_by") for s in entry.get("sources", []))
                else ARABIC_CURRENT_PLACEHOLDER
            ),
            "batch_id": None,
            "notes": notes,
        })

        if records[-1]["dataset_state"] == ARABIC_REVIEWED:
            citation = next(s for s in entry["sources"] if isinstance(s, dict) and s.get("verified_by"))
            records[-1]["review_status"] = "REVIEWED"
            records[-1]["reviewer"] = citation["verified_by"]
            records[-1]["review_date"] = citation.get("verification_date")
            locator = str(citation.get("page_or_section", ""))
            records[-1]['source_id'] = citation.get('source_id')
            records[-1]['source_location'] = citation.get('source_location')
            if citation.get('source_id') in ('arabic_approved_word_reference', 'arabic_approved_word_math_reference', 'mada_arabic_braille_mathematics'):
                # Word blocks and web sections are not pages in the 2002 PDF.
                records[-1]['source_page'] = None
                records[-1]['source_section'] = locator
            if locator.startswith("PDF p."):
                records[-1]["source_page"] = int(locator.split(";", 1)[0].removeprefix("PDF p."))
            elif locator.startswith("PDF صفحة "):
                records[-1]["source_page"] = int(locator.split("؛", 1)[0].removeprefix("PDF صفحة "))
            records[-1]["notes"] = (
                "Current project value is a human-reviewed transcription approved by iman. "
                "This page-triage worklist extracts no new candidate cells. "
                "Formal verification awaits complete source publication metadata."
            )
            records[-1]["discrepancy"] = "Human-reviewed current value; no new automated comparison."

    batches = build_arabic_batches(page_index, records)
    # First batch wins: a record is sent where a reviewer meets its table
    # first, not to the last page that also carries one.
    batch_by_category: dict[str, str] = {}
    for batch in batches:
        for category in batch.get("categories", ()):
            batch_by_category.setdefault(str(category), batch["batch_id"])
    for record in records:
        record["batch_id"] = batch_by_category.get(str(record["category"]))

    review_counts: dict[str, int] = {name: 0 for name in ARABIC_REVIEW_STATUSES}
    for record in records:
        review_counts[record["review_status"]] += 1

    return {
        "generated_by": "app.standards.review.build_arabic_queue",
        "standard": "arabic_2002",
        "source_id": (page_index.get("source_id") or "arabic_braille_2002_reference"),
        "note": (
            "Candidate worklist for the image-based 2002 source. Every "
            "row carries its current dataset state plus a page pointer. The "
            "human-reviewed alphabet rows carry reviewer and date; this "
            "page-triage builder extracts no new candidate cells. No row "
            "may be VERIFIED without the explicit promotion workflow, "
            "and the shipped placeholders remain blocked from learner "
            "instruction exactly as before."
        ),
        "counts": {
            "queued": len(records),
            "by_review_status": review_counts,
            "ocr_candidates": review_counts[ARABIC_OCR_CANDIDATE],
            "pending_source_match": review_counts[ARABIC_SOURCE_MATCH_PENDING],
            "verified": review_counts[ARABIC_VERIFIED],
            "pages_indexed": int(page_index.get("page_count") or 0),
            "braille_table_pages": int(page_index.get("totals", {}).get("braille_tables") or 0),
        },
        "batches": batches,
        "records": records,
    }


def build_arabic_batches(
    page_index: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict]:
    """Batch the Arabic queue along the source's own organisation.

    Batches follow the sections the page index actually found (titles
    read off the pages, in reading order), not an invented scheme: a
    review batch has to map to a place in the document a reviewer can
    open.
    """
    pages = sorted(
        (p for p in page_index.get("pages", ()) if p.get("content_flags", {}).get("braille_table")),
        key=lambda p: int(p["page"]),
    )
    titles = section_titles(page_index)
    batches: list[dict] = []
    categories = []
    for page in pages:
        flags = page.get("content_flags", {})
        page_categories: list[str] = []
        for flag, tables in ARABIC_FLAG_TO_CATEGORIES.items():
            if flags.get(flag):
                for table in tables:
                    if table not in page_categories:
                        page_categories.append(table)
        categories.append({
            "page": int(page["page"]),
            "title": titles.get(int(page["page"])) or page.get("title"),
            "categories": page_categories,
        })

    # Group contiguous pages that carry the same category set into one batch.
    run: list[dict] = []
    counter = 0

    def flush() -> None:
        nonlocal counter, run
        if not run:
            return
        counter += 1
        merged: list[str] = []
        for item in run:
            for category in item["categories"]:
                if category not in merged:
                    merged.append(category)
        first, last = run[0], run[-1]
        title = first.get("title") or "untitled section"
        batches.append({
            "batch_id": "AR-BATCH-%03d" % counter,
            "title": title,
            "categories": merged,
            "pages": [item["page"] for item in run],
            "page_range": (
                f"{first['page']}-{last['page']}"
                if first["page"] != last["page"] else str(first["page"])
            ),
            "review_status": "PENDING",
            "reviewer": None,
            "review_date": None,
            # A plain integer, including ``0``.  Folding an empty batch to
            # ``None`` would make "no rows on these pages" indistinguishable
            # from "nobody counted", and a batch nobody can account for is a
            # batch a reviewer cannot tell they have finished.
            "count": sum(
                1 for r in (records or ())
                if r.get("source_page") in [item["page"] for item in run]
            ),
        })
        run = []

    for item in categories:
        if run and item["categories"] == run[-1]["categories"] and (
            item["page"] == run[-1]["page"] + 1
        ):
            run.append(item)
        else:
            flush()
            run = [item]
    flush()
    return batches
