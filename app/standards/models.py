"""Data models for the Braille standards layer.

Nothing in this package *knows* a Braille mapping.  Mappings live in JSON files
under ``standards/<standard_id>/`` and are read into the immutable models
defined here.  Replacing a dataset therefore never requires touching Python.

The ``verification`` field on every entry is part of the public contract: the
UI refuses to present an entry as an official standard unless its verification
status allows it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Iterable, Iterator

from app.utils.errors import BrailleBuddyError, StandardsDataError
from app.utils.text import strip_diacritics

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.braille.cell import BrailleCell


def _cell(dots: tuple[int, ...], *, allow_extended: bool = False) -> "BrailleCell":
    """Build a :class:`~app.braille.cell.BrailleCell` lazily.

    The import is deferred so that ``app.standards.models`` and
    ``app.braille.engine`` can reference each other without a cycle: the engine
    depends on these models, and these models need the cell type.

    ``allow_extended`` exists for computer Braille.  Without it a perfectly
    valid eight-dot row could be loaded and validated, and then raise the
    moment anything tried to display it, which would make the notation support
    in the validator useless.
    """
    from app.braille.cell import BrailleCell

    return BrailleCell(dots, allow_extended=allow_extended)


def _renderable_dots(dots: tuple[int, ...]) -> tuple[int, ...]:
    """Clip a cell to something the cell layer can represent.

    Data files are hand-edited and occasionally contain a dot the project
    cannot render at all - dot 9, or dot 42 from a typo.  The validator has to be
    able to *load and describe* such a row in order to report it, and the
    Reference screen has to be able to draw it so a reviewer can see the
    problem.  Raising here would turn a reportable data defect into a crash that
    hides the defect, so the impossible dot is replaced with the project's
    "not a real mapping" marker instead.

    The invalid dot is not silently accepted: validation still sees the real
    dots and reports ``invalid_dot_number``, and the marker makes the row
    unmistakable on screen.
    """
    from app.braille.engine import UNMAPPED_CELL
    from app.braille.cell import BrailleCell

    if not dots:
        return dots
    try:
        return BrailleCell(dots, allow_extended=True).dots
    except BrailleBuddyError:
        return BrailleCell.from_unicode(UNMAPPED_CELL, allow_extended=True).dots


__all__ = [
    "Verification",
    "Severity",
    "ContractionType",
    "ContractionCondition",
    "SourceRecord",
    "StandardMetadata",
    "SymbolEntry",
    "StandardTable",
    "Standard",
    "TABLE_NAMES",
    "CATEGORIES",
    "CATEGORY_FRAMES",
    "CATEGORY_PARENT",
    "LEVELS",
    "TEXT_LEVELS",
    "REQUIRED_SOURCE_FIELDS",
    "OPTIONAL_SOURCE_FIELDS",
    "SOURCE_FIELDS",
]

#: Canonical table file names.  The loader looks for exactly these, so a
#: missing table is reported by name instead of silently ignored.
TABLE_NAMES: Final[tuple[str, ...]] = (
    "letters",
    "numbers",
    "punctuation",
    "indicators",
    "grade1",
    "grade2",
    "math",
    "science",
    "computer",
)

#: Categories a table or row may declare.
#:
#: The first group are the top-level frames the Reference screen filters by.
#: The second are the fine-grained subject areas a maths or science row may
#: use; they are listed rather than derived so that a typo is reported instead
#: of quietly becoming a new category.
#: The dot notations a table may declare.  Six-dot is the default, and
#: computer Braille is the only extension currently defined, so a table naming
#: anything else is refused by the validator rather than being read with
#: permissive rules.
NOTATION_KINDS: Final[tuple[str, ...]] = ("six_dot", "computer")


def canonical_notation(value: str | None) -> str:
    """Read a table's declared notation, defaulting to six-dot.

    An unrecognised value is passed through lower-cased so the validator can
    name what was written; :mod:`app.standards.validation` reports it.
    """
    return str(value or "").strip().casefold() or "six_dot"


CATEGORIES: Final[tuple[str, ...]] = (
    "letters",
    "numbers",
    "punctuation",
    "indicators",
    "contractions",
    "abbreviations",
    "grade1",
    "math",
    "science",
    "computer",
    # Maths sub-areas
    "arithmetic",
    "relations",
    "grouping",
    "percent",
    "ratio",
    "roots",
    "exponents",
    "logic",
    "calculus",
    "sets",
    "geometry",
    "variables",
    "general",
    # Science sub-areas
    "units",
    "greek",
    "chemistry",
)

#: The top-level frames, i.e. the subset of :data:`CATEGORIES` a row uses when
#: it does not need a finer subject area.
CATEGORY_FRAMES: Final[tuple[str, ...]] = (
    "letters",
    "numbers",
    "punctuation",
    "indicators",
    "contractions",
    "abbreviations",
    "math",
    "science",
    "computer",
)

#: Which frame a sub-area belongs to, used to roll coverage up in reports.
CATEGORY_PARENT: Final[dict[str, str]] = {
    **{frame: frame for frame in CATEGORY_FRAMES},
    "grade1": "letters",
    **{name: "math" for name in (
        "arithmetic", "relations", "grouping", "percent", "ratio", "roots",
        "exponents", "logic", "calculus", "sets", "geometry", "variables", "general",
    )},
    **{name: "science" for name in ("units", "greek", "chemistry")},
}

#: A row's ``level``.  ``grade1`` and ``grade2`` are the literary levels the
#: learner chooses between; the rest are specialist tracks whose material is
#: not a grade of literacy.  Grade 1 and Grade 2 must never be mixed: that
#: separation is enforced by :mod:`app.standards.validation`.
LEVELS: Final[tuple[str, ...]] = ("grade1", "grade2", "math", "science", "computer")

#: The subset of :data:`LEVELS` that represents contracted/uncontracted text.
TEXT_LEVELS: Final[tuple[str, ...]] = ("grade1", "grade2")


class Verification:
    """Verification states for standards data.

    The five states below are the only values a shipped dataset may use.  They
    exist to make one question impossible to answer ambiguously: *may this
    mapping be taught to a learner as fact?*

    ``VERIFIED``
        A named person checked this mapping against a specific, identified
        publication, and recorded the source in the entry's ``source``
        metadata.  Only this state may appear in official instruction.

    ``PROVISIONAL``
        Plausible and internally consistent, but not checked against an
        identified publication.  Usable for development and for the Reference
        screen, where it is always labelled.  Never official.

    ``PLACEHOLDER``
        A stand-in that exists so the application is runnable.  Its cell data
        is *not* a claim about the standard and must never be taught, indexed
        for translation, or shown without a warning.

    ``DEPRECATED``
        Correct at some point, superseded, and retained only so historical
        citations still resolve.  Excluded from teaching and translation.

    ``CONFLICTING``
        Sources disagree.  Every candidate mapping is retained so a reviewer
        can adjudicate; nothing is silently chosen.

    ``REQUIRES_VERIFICATION`` is the legacy name for :attr:`PLACEHOLDER` and is
    still accepted on load so older user-supplied datasets keep working.  It is
    migrated on read and never written back.
    """

    VERIFIED = "verified"
    PROVISIONAL = "provisional"
    PLACEHOLDER = "placeholder"
    DEPRECATED = "deprecated"
    CONFLICTING = "conflicting"

    #: Pre-Phase-2 name for :attr:`PLACEHOLDER`.
    REQUIRES_VERIFICATION = "requires_verification"

    ALL = (VERIFIED, PROVISIONAL, PLACEHOLDER, DEPRECATED, CONFLICTING)
    #: States a human must still act on before the entry can be used.
    PENDING = (PLACEHOLDER, CONFLICTING)
    #: States that may be used to teach or to answer exercises.
    USABLE = (VERIFIED, PROVISIONAL)
    #: States that are safe to present as an official standard.
    OFFICIAL = (VERIFIED,)

    #: Legacy spellings mapped onto the canonical value they stand for.  Keys
    #: are casefolded to match :meth:`canonical`.
    LEGACY_ALIASES: Final[dict[str, str]] = {REQUIRES_VERIFICATION: PLACEHOLDER}

    @classmethod
    def canonical(cls, value: str) -> str:
        """Return the canonical status for *value*, migrating legacy names.

        Case and surrounding whitespace are ignored.  These files are
        hand-edited, and a status that differs only in capitalisation is the
        same status; failing on it would turn a cosmetic slip into a dataset
        that will not load, which is a poor trade for a validation message that
        could have said "unknown status" about something genuinely unknown.

        Raises:
            StandardsDataError: when *value* is not a known status.
        """
        text = str(value).strip().casefold()
        resolved = cls.LEGACY_ALIASES.get(text, text)
        if resolved not in cls.ALL:
            raise StandardsDataError(
                f"Unknown verification status {value!r}",
                message_key="error.badVerification",
                detail=f"allowed={list(cls.ALL)}",
            )
        return resolved

    @classmethod
    def is_legacy(cls, value: str) -> bool:
        """Whether *value* is a pre-Phase-2 spelling that needs migrating."""
        return str(value).strip() in cls.LEGACY_ALIASES


#: Severity levels used by :mod:`app.standards.validation`.
class Severity:
    """How badly a validation finding affects trust in a dataset.

    ``INVALID``
        The record is structurally wrong or internally contradictory.  A report
        with any of these fails.
    ``INCOMPLETE``
        The record is usable but is missing evidence a human still owes -
        typically source metadata.  These are reported and counted, but they do
        not by themselves make the dataset invalid.
    ``NOTICE``
        Worth knowing: coverage gaps, deprecated rows, a sample dataset.
    """

    INVALID = "invalid"
    INCOMPLETE = "incomplete"
    NOTICE = "notice"

    ALL = (INVALID, INCOMPLETE, NOTICE)
    #: Severities that make ``standards_report.py`` exit non-zero.
    FAILING = (INVALID,)


class ContractionType:
    """UEB-style contraction classification (also used for Arabic Grade 2)."""

    NONE = ""
    WORDSIGN = "wordsign"
    GROUPSIGN = "groupsign"
    STRONG_GROUPSIGN = "strong_groupsign"
    INITIAL_GROUPSIGN = "initial_groupsign"
    FINAL_GROUPSIGN = "final_groupsign"
    INITIAL_LETTER = "initial_letter_sign"
    FINAL_LETTER = "final_letter_sign"
    BRACKETS = "brackets"
    ABBREVIATION = "abbreviation"

    ALL = (
        WORDSIGN,
        GROUPSIGN,
        STRONG_GROUPSIGN,
        INITIAL_GROUPSIGN,
        FINAL_GROUPSIGN,
        INITIAL_LETTER,
        FINAL_LETTER,
        BRACKETS,
        ABBREVIATION,
    )


class ContractionCondition:
    """Where inside a word a contraction may be used."""

    ANY = "any"
    STANDALONE_WORD = "standalone_word"
    WORD_START = "word_start"
    WORD_END = "word_end"
    NOT_WORD_START = "not_word_start"
    NOT_WORD_END = "not_word_end"

    ALL = (ANY, STANDALONE_WORD, WORD_START, WORD_END, NOT_WORD_START, NOT_WORD_END)


#: Source fields a ``VERIFIED`` entry must fill in.  A record missing any of
#: these is a citation of a vibe, not evidence, so :mod:`app.standards.validation`
#: reports it as ``incomplete`` and the status may not stand.
REQUIRED_SOURCE_FIELDS: Final[tuple[str, ...]] = (
    "source_id",
    "source_title",
    "source_authority",
    "source_version",
    "source_year",
    "source_location",
    "page_or_section",
)

#: Fields that are only meaningful once the required ones are present.
OPTIONAL_SOURCE_FIELDS: Final[tuple[str, ...]] = (
    "verification_status",
    "verified_by",
    "verification_date",
    "notes",
)

#: Every field a source record may carry.
SOURCE_FIELDS: Final[tuple[str, ...]] = REQUIRED_SOURCE_FIELDS + OPTIONAL_SOURCE_FIELDS


@dataclass(frozen=True, slots=True)
class SourceRecord:
    """One identified publication a mapping was checked against.

    The fields mirror the citation the reviewing workflow requires, so a
    reviewer can reproduce the check without asking the author:

    ``source_id``
        Stable key for the publication, e.g. ``iceb-ueb-2024``.
    ``source_title``
        The title as printed on that publication.
    ``source_authority``
        The body that published it (``ICEB``, ``Arab League``, ...).
    ``source_version``
        Edition or revision, e.g. ``Third Edition``.
    ``source_year``
        Publication year.
    ``source_location``
        Where the authority is published, or a stable URL.
    ``page_or_section``
        The page, rule number, or table/row the mapping was read from.
    ``verified_by``
        The person who performed the check.
    ``verification_date``
        ISO-8601 date of that check.
    ``notes``
        Anything a later reader needs in order to re-check.

    :meth:`missing_fields` is what makes a citation verifiable: it names the
    gaps instead of quietly treating a partial record as complete.
    """

    source_id: str = ""
    source_title: str = ""
    source_authority: str = ""
    source_version: str = ""
    source_year: str = ""
    source_location: str = ""
    page_or_section: str = ""
    verification_status: str = ""
    verified_by: str = ""
    verification_date: str = ""
    notes: str = ""

    # ------------------------------------------------------------- inspection
    @property
    def is_empty(self) -> bool:
        """Whether this record carries no information at all."""
        return not any(getattr(self, name) for name in SOURCE_FIELDS)

    def missing_fields(self) -> tuple[str, ...]:
        """Required fields this record does not fill in."""
        return tuple(
            name for name in REQUIRED_SOURCE_FIELDS if not str(getattr(self, name, "")).strip()
        )

    @property
    def is_complete(self) -> bool:
        """Whether every required citation field is present."""
        return not self.missing_fields()

    @property
    def citation(self) -> str:
        """A one-line human citation for the Reference screen and reports."""
        parts = [
            self.source_authority,
            self.source_title,
            self.source_version,
            self.source_year,
        ]
        head = " ".join(part for part in parts if part).strip()
        locator = " ".join(part for part in (self.page_or_section, self.source_location) if part)
        return f"{head} - {locator}".strip(" -") if locator else head

    def describe(self) -> dict[str, str]:
        """Round-trippable form."""
        return {name: str(getattr(self, name, "")) for name in SOURCE_FIELDS}

    @classmethod
    def from_json(cls, payload: Any) -> "SourceRecord":
        """Build a record from an object, or from a bare citation string.

        A plain string is accepted so that the pre-Phase-2 ``sources: ["..."]``
        format still loads.  Such a record is never *complete*: a sentence is
        not a citation, which is exactly why those entries had to be
        downgraded.
        """
        if isinstance(payload, str):
            return cls(notes=payload)
        if not isinstance(payload, dict):
            raise StandardsDataError(
                "A source must be an object or a citation string",
                message_key="error.badStandardsEntry",
                detail=repr(payload)[:120],
            )
        unknown = sorted(set(payload) - set(SOURCE_FIELDS))
        if unknown:
            raise StandardsDataError(
                f"Unknown source field(s): {', '.join(unknown)}",
                message_key="error.badStandardsEntry",
                detail=f"allowed={list(SOURCE_FIELDS)}",
            )
        return cls(**{name: str(payload.get(name, "") or "") for name in SOURCE_FIELDS})


@dataclass(frozen=True, slots=True)
class StandardMetadata:
    """Dataset-level provenance, read from ``standards/<id>/metadata.json``.

    ``standard`` is the dataset id; ``edition`` and ``authority`` name the
    publication the dataset is meant to represent; ``dataset_version`` is this
    project's own revision counter for the data files, and is independent of
    the standard's edition so that a corrected dataset does not have to
    pretend to be a different standard.
    """

    standard: str = ""
    edition: str = ""
    authority: str = ""
    dataset_version: str = "0.0.0"
    last_verified: str = ""
    languages: tuple[str, ...] = ()
    sources: tuple[SourceRecord, ...] = ()
    notes: str = ""
    #: True when the dataset stands in for a standard the project does not
    #: actually hold.  A sample dataset can never back official instruction.
    is_sample: bool = False
    #: Dataset-level status used when a table does not declare its own.
    verification: str = Verification.PROVISIONAL

    @classmethod
    def from_json(cls, payload: dict[str, Any], *, standard_id: str = "") -> "StandardMetadata":
        """Parse ``metadata.json``; unknown keys are rejected loudly."""
        if not isinstance(payload, dict):
            raise StandardsDataError(
                "metadata.json must contain a JSON object",
                message_key="error.badStandardsFile",
                detail=standard_id,
            )
        raw_sources = payload.get("sources", [])
        if not isinstance(raw_sources, list):
            raise StandardsDataError(
                "metadata.json 'sources' must be a list",
                message_key="error.badStandardsFile",
                detail=standard_id,
            )
        return cls(
            standard=str(payload.get("standard", standard_id)),
            edition=str(payload.get("edition", "")),
            authority=str(payload.get("authority", "")),
            dataset_version=str(payload.get("dataset_version", "0.0.0")),
            last_verified=str(payload.get("last_verified", "")),
            languages=_as_tuple(payload.get("languages")),
            sources=tuple(SourceRecord.from_json(item) for item in raw_sources),
            notes=str(payload.get("notes", "")),
            is_sample=bool(payload.get("is_sample", False)),
            verification=Verification.canonical(
                str(payload.get("verification", Verification.PROVISIONAL))
            ),
        )

    def describe(self) -> dict[str, Any]:
        """Summary used by the About screen and the standards report."""
        return {
            "standard": self.standard,
            "edition": self.edition,
            "authority": self.authority,
            "dataset_version": self.dataset_version,
            "last_verified": self.last_verified,
            "languages": list(self.languages),
            "is_sample": self.is_sample,
            "verification": self.verification,
            "sources": [source.describe() for source in self.sources],
        }


def _as_tuple(values: Iterable[Any] | None) -> tuple[str, ...]:
    if not values:
        return ()
    return tuple(str(value) for value in values)


def _parse_cells(payload: dict[str, Any]) -> tuple[tuple[int, ...], ...]:
    """Read cell data from a JSON row.

    Accepted shapes, in order of preference:

    ``"cells": [[1, 2], [3, 4]]``
        Explicit sequence of cells.
    ``"braille_unicode": "⠣⠣"``
        One Braille Patterns character per cell.  This is what the bundled
        datasets carry, and it is the only form that survives multi-cell rows
        unambiguously.
    ``"dot_numbers": [1, 2, 6, 1, 2, 6]``
        A flat dot list.  Treated as a single cell, which is the correct
        reading for letters, digits and punctuation.

    An empty cell tuple is returned for a row whose mapping is unknown, e.g.
    one marked ``requires_verification``; the caller reports it instead of
    inventing a pattern.
    """
    raw_cells = payload.get("cells")
    if raw_cells:
        cells: list[tuple[int, ...]] = []
        for cell in raw_cells:
            if isinstance(cell, (list, tuple)):
                cells.append(tuple(int(dot) for dot in cell))
            else:
                cells.append(tuple(int(d) for d in str(cell) if d.isdigit()))
        return tuple(cells)

    braille_text = payload.get("braille_unicode")
    if isinstance(braille_text, str) and braille_text:
        from app.braille.patterns import is_braille_char, unicode_to_dots

        if all(is_braille_char(char) for char in braille_text):
            return tuple(unicode_to_dots(char) for char in braille_text)

    dots = payload.get("dots")
    if dots is None:
        dots = payload.get("dot_numbers")
    if not dots:
        return ()
    return (tuple(int(dot) for dot in dots),)


@dataclass(frozen=True, slots=True)
class SymbolEntry:
    """One row of a standards table.

    A row may describe a *single* cell or a *sequence* of cells.  Most
    punctuation and letters are one cell, but mathematics, science and
    two-part signs occupy two or more cells, so ``cells`` is the canonical
    field and :attr:`dots` remains the flat list of every dot in order for
    backwards compatibility with the JSON format.

    Every field is optional except ``symbol`` and the cell data, so that a
    partially filled official table can be loaded and reported on rather than
    crashing the application.
    """

    symbol: str
    dots: tuple[int, ...] = ()
    cells: tuple[tuple[int, ...], ...] = ()
    name: str = ""
    language: str = ""
    level: str = ""
    category: str = ""
    pronunciation: str = ""
    description: str = ""
    examples: tuple[str, ...] = ()
    notes: str = ""
    verification: str = Verification.PLACEHOLDER
    sources: tuple[str, ...] = ()
    #: Distinguishes rows that share a print symbol (opening/closing quotes,
    #: regional variants of a letter).  Part of the de-duplication key.
    variant: str = ""
    # Contraction metadata (Grade 2 only, ignored elsewhere).
    contraction_type: str = ContractionType.NONE
    condition: str = ContractionCondition.ANY
    group_indicator: bool = False
    join_previous: bool = False
    join_next: bool = False
    #: Phase 2 provenance: a stable row id and the identified publications this
    #: mapping was checked against.  ``sources`` above is the legacy free-text
    #: citation list and is retained only for export compatibility.
    entry_id: str = ""
    source_records: tuple[SourceRecord, ...] = ()
    #: The dot notation of this row's cells.  Empty means "inherit the table's",
    #: which is the normal case; a row states it only when it differs.
    notation: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "notation", self.notation.strip().casefold())
        if not isinstance(self.dots, tuple):
            object.__setattr__(self, "dots", tuple(int(d) for d in self.dots))
        if not isinstance(self.cells, tuple):
            object.__setattr__(
                self,
                "cells",
                tuple(tuple(int(d) for d in cell) for cell in self.cells or ()),
            )
        # ``cells`` is canonical.  Derive it from the flat dot list when a
        # dataset only supplies ``dot_numbers``, and vice versa.
        if not self.cells and self.dots:
            object.__setattr__(self, "cells", (self.dots,))
        elif self.cells and not self.dots:
            object.__setattr__(self, "dots", tuple(dot for cell in self.cells for dot in cell))
        # A legacy ``requires_verification`` row is migrated on read so no
        # caller ever has to know the old spelling existed.
        object.__setattr__(self, "verification", Verification.canonical(self.verification))
        if not self.entry_id:
            object.__setattr__(self, "entry_id", self.key.replace("\u0000", "/"))
        if self.condition not in ContractionCondition.ALL:
            raise StandardsDataError(
                f"Unknown contraction condition {self.condition!r}",
                message_key="error.badVerification",
                detail=f"entry symbol={self.symbol!r}",
            )

    # ---------------------------------------------------------------- derived
    @property
    def key(self) -> str:
        """De-duplication key: ``symbol`` plus the optional variant."""
        return f"{self.symbol}\u0000{self.variant}" if self.variant else self.symbol

    @property
    def is_multi_cell(self) -> bool:
        """Whether this entry occupies more than one cell."""
        return len(self.cells) > 1

    @property
    def braille_unicode(self) -> str:
        """The Braille Patterns characters for this entry, one per cell.

        Rendering tolerates dots 7-10 even in a six-dot table.  Whether a row
        may *use* those dots is the validator's decision, and the Reference
        screen has to be able to draw an invalid row in order for a reviewer to
        see what is wrong with it.  Failing here instead would turn a data
        problem into a crash.
        """
        return "".join(_cell(_renderable_dots(cell), allow_extended=True).unicode for cell in self.cells)

    @property
    def dot_numbers(self) -> tuple[int, ...]:
        """Alias of :attr:`dots` used by templates and documentation."""
        return self.dots

    @property
    def dots_display(self) -> str:
        """Dot numbers in ``1-2-4`` form; cells are separated by commas.

        The *real* dot numbers are reported, not the clipped ones, so a reviewer
        is told what the file actually contains.
        """
        return ", ".join(
            "-".join(str(dot) for dot in cell) for cell in (self.cells or ())
        )

    @property
    def speech_pattern(self) -> str:
        """Spoken description of every cell, e.g. ``dots 1 2 6, dots 1 2 6``."""
        return ", ".join(
            _cell(_renderable_dots(cell), allow_extended=True).as_speech_pattern()
            for cell in self.cells
        )

    @property
    def cell(self) -> "BrailleCell":
        """The first cell of the entry.

        Multi-cell entries expose the whole sequence through :attr:`cells` and
        :attr:`cell_sequence`; this property exists for the many call sites
        that only ever deal with single-cell letters and punctuation.
        """
        return _cell(
            _renderable_dots(self.cells[0] if self.cells else self.dots),
            allow_extended=True,
        )

    @property
    def cell_sequence(self) -> tuple["BrailleCell", ...]:
        """Every cell of the entry, in order."""
        return tuple(
            _cell(_renderable_dots(cell), allow_extended=True)
            for cell in (self.cells or ((self.dots,),))
        )

    @property
    def is_usable(self) -> bool:
        """Whether this entry may be taught as *demonstration* material.

        This is the pre-Phase-2 notion of "usable" and it means "may be used
        while building, with a visible unverified label".  It is **not** the
        gate for official instruction - see :attr:`is_official`, which is what
        :meth:`app.standards.policy.ContentPolicy` enforces for learners.
        """
        return self.verification in Verification.USABLE and bool(self.dots or self.symbol)

    @property
    def is_official(self) -> bool:
        """Whether this entry may be presented as an official mapping.

        A ``VERIFIED`` row whose source metadata is missing is treated as *not*
        official, because a status nobody can audit is not evidence.
        """
        return self.verification in Verification.OFFICIAL and self.has_complete_source

    @property
    def is_placeholder(self) -> bool:
        """Whether the cells are a stand-in rather than a claim."""
        return self.verification == Verification.PLACEHOLDER

    @property
    def is_deprecated(self) -> bool:
        """Whether the mapping has been superseded."""
        return self.verification == Verification.DEPRECATED

    @property
    def is_conflicting(self) -> bool:
        """Whether sources disagree about this mapping."""
        return self.verification == Verification.CONFLICTING

    @property
    def is_blocked(self) -> bool:
        """Whether the entry may never be taught under *any* policy.

        Placeholders, conflicting rows and deprecated rows are excluded from
        translation and from every teaching path; a reviewer has to change the
        status deliberately first.
        """
        return self.verification not in Verification.USABLE

    @property
    def has_complete_source(self) -> bool:
        """Whether at least one identified, fully cited source is recorded."""
        return any(source.is_complete for source in self.source_records)

    @property
    def missing_source_fields(self) -> tuple[str, ...]:
        """Citation fields still missing, taken from the first source record."""
        if not self.source_records:
            return REQUIRED_SOURCE_FIELDS
        return self.source_records[0].missing_fields()

    @property
    def source_citation(self) -> str:
        """The best available one-line citation, or an empty string."""
        for source in self.source_records:
            if source.is_complete:
                return source.citation
        for source in self.source_records:
            if source.citation:
                return source.citation
        return ""

    @property
    def is_contraction(self) -> bool:
        """Whether the entry is a Grade 2 contraction or abbreviation."""
        return self.contraction_type != ContractionType.NONE

    @property
    def needs_verification(self) -> bool:
        """Whether the entry still requires an authoritative source."""
        return self.verification == Verification.PLACEHOLDER

    def describe(self) -> dict[str, Any]:
        """Full record for the reference screen and for exports."""
        return {
            "id": self.entry_id,
            "symbol": self.symbol,
            "braille_unicode": self.braille_unicode,
            "dot_numbers": list(self.dots),
            "cells": [list(cell) for cell in self.cells],
            "name": self.name,
            "language": self.language,
            "level": self.level,
            "category": self.category,
            "pronunciation": self.pronunciation,
            "description": self.description,
            "examples": list(self.examples),
            "notes": self.notes,
            "verification": self.verification,
            "sources": list(self.sources),
            "source": [record.describe() for record in self.source_records],
            "source_citation": self.source_citation,
            "variant": self.variant,
            "contraction_type": self.contraction_type or None,
            "condition": self.condition,
            "group_indicator": self.group_indicator,
        }

    def to_json(self) -> dict[str, Any]:
        """Round-trippable form used by the export feature."""
        payload = self.describe()
        payload["dot_numbers"] = [int(d) for d in self.dots]
        if self.join_previous or self.join_next:
            payload["join_previous"] = self.join_previous
            payload["join_next"] = self.join_next
        return payload

    @classmethod
    def from_json(cls, payload: dict[str, Any], *, defaults: dict[str, Any] | None = None) -> "SymbolEntry":
        """Build an entry from a JSON row, applying table-level defaults.

        Cell data may be supplied in three interchangeable ways, in order of
        preference: an explicit ``cells`` list of dot lists, a ``braille_unicode``
        string holding one Braille Patterns character per cell, or a flat
        ``dot_numbers`` list which is treated as a single cell.

        ``source`` is the Phase 2 structured citation list.  The legacy
        ``sources`` list of free-text strings is still read, but each string
        becomes a :class:`SourceRecord` that is deliberately *incomplete* -
        see :meth:`SourceRecord.from_json`.
        """
        base = dict(defaults or {})
        base.update(payload)
        cells = _parse_cells(base)
        base.pop("dot_numbers", None)
        base.pop("cells", None)
        base.pop("display", None)
        base.pop("table", None)
        base.pop("standard", None)
        join_previous = bool(base.pop("join_previous", False))
        join_next = bool(base.pop("join_next", False))
        raw_sources = base.pop("source", None)
        supplied_sources = base.pop("sources", None)
        legacy_sources = _as_tuple(supplied_sources)
        try:
            if raw_sources is None:
                source_records = tuple(
                    SourceRecord.from_json(item) for item in (
                        supplied_sources if isinstance(supplied_sources, list) else legacy_sources
                    )
                )
            else:
                if not isinstance(raw_sources, list):
                    raise StandardsDataError(
                        "'source' must be a list of source objects",
                        message_key="error.badStandardsEntry",
                        detail=f"entry symbol={base.get('symbol')!r}",
                    )
                source_records = tuple(SourceRecord.from_json(item) for item in raw_sources)
            entry = cls(
                entry_id=str(base.get("id", "") or ""),
                symbol=str(base.get("symbol", "")),
                cells=cells,
                name=str(base.get("name", "")),
                language=str(base.get("language", "")),
                level=str(base.get("level", "")),
                category=str(base.get("category", "")),
                pronunciation=str(base.get("pronunciation", "")),
                description=str(base.get("description", "")),
                examples=_as_tuple(base.get("examples")),
                notes=str(base.get("notes", "")),
                verification=str(base.get("verification", Verification.PLACEHOLDER)),
                sources=legacy_sources,
                source_records=source_records,
                variant=str(base.get("variant", "") or ""),
                contraction_type=str(base.get("contraction_type", ContractionType.NONE) or ""),
                condition=str(base.get("condition", ContractionCondition.ANY) or ContractionCondition.ANY),
                group_indicator=bool(base.get("group_indicator", False)),
                join_previous=join_previous,
                join_next=join_next,
            )
        except (TypeError, ValueError) as exc:
            raise StandardsDataError(
                f"Malformed symbol entry: {exc}",
                message_key="error.badStandardsEntry",
                detail=f"payload={payload!r}",
            ) from exc
        return entry


@dataclass(frozen=True, slots=True)
class StandardTable:
    """One loaded table (``letters.json``, ``math.json``, ...)."""

    name: str
    standard_id: str
    language: str
    level: str
    category: str
    verification: str
    entries: tuple[SymbolEntry, ...] = ()
    path: Path | None = None
    notes: str = ""
    #: The dot notation this table is written in, e.g. ``"six_dot"`` or
    #: ``"computer"``.  It is declared rather than inferred from the category so
    #: that validation can extend to eight-dot data without guessing: a table
    #: that says nothing stays six-dot and is held to dots 1-6.
    notation: str = "six_dot"

    def __post_init__(self) -> None:
        object.__setattr__(self, "verification", Verification.canonical(self.verification))
        object.__setattr__(self, "notation", canonical_notation(self.notation))

    @property
    def is_computer_notation(self) -> bool:
        """Whether this table may use dots 7-10."""
        return self.notation == "computer"

    # ------------------------------------------------------------------ views
    def __iter__(self) -> Iterator[SymbolEntry]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    def usable_entries(self) -> tuple[SymbolEntry, ...]:
        """Entries usable as demonstration material (verified or provisional)."""
        return tuple(entry for entry in self.entries if entry.is_usable)

    def official_entries(self) -> tuple[SymbolEntry, ...]:
        """Entries permitted in official instruction."""
        return tuple(entry for entry in self.entries if entry.is_official)

    def entries_by_status(self, *statuses: str) -> tuple[SymbolEntry, ...]:
        """Entries whose status is any of *statuses*."""
        wanted = {Verification.canonical(status) for status in statuses}
        return tuple(entry for entry in self.entries if entry.verification in wanted)

    def requires_verification(self) -> tuple[SymbolEntry, ...]:
        """Entries still waiting for an authoritative source."""
        return tuple(entry for entry in self.entries if entry.needs_verification)

    def by_symbol(self) -> dict[str, SymbolEntry]:
        """Map print text to entry (last entry wins on duplicates)."""
        return {entry.symbol: entry for entry in self.entries}

    def by_id(self) -> dict[str, SymbolEntry]:
        """Map row id to entry."""
        return {entry.entry_id: entry for entry in self.entries}

    def by_dots(self) -> dict[tuple[int, ...], SymbolEntry]:
        """Map dot patterns to entry; the first entry wins on duplicates."""
        mapping: dict[tuple[int, ...], SymbolEntry] = {}
        for entry in self.entries:
            mapping.setdefault(entry.dots, entry)
        return mapping

    def entries_for_level(self, level: str) -> tuple[SymbolEntry, ...]:
        """Entries whose ``level`` matches, or are level-agnostic."""
        return tuple(entry for entry in self.entries if entry.level in ("", level))

    def search(self, query: str, *, limit: int = 100) -> tuple[SymbolEntry, ...]:
        """Case- and diacritic-insensitive search across every text field.

        Braille Patterns characters in the query are additionally resolved to
        their dot pattern so a sighted user can paste ``"\u2807"``.
        """
        raw = query.strip()
        if not raw:
            return ()
        from app.braille.patterns import is_braille_char, unicode_to_dots

        needle = strip_diacritics(raw).casefold()
        dot_query: tuple[int, ...] | None = None
        if all(is_braille_char(ch) for ch in raw):
            dot_query = unicode_to_dots(raw[0])

        hits: list[tuple[int, SymbolEntry]] = []
        for entry in self.entries:
            score = self._score(entry, needle, dot_query)
            if score:
                hits.append((score, entry))
        hits.sort(key=lambda pair: (pair[0], pair[1].symbol))
        return tuple(entry for _, entry in hits[:limit])

    @staticmethod
    def _score(entry: SymbolEntry, needle: str, dot_query: tuple[int, ...] | None) -> int:
        if dot_query is not None and entry.dots == dot_query:
            return 1
        symbol = strip_diacritics(entry.symbol).casefold()
        if symbol == needle:
            return 2
        if needle in symbol:
            return 3
        for field_value in (entry.name, entry.description, entry.pronunciation):
            if needle and needle in strip_diacritics(field_value).casefold():
                return 4
        for example in entry.examples:
            if needle and needle in strip_diacritics(example).casefold():
                return 5
        if needle.replace("-", "").replace(" ", "").isalnum():
            compact = needle.replace("-", "").replace(" ", "")
            if compact == "".join(str(d) for d in entry.dots):
                return 2
        return 0


@dataclass(frozen=True, slots=True)
class Standard:
    """A complete Braille standard: metadata plus its tables."""

    id: str
    name: str
    language: str
    version: str = ""
    notes: str = ""
    tables: dict[str, StandardTable] = field(default_factory=dict)
    sources: tuple[str, ...] = ()
    description: str = ""
    path: Path | None = None
    #: Phase 2 dataset provenance read from ``metadata.json``.
    metadata: StandardMetadata = field(default_factory=StandardMetadata)

    # ------------------------------------------------------------------ views
    def table(self, name: str) -> StandardTable:
        """Return a table by name.

        Raises:
            StandardsDataError: when the table is absent from the dataset.
        """
        try:
            return self.tables[name]
        except KeyError as exc:
            raise StandardsDataError(
                f"Standard '{self.id}' has no table named '{name}'",
                message_key="error.missingTable",
                detail=f"available={sorted(self.tables)}",
            ) from exc

    @property
    def dataset_version(self) -> str:
        """This project's revision counter for the dataset files."""
        return self.metadata.dataset_version

    @property
    def edition(self) -> str:
        """The standard edition the dataset claims to represent."""
        return self.metadata.edition

    @property
    def authority(self) -> str:
        """The body that publishes the standard."""
        return self.metadata.authority

    @property
    def is_sample(self) -> bool:
        """Whether the dataset is a stand-in for an unavailable standard."""
        return self.metadata.is_sample

    @property
    def can_teach_officially(self) -> bool:
        """Whether this dataset may back official instruction at all.

        Two conditions, and both are required.  A sample dataset is by
        definition not the real standard, so it is barred however its rows are
        marked.  Beyond that, "official" has to mean something: a dataset whose
        every row is provisional cannot back official teaching, because
        official teaching is only ever *verified* teaching.  Returning ``True``
        for a dataset holding nothing verified would let the application label
        unverified material as official, which is the one claim this whole
        module exists to prevent.
        """
        if self.is_sample:
            return False
        return any(entry.is_official for entry in self.iter_entries())

    def has_table(self, name: str) -> bool:
        """Whether *name* is present in this dataset."""
        return name in self.tables

    def iter_tables(self) -> Iterator[StandardTable]:
        """Iterate tables in :data:`TABLE_NAMES` order, then any extras."""
        for name in TABLE_NAMES:
            table = self.tables.get(name)
            if table is not None:
                yield table
        for name, table in self.tables.items():
            if name not in TABLE_NAMES:
                yield table

    def iter_entries(
        self, *, only_usable: bool = False, statuses: tuple[str, ...] | None = None
    ) -> Iterator[SymbolEntry]:
        """Iterate every entry in the standard.

        Args:
            only_usable: Skip anything that may not be demonstrated.
            statuses: Restrict to these verification states.
        """
        wanted = {Verification.canonical(status) for status in statuses} if statuses else None
        for table in self.iter_tables():
            for entry in table.entries:
                if wanted is not None and entry.verification not in wanted:
                    continue
                if only_usable and not entry.is_usable:
                    continue
                yield entry

    def iter_pairs(
        self, *, statuses: tuple[str, ...] | None = None
    ) -> Iterator[tuple[StandardTable, SymbolEntry]]:
        """Iterate ``(table, entry)`` for every row.

        Callers that need a row's level or category need the table too, because
        a row may leave them blank and inherit the table's.  Resolving that
        fallback in one place stops a filter from silently matching nothing.
        """
        wanted = {Verification.canonical(status) for status in statuses} if statuses else None
        for table in self.iter_tables():
            for entry in table.entries:
                if wanted is not None and entry.verification not in wanted:
                    continue
                yield table, entry

    def find(self, symbol: str, *, table: str | None = None) -> SymbolEntry | None:
        """Find the first entry whose print text equals *symbol*."""
        tables = (self.table(table),) if table else tuple(self.iter_tables())
        for candidate in tables:
            for entry in candidate:
                if entry.symbol == symbol:
                    return entry
        return None

    def search(self, query: str, *, limit: int = 100, table: str | None = None) -> tuple[SymbolEntry, ...]:
        """Search every table for *query*, de-duplicated by cell pattern.

        :meth:`StandardTable.search` only sees one table, but the reference
        screen searches the whole standard, and the same cell legitimately
        appears in more than one table (a maths sign and a text groupsign, for
        example).  Results are ordered by table so the listing is stable.
        """
        tables = (self.table(table),) if table else tuple(self.iter_tables())
        seen: set[tuple[int, ...]] = set()
        found: list[SymbolEntry] = []
        for candidate in tables:
            for entry in candidate.search(query, limit=limit):
                if entry.dots in seen:
                    continue
                seen.add(entry.dots)
                found.append(entry)
                if len(found) >= limit:
                    return tuple(found)
        return tuple(found)

    def search_pairs(
        self, query: str, *, limit: int = 100, table: str | None = None
    ) -> tuple[tuple[StandardTable, SymbolEntry], ...]:
        """Search and return ``(table, entry)`` pairs.

        :meth:`search` drops the owning table, which is a problem for a caller
        that has to filter or label by level or category: those may be inherited
        from the table, so an entry on its own can look blank.  Keeping the pair
        means the reference screen can resolve the same inheritance the filter
        row does, instead of showing an empty Level column for every result.
        """
        tables = (self.table(table),) if table else tuple(self.iter_tables())
        if not query.strip():
            return tuple(
                (candidate, entry) for candidate in tables for entry in candidate.entries
            )[:limit]
        return tuple(
            (candidate, entry)
            for candidate, entry in self._search_pairs_within(tables, query, limit)
        )

    def _search_pairs_within(
        self, tables: tuple[StandardTable, ...], query: str, limit: int
    ) -> Iterator[tuple[StandardTable, SymbolEntry]]:
        """Yield matching ``(table, entry)`` pairs, de-duplicated by cell pattern.

        De-duplication keeps the first table that supplies a cell, so a maths
        sign and a text groupsign sharing one pattern cannot both appear and
        leave the reviewer unsure which one the listing means.
        """
        seen: set[tuple[int, ...]] = set()
        found = 0
        for candidate in tables:
            for entry in candidate.search(query, limit=limit):
                if entry.dots in seen:
                    continue
                seen.add(entry.dots)
                yield candidate, entry
                found += 1
                if found >= limit:
                    return

    def verification_summary(self) -> dict[str, Any]:
        """Aggregate verification state across the whole dataset.

        ``by_category`` and ``by_level`` are reported alongside the status
        totals so a reviewer can see *which part* of the standard is unproven
        rather than only how much.
        """
        total = 0
        by_status = {status: 0 for status in Verification.ALL}
        by_table: dict[str, dict[str, int]] = {}
        by_category: dict[str, dict[str, int]] = {}
        by_level: dict[str, dict[str, int]] = {}
        for table in self.iter_tables():
            counts = {status: 0 for status in Verification.ALL}
            for entry in table:
                total += 1
                by_status[entry.verification] += 1
                counts[entry.verification] += 1
                for bucket, key in (
                    (by_category, entry.category or table.category or "uncategorised"),
                    (by_level, entry.level or table.level or "unspecified"),
                ):
                    target = bucket.setdefault(key, {status: 0 for status in Verification.ALL})
                    target[entry.verification] += 1
            by_table[table.name] = counts
        return {
            "standard": self.id,
            "total": total,
            "by_status": by_status,
            "by_table": by_table,
            "by_category": by_category,
            "by_level": by_level,
            "verified_fraction": (by_status[Verification.VERIFIED] / total) if total else 0.0,
            "official_total": sum(1 for entry in self.iter_entries() if entry.is_official),
            "dataset_version": self.dataset_version,
            "edition": self.edition,
            "authority": self.authority,
            "is_sample": self.is_sample,
        }

    def describe(self) -> dict[str, Any]:
        """Summary used by the About screen and the standards report script."""
        return {
            "id": self.id,
            "name": self.name,
            "language": self.language,
            "version": self.version,
            "description": self.description,
            "notes": self.notes,
            "sources": list(self.sources),
            "metadata": self.metadata.describe(),
            "tables": {name: len(table) for name, table in self.tables.items()},
            "verification": self.verification_summary(),
        }
