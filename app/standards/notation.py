"""Specialized notation: the context in which a symbol is being read.

A Braille cell does not have one meaning.  ``⠼`` in running text is a maths
sign; inside a unit expression it may be part of a chemical formula, and
inside a passage of computer notation it is something else again.  Teaching a
mapping without saying which frame it belongs to is how a correct-looking
table produces wrong Braille.

:class:`NotationKind` names those frames explicitly:

``TEXT``
    Literary text.  Capitalisation, emphasis, punctuation and the numeric
    indicator all apply.
``MATH``
    Mathematical notation: signs, relations, operators, fractions, roots.
``SCIENCE``
    Scientific notation: units, Greek letters, chemical formulae and symbols.
``COMPUTER``
    Computer notation.  Present in UEB only; Arabic Braille 2002 has no
    equivalent table, which the translator reports as unsupported rather than
    guessing at one.

:attr:`NotationKind.uses_grade2_indicators` and
:attr:`NotationKind.requires_space_handling` are the two behavioural
differences that matter to a translator, and they are data here so a new
frame does not need code.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final, Mapping

from app.utils.errors import StandardsDataError

__all__ = [
    "NotationKind",
    "NotationProfile",
    "NOTATION_PROFILES",
    "table_for_notation",
    "notation_for_table",
]


class NotationKind(str, Enum):
    """The frame a symbol is being read in."""

    TEXT = "text"
    MATH = "math"
    SCIENCE = "science"
    COMPUTER = "computer"

    @classmethod
    def parse(cls, value: str, *, default: "NotationKind | None" = None) -> "NotationKind":
        """Read a notation name, falling back to *default* (or ``TEXT``)."""
        text = str(value).strip().casefold()
        for kind in cls:
            if kind.value == text:
                return kind
        return default if default is not None else cls.TEXT

    @property
    def tables(self) -> tuple[str, ...]:
        """Standards tables that may contribute symbols in this frame."""
        return NOTATION_PROFILES[self].tables


@dataclass(frozen=True, slots=True)
class NotationProfile:
    """Behavioural facts about one notation frame."""

    kind: NotationKind
    #: Standards tables consulted, in lookup order.
    tables: tuple[str, ...]
    #: Whether Grade 2 indicators may appear in this frame.
    uses_grade2_indicators: bool
    #: Whether Braille has a meaningful space representation here, and so
    #: whether the translator must handle word boundaries explicitly.
    requires_space_handling: bool
    #: Whether the numeric indicator applies in this frame.
    uses_numeric_indicator: bool
    description: str = ""

    def describe(self) -> dict[str, object]:
        """Machine-readable form."""
        return {
            "kind": self.kind.value,
            "tables": list(self.tables),
            "uses_grade2_indicators": self.uses_grade2_indicators,
            "requires_space_handling": self.requires_space_handling,
            "uses_numeric_indicator": self.uses_numeric_indicator,
            "description": self.description,
        }


_CORE = ("letters", "numbers", "punctuation", "indicators")

NOTATION_PROFILES: Final[Mapping[NotationKind, NotationProfile]] = {
    NotationKind.TEXT: NotationProfile(
        kind=NotationKind.TEXT,
        tables=(*_CORE, "grade2"),
        uses_grade2_indicators=True,
        requires_space_handling=True,
        uses_numeric_indicator=True,
        description="Literary text with capitalisation, emphasis and numbers.",
    ),
    NotationKind.MATH: NotationProfile(
        kind=NotationKind.MATH,
        tables=("math", "indicators", "punctuation"),
        uses_grade2_indicators=False,
        requires_space_handling=False,
        uses_numeric_indicator=False,
        description="Mathematical notation; no contractions and no word spacing.",
    ),
    NotationKind.SCIENCE: NotationProfile(
        kind=NotationKind.SCIENCE,
        tables=("science", "numbers", "indicators", "punctuation"),
        uses_grade2_indicators=False,
        requires_space_handling=False,
        uses_numeric_indicator=True,
        description="Scientific notation: units, Greek letters, chemical formulae.",
    ),
    NotationKind.COMPUTER: NotationProfile(
        kind=NotationKind.COMPUTER,
        tables=("computer", "letters", "numbers", "punctuation"),
        uses_grade2_indicators=False,
        requires_space_handling=False,
        uses_numeric_indicator=True,
        description=(
            "Computer notation. UEB only; no Arabic Braille 2002 equivalent table "
            "exists, so this frame is unsupported for Arabic."
        ),
    ),
}


#: Which table a notation frame reads for a given category name.
_TABLE_TO_NOTATION: Final[Mapping[str, NotationKind]] = {
    "math": NotationKind.MATH,
    "science": NotationKind.SCIENCE,
    "computer": NotationKind.COMPUTER,
    "contractions": NotationKind.TEXT,
    "abbreviations": NotationKind.TEXT,
    "letters": NotationKind.TEXT,
    "numbers": NotationKind.TEXT,
    "punctuation": NotationKind.TEXT,
    "indicators": NotationKind.TEXT,
}


def table_for_notation(kind: NotationKind) -> tuple[str, ...]:
    """Standards tables consulted for *kind*, in lookup order."""
    return NOTATION_PROFILES[kind].tables


def notation_for_table(table: str) -> NotationKind:
    """The notation frame a standards table belongs to."""
    try:
        return _TABLE_TO_NOTATION[str(table).strip().casefold()]
    except KeyError as exc:
        raise StandardsDataError(
            f"Unknown standards table {table!r}",
            message_key="error.missingTable",
            detail=f"known={sorted(_TABLE_TO_NOTATION)}",
        ) from exc
