"""Validation and conflict detection for standards datasets.

The rule this module exists to enforce is simple: *the application must be
able to say, for every row it will show, where that row came from and who
checked it.*  Everything here is therefore either a structural check (is the
record well formed at all?) or an evidence check (can this claim be
reproduced?).

Findings carry a :class:`~app.standards.models.Severity`:

``invalid``
    The record is malformed or self-contradictory.  ``standards_report.py``
    exits non-zero when any of these exist.
``incomplete``
    The record is usable but still owes a human some evidence - typically a
    citation.  These are counted and listed, but do not fail the dataset,
    because a dataset that is honestly marked provisional is *valid*, just
    unfinished.
``notice``
    Coverage gaps, deprecated rows, placeholder rows.  Informational.

A ``VERIFIED`` row with no complete source is deliberately ``invalid`` rather
than ``incomplete``: it asserts a check that did not happen, which is the one
thing this project refuses to ship.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final, Iterable, Sequence

from app.standards.models import (
    CATEGORIES,
    LEVELS,
    SOURCE_FIELDS,
    ContractionType,
    Severity,
    SourceRecord,
    Standard,
    StandardTable,
    SymbolEntry,
    Verification,
)

__all__ = [
    "ValidationIssue",
    "ConflictRecord",
    "ValidationReport",
    "StandardValidator",
    "validate_standard",
    "TABLE_NAMES_ORDER",
]

#: Order used when reporting which tables a dataset is missing.
TABLE_NAMES_ORDER: Final[tuple[str, ...]] = (
    "letters",
    "numbers",
    "punctuation",
    "indicators",
    "grade1",
    "grade2",
    "math",
    "science",
)

#: A Braille cell uses dots 1-6.  Dots 7-8 and 9-10 are computer-Braille
#: territory and are not part of UEB or Arabic Braille 2002, so an entry using
#: them here is a data error rather than a valid alternative.
VALID_DOTS: Final[frozenset[int]] = frozenset({1, 2, 3, 4, 5, 6})

#: Computer Braille extends the cell with dots 7 and 8.  Allowing them only for
#: the computer notation keeps the check extensible without making every
#: standard accept them: a dot 7 in a letters table stays an error, because UEB
#: and Arabic Braille 2002 have no such cell.
#:
#: The 8-plus-dot-10 forms (dots 9-10) are deliberately *not* listed.  The
#: Braille Patterns block this project renders does not represent them, so a
#: row using one would pass validation and then fail to display.  They stay
#: invalid until the cell layer can carry them, which keeps the rule honest in
#: the direction that matters.
COMPUTER_DOTS: Final[frozenset[int]] = frozenset({7, 8})

#: The notation kinds permitted to use dots outside 1-6, and the dot set each
#: one allows.  Anything not listed is six-dot, so a new notation is refused
#: rather than silently inheriting permissive rules.
NOTATION_DOTS: Final[dict[str, frozenset[int]]] = {
    "six_dot": VALID_DOTS,
    "computer": VALID_DOTS | COMPUTER_DOTS,
}

#: Categories where several different print symbols legitimately share one
#: cell, so a repeated pattern is a fact about the standard and not a bug.
#: Outside these, two rows claiming the same cell is reported.
DENSELY_PACKED_CATEGORIES: Final[frozenset[str]] = frozenset(
    {
        "letters",
        "numbers",
        "indicators",
        "contractions",
        "abbreviations",
        "computer",
        "grade1",
    }
)


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One finding about one row (or one whole dataset)."""

    code: str
    severity: str
    message: str
    standard: str = ""
    table: str = ""
    entry_id: str = ""
    symbol: str = ""
    #: Citation fields that are missing, for ``missing_source_field`` findings.
    missing: tuple[str, ...] = ()

    def location(self) -> str:
        """Human-readable ``standard/table/symbol`` path."""
        parts = [part for part in (self.standard, self.table, self.symbol or self.entry_id) if part]
        return "/".join(parts) or "-"

    def describe(self) -> dict[str, Any]:
        """Machine-readable form for the JSON report."""
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "standard": self.standard,
            "table": self.table,
            "entry_id": self.entry_id,
            "symbol": self.symbol,
            "location": self.location(),
            "missing": list(self.missing),
        }

    def __str__(self) -> str:
        return f"[{self.severity}] {self.code}: {self.message} ({self.location()})"


@dataclass(frozen=True, slots=True)
class ConflictRecord:
    """Two or more sources that disagree about one mapping.

    A conflict is never resolved automatically.  Both candidates are kept so a
    reviewer with the publications in hand can adjudicate, and the row stays
    ``CONFLICTING`` - and therefore unusable - until they do.
    """

    symbol: str
    standard: str
    table: str
    candidates: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()
    entry_ids: tuple[str, ...] = ()
    note: str = ""

    @property
    def candidate_count(self) -> int:
        """How many distinct mappings are in dispute."""
        return len(self.candidates)

    def describe(self) -> dict[str, Any]:
        """Machine-readable form for the JSON report."""
        return {
            "symbol": self.symbol,
            "standard": self.standard,
            "table": self.table,
            "candidates": list(self.candidates),
            "source_ids": list(self.source_ids),
            "entry_ids": list(self.entry_ids),
            "candidate_count": self.candidate_count,
            "note": self.note,
        }


@dataclass(slots=True)
class ValidationReport:
    """Everything :class:`StandardValidator` found for one dataset."""

    standard: str
    total_entries: int = 0
    by_status: dict[str, int] = field(default_factory=dict)
    by_category: dict[str, int] = field(default_factory=dict)
    by_level: dict[str, int] = field(default_factory=dict)
    tables: tuple[str, ...] = ()
    issues: list[ValidationIssue] = field(default_factory=list)
    conflicts: list[ConflictRecord] = field(default_factory=list)
    #: Per-table entry counts, for the coverage section of the report.
    table_counts: dict[str, int] = field(default_factory=dict)

    # ------------------------------------------------------------- selectors
    def by_severity(self, severity: str) -> tuple[ValidationIssue, ...]:
        """Findings of one severity."""
        return tuple(issue for issue in self.issues if issue.severity == severity)

    @property
    def invalid(self) -> tuple[ValidationIssue, ...]:
        """Findings that make the dataset invalid."""
        return self.by_severity(Severity.INVALID)

    @property
    def incomplete(self) -> tuple[ValidationIssue, ...]:
        """Findings that make the dataset unfinished but valid."""
        return self.by_severity(Severity.INCOMPLETE)

    @property
    def notices(self) -> tuple[ValidationIssue, ...]:
        """Informational findings."""
        return self.by_severity(Severity.NOTICE)

    @property
    def is_valid(self) -> bool:
        """Whether the dataset may be shipped as-is.

        ``True`` for a fully verified dataset *and* for an honestly
        incomplete one; only structural errors and unverifiable ``VERIFIED``
        claims make a dataset invalid.
        """
        return not self.invalid

    def count(self, code: str) -> int:
        """How many findings carry *code*."""
        return sum(1 for issue in self.issues if issue.code == code)

    def missing_source_count(self) -> int:
        """Rows whose citation is incomplete or absent."""
        return self.count("missing_source_metadata") + self.count("unverified_claim")

    def describe(self) -> dict[str, Any]:
        """Machine-readable form for ``--json`` output."""
        return {
            "standard": self.standard,
            "total_entries": self.total_entries,
            "by_status": dict(self.by_status),
            "by_category": dict(self.by_category),
            "by_level": dict(self.by_level),
            "tables": list(self.tables),
            "table_counts": dict(self.table_counts),
            "valid": self.is_valid,
            "counts_by_severity": {
                severity: len(self.by_severity(severity)) for severity in Severity.ALL
            },
            "missing_source_metadata": self.missing_source_count(),
            "conflicts": [conflict.describe() for conflict in self.conflicts],
            "issues": [issue.describe() for issue in self.issues],
        }


class StandardValidator:
    """Runs every check over one :class:`~app.standards.models.Standard`."""

    def __init__(self, standard: Standard) -> None:
        self.standard = standard
        self._report = ValidationReport(
            standard=standard.id,
            by_status={status: 0 for status in Verification.ALL},
        )

    # ------------------------------------------------------------------ entry
    def validate(self) -> ValidationReport:
        """Run all checks and return the report."""
        standard = self.standard
        report = self._report
        report.tables = tuple(table.name for table in standard.iter_tables())

        for table in standard.iter_tables():
            report.table_counts[table.name] = len(table)
            self._check_table_shape(table)
            if table.notation not in NOTATION_DOTS:
                self._add(
                    "unknown_notation",
                    Severity.INVALID,
                    f"table declares notation {table.notation!r}; expected one of "
                    f"{sorted(NOTATION_DOTS)}",
                    table,
                )
            seen_ids: dict[str, SymbolEntry] = {}
            seen_symbols: dict[tuple[str, str], SymbolEntry] = {}
            for entry in table:
                report.total_entries += 1
                report.by_status[entry.verification] += 1
                category = entry.category or table.category or "uncategorised"
                level = entry.level or table.level or "unspecified"
                report.by_category[category] = report.by_category.get(category, 0) + 1
                report.by_level[level] = report.by_level.get(level, 0) + 1

                self._check_entry(table, entry)
                self._check_sources(table, entry)

                duplicate_id = seen_ids.get(entry.entry_id)
                if duplicate_id is not None and duplicate_id.symbol != entry.symbol:
                    self._add(
                        "duplicate_id",
                        Severity.INVALID,
                        f"row id {entry.entry_id!r} is already used by "
                        f"{duplicate_id.symbol!r}",
                        table,
                        entry,
                    )
                seen_ids.setdefault(entry.entry_id, entry)

                symbol_key = (entry.symbol, entry.variant)
                previous = seen_symbols.get(symbol_key)
                if previous is not None:
                    self._add(
                        "duplicate_symbol",
                        Severity.INVALID,
                        f"print symbol {entry.symbol!r} appears twice in this table",
                        table,
                        entry,
                    )
                seen_symbols.setdefault(symbol_key, entry)

        self._check_shared_patterns()
        self._check_metadata()
        self._check_coverage()
        self._check_conflicts()
        report.issues.sort(key=lambda issue: (issue.severity, issue.code, issue.location()))
        report.conflicts.sort(key=lambda conflict: conflict.symbol)
        return report

    # ----------------------------------------------------------------- checks
    def _add(
        self,
        code: str,
        severity: str,
        message: str,
        table: StandardTable | None = None,
        entry: SymbolEntry | None = None,
        *,
        missing: Sequence[str] = (),
    ) -> None:
        self._report.issues.append(
            ValidationIssue(
                code=code,
                severity=severity,
                message=message,
                standard=self.standard.id,
                table=table.name if table else "",
                entry_id=entry.entry_id if entry else "",
                symbol=entry.symbol if entry else "",
                missing=tuple(missing),
            )
        )

    def _check_table_shape(self, table: StandardTable) -> None:
        if table.category and table.category not in CATEGORIES:
            self._add(
                "unsupported_category",
                Severity.INVALID,
                f"table category {table.category!r} is not one of {list(CATEGORIES)}",
                table,
            )
        if table.level and table.level not in LEVELS:
            self._add(
                "unsupported_level",
                Severity.INVALID,
                f"table level {table.level!r} is not one of {list(LEVELS)}",
                table,
            )
        if not table.entries:
            self._add(
                "empty_table",
                Severity.NOTICE,
                "table has no rows",
                table,
            )

    def _check_entry(self, table: StandardTable, entry: SymbolEntry) -> None:
        if not entry.symbol:
            self._add("missing_symbol", Severity.INVALID, "row has no print symbol", table, entry)
        if not entry.name:
            self._add("missing_name", Severity.INCOMPLETE, "row has no name", table, entry)

        # Six-dot by default; a table that declares computer notation may use
        # dots 7-10.  An undeclared notation was already reported, and is held
        # to the strict six-dot set here so it cannot widen silently.
        allowed = NOTATION_DOTS.get(table.notation, VALID_DOTS)
        # Full approved Word examples contain meaningful word/equation blanks.
        # They are isolated reference sequences, not single-symbol mappings.
        # An all-blank row or a leading/trailing blank remains invalid.
        allow_reference_blanks = (
            entry.entry_id.startswith(('arabic-word-reference-math-', 'reviewed-context-'))
            and len(entry.cells) > 1 and bool(entry.cells[0]) and bool(entry.cells[-1])
            and any(s.source_id == 'arabic_approved_word_math_reference'
                    or (entry.entry_id.startswith('reviewed-context-') and s.verification_date == '2026-10-28'
                        and s.verified_by == 'إيمان رمال') for s in entry.source_records)
        ) or (
            # A worked example copied from the Nemeth 2022 rulebook keeps the
            # spaces printed in it (around comparison signs, after the
            # switch indicators): they are part of the cited example.
            entry.entry_id.startswith('nemeth-example-')
            and len(entry.cells) > 1 and bool(entry.cells[0]) and bool(entry.cells[-1])
            and any(s.source_id == 'nemeth_code_2022' and 'Example ' in s.page_or_section
                    for s in entry.source_records)
        )
        for cell in entry.cells:
            if not cell:
                if allow_reference_blanks:
                    continue
                self._add(
                    "empty_cell",
                    Severity.INVALID,
                    "row declares an empty cell",
                    table,
                    entry,
                )
                continue
            invalid = sorted({dot for dot in cell if dot not in allowed})
            if invalid:
                self._add(
                    "invalid_dot_number",
                    Severity.INVALID,
                    f"cell {list(cell)} uses dot(s) {invalid}; this table is "
                    f"{table.notation!r}, which allows dots "
                    f"{sorted(allowed)}",
                    table,
                    entry,
                )
            if len(set(cell)) != len(cell):
                self._add(
                    "repeated_dot",
                    Severity.INVALID,
                    f"cell {list(cell)} repeats a dot",
                    table,
                    entry,
                )
        if entry.cells and not entry.dots:
            self._add("missing_dots", Severity.INVALID, "row has cells but no dot list", table, entry)

        text = entry.braille_unicode
        if text:
            from app.braille.patterns import is_braille_char

            bad = sorted({char for char in text if not is_braille_char(char)})
            if bad:
                self._add(
                    "malformed_unicode",
                    Severity.INVALID,
                    f"Braille field contains non-Braille character(s) "
                    f"{[f'U+{ord(c):04X}' for c in bad]}",
                    table,
                    entry,
                )
        if not entry.cells and entry.verification in Verification.USABLE:
            self._add(
                "missing_cells",
                Severity.INVALID,
                f"row is marked {entry.verification!r} but carries no cell data",
                table,
                entry,
            )
        if entry.cells and entry.verification in Verification.PENDING:
            self._add(
                "blocked_row_has_cells",
                Severity.NOTICE,
                f"row is marked {entry.verification!r} yet still carries a cell; "
                "the cell is not a claim and must not be used",
                table,
                entry,
            )
        if entry.level and entry.level not in LEVELS:
            self._add(
                "unsupported_level",
                Severity.INVALID,
                f"row level {entry.level!r} is not one of {list(LEVELS)}",
                table,
                entry,
            )
        if entry.category and entry.category not in CATEGORIES:
            self._add(
                "unsupported_category",
                Severity.INVALID,
                f"row category {entry.category!r} is not one of {list(CATEGORIES)}",
                table,
                entry,
            )
        if entry.is_contraction and self._level_of(entry, table) not in ("grade2", ""):
            self._add(
                "contraction_outside_grade2",
                Severity.INVALID,
                "a contraction or abbreviation appears outside the grade2 level",
                table,
                entry,
            )
        if self._level_of(entry, table) == "grade2" and entry.contraction_type == ContractionType.NONE:
            # Grade 2 material is by definition contracted; an unlabelled row
            # there is a row a translator cannot reason about safely.
            self._add(
                "grade2_row_without_contraction_type",
                Severity.NOTICE,
                "row is in grade2 but declares no contraction_type",
                table,
                entry,
            )

    @staticmethod
    def _level_of(entry: SymbolEntry, table: StandardTable) -> str:
        """The row's level, falling back to its table's."""
        return entry.level or table.level

    def _check_sources(self, table: StandardTable, entry: SymbolEntry) -> None:
        if not entry.source_records:
            severity = (
                Severity.INVALID if entry.verification == Verification.VERIFIED
                else Severity.INCOMPLETE
            )
            code = (
                "unverified_claim" if entry.verification == Verification.VERIFIED
                else "missing_source_metadata"
            )
            self._add(
                code,
                severity,
                f"row is marked {entry.verification!r} but records no source",
                table,
                entry,
                missing=SOURCE_FIELDS,
            )
            return
        complete = [source for source in entry.source_records if source.is_complete]
        if not complete:
            gap = sorted({field for source in entry.source_records for field in source.missing_fields()})
            severity = (
                Severity.INVALID if entry.verification == Verification.VERIFIED
                else Severity.INCOMPLETE
            )
            code = (
                "unverified_claim" if entry.verification == Verification.VERIFIED
                else "missing_source_metadata"
            )
            self._add(
                code,
                severity,
                f"row is marked {entry.verification!r} but its citation is incomplete",
                table,
                entry,
                missing=gap,
            )
        for source in entry.source_records:
            self._check_source_fields(table, entry, source)

    def _check_source_fields(
        self, table: StandardTable, entry: SymbolEntry, source: SourceRecord
    ) -> None:
        if not source.source_id:
            self._add(
                "source_without_id",
                Severity.INCOMPLETE,
                "a source record has no source_id",
                table,
                entry,
                missing=("source_id",),
            )
        if source.verification_date and not _is_iso_date(source.verification_date):
            self._add(
                "bad_verification_date",
                Severity.INCOMPLETE,
                f"verification_date {source.verification_date!r} is not ISO-8601 (YYYY-MM-DD)",
                table,
                entry,
            )
        if source.source_year and not str(source.source_year).strip().isdigit():
            self._add(
                "bad_source_year",
                Severity.INCOMPLETE,
                f"source_year {source.source_year!r} is not a year",
                table,
                entry,
            )

    def _check_shared_patterns(self) -> None:
        """Report two rows claiming the same cell outside dense categories."""
        by_pattern: dict[tuple[int, ...], list[tuple[StandardTable, SymbolEntry]]] = {}
        for table in self.standard.iter_tables():
            for entry in table:
                if entry.cells and not entry.is_blocked:
                    by_pattern.setdefault(entry.dots, []).append((table, entry))
        for pattern, rows in sorted(by_pattern.items()):
            if len(rows) < 2:
                continue
            first_table, first_entry = rows[0]
            category = first_entry.category or first_entry.level or ""
            if category in DENSELY_PACKED_CATEGORIES:
                continue
            symbols = ", ".join(sorted({entry.symbol or "?" for _, entry in rows}))
            self._add(
                "duplicate_pattern",
                Severity.NOTICE,
                f"dots {list(pattern)} are claimed by {len(rows)} rows "
                f"({symbols}) outside a category where that is expected",
                first_table,
                first_entry,
            )

    def _check_metadata(self) -> None:
        metadata = self.standard.metadata
        if not metadata.dataset_version:
            self._add(
                "missing_dataset_version",
                Severity.INVALID,
                "metadata.json does not declare dataset_version",
            )
        if not metadata.edition:
            self._add(
                "missing_edition",
                Severity.INCOMPLETE,
                "metadata.json does not name the standard edition",
            )
        if not metadata.authority:
            self._add(
                "missing_authority",
                Severity.INCOMPLETE,
                "metadata.json does not name the publishing authority",
            )
        if not metadata.sources and not self.standard.sources:
            self._add(
                "dataset_without_source",
                Severity.INCOMPLETE,
                "the dataset as a whole cites no publication",
            )
        if metadata.is_sample:
            self._add(
                "sample_dataset",
                Severity.NOTICE,
                f"{self.standard.id} is a stand-in for a standard the project "
                "does not hold; it can never back official instruction",
            )

    def _check_coverage(self) -> None:
        """Report tables that are absent or empty, and blocked tables."""
        for name in TABLE_NAMES_ORDER:
            table = self.standard.tables.get(name)
            if table is None:
                self._add(
                    "missing_table",
                    Severity.NOTICE,
                    f"dataset has no {name} table",
                )
                continue
            blocked = sum(1 for entry in table if entry.is_blocked)
            if table.entries and blocked == len(table.entries):
                self._add(
                    "table_fully_blocked",
                    Severity.NOTICE,
                    f"every one of the {blocked} rows in {name} is a "
                    "placeholder, conflicting, or deprecated",
                    table,
                )

    def _check_conflicts(self) -> None:
        """Find rows whose sources disagree about the mapping.

        Two situations count as a conflict: rows that assert different cells
        for the same print symbol, and rows that are already marked
        ``CONFLICTING``.  Neither is auto-resolved.
        """
        grouped: dict[tuple[str, str], list[SymbolEntry]] = {}
        for table in self.standard.iter_tables():
            for entry in table:
                if entry.symbol:
                    grouped.setdefault((table.name, entry.symbol), []).append(entry)

        for (table_name, symbol), entries in sorted(grouped.items()):
            patterns = {entry.dots for entry in entries if entry.dots}
            already_conflicting = [entry for entry in entries if entry.is_conflicting]
            if len(patterns) < 2 and not already_conflicting:
                continue
            table = self.standard.tables.get(table_name)
            candidates = tuple(
                sorted(
                    f"dots {list(entry.dots)} ({entry.entry_id})"
                    for entry in entries
                    if entry.dots
                )
            )
            source_ids = tuple(
                sorted(
                    {
                        source.source_id
                        for entry in entries
                        for source in entry.source_records
                        if source.source_id
                    }
                )
            )
            record = ConflictRecord(
                symbol=symbol,
                standard=self.standard.id,
                table=table_name,
                candidates=candidates,
                source_ids=source_ids,
                entry_ids=tuple(entry.entry_id for entry in entries),
                note=(
                    "row(s) already marked conflicting"
                    if already_conflicting and len(patterns) < 2
                    else "two or more mappings recorded for one print symbol"
                ),
            )
            self._report.conflicts.append(record)
            if not already_conflicting:
                self._add(
                    "unmarked_conflict",
                    Severity.INVALID,
                    f"print symbol {symbol!r} has {len(patterns)} different "
                    "mappings but no row is marked 'conflicting'",
                    table,
                    entries[0],
                )


def _is_iso_date(value: str) -> bool:
    text = str(value).strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    year, month, day = text[:4], text[5:7], text[8:]
    return year.isdigit() and month.isdigit() and day.isdigit()


def validate_standard(standard: Standard) -> ValidationReport:
    """Convenience wrapper around :class:`StandardValidator`."""
    return StandardValidator(standard).validate()


def iter_all_issues(reports: Iterable[ValidationReport]) -> tuple[ValidationIssue, ...]:
    """Every finding across several reports."""
    return tuple(issue for report in reports for issue in report.issues)
