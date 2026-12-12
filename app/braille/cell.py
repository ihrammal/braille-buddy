"""The Braille cell: the atom of the whole application.

A :class:`BrailleCell` is an immutable value object.  It can be built from dot
numbers, from a Braille Patterns character, or from a textual description such
as ``"125"``.  It converts back to any of those forms, compares against another
cell, and explains the difference between two cells - which is what the error
correction exercise type needs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Iterable

from app.braille.patterns import (
    DOTTED_CIRCLE,
    STANDARD_DOTS,
    dots_to_display,
    dots_to_unicode,
    is_braille_char,
    normalise_dots,
    unicode_to_dots,
)
from app.utils.errors import BrailleBuddyError
from app.utils.text import join_dots, parse_dots

__all__ = ["BrailleCell", "CellDifference", "BLANK_CELL"]

#: Canonical name of the empty cell, used in screen-reader announcements.
BLANK_CELL_NAME: Final = "blank"


@dataclass(frozen=True, slots=True)
class CellDifference:
    """Symmetric difference between two cells.

    ``missing`` are the dots present in the reference but not in the learner's
    cell; ``extra`` are the dots the learner added.
    """

    reference: tuple[int, ...]
    learner: tuple[int, ...]
    missing: tuple[int, ...]
    extra: tuple[int, ...]

    @property
    def is_empty(self) -> bool:
        """``True`` when the two cells are identical."""
        return not self.missing and not self.extra

    def describe(self, translator: Any = None) -> str:
        """Return a screen-reader friendly description of the difference."""
        if translator is None:
            parts = []
            if self.missing:
                parts.append(f"missing {join_dots(self.missing)}")
            if self.extra:
                parts.append(f"extra {join_dots(self.extra)}")
            return "identical" if not parts else ", ".join(parts)
        if self.is_empty:
            return translator("feedback.identical")
        parts = []
        if self.missing:
            parts.append(translator("feedback.missingDots", dots=join_dots(self.missing)))
        if self.extra:
            parts.append(translator("feedback.extraDots", dots=join_dots(self.extra)))
        return " ".join(parts)


@dataclass(frozen=True, slots=True, order=True)
class BrailleCell:
    """An immutable Braille cell.

    Attributes:
        dots: Sorted, validated dot numbers.
        allow_extended: Whether dots 7/8 are legal for this cell.  Stored on the
            cell so an eight-dot comparison is a property of the data, not of a
            global switch.

    Example:
        >>> BrailleCell.from_dots(1, 2, 4).unicode
        '\u2807'
        >>> BrailleCell.from_dots(1, 2, 4).as_dict()
        {'dots': [1, 2, 4], 'unicode': '\u2807', 'display': '1-2-4'}
    """

    dots: tuple[int, ...] = ()
    allow_extended: bool = False

    # ------------------------------------------------------------------ build
    def __init__(self, dots: Iterable[int] = (), *, allow_extended: bool = False) -> None:
        object.__setattr__(self, "dots", normalise_dots(dots, allow_extended=allow_extended))
        object.__setattr__(self, "allow_extended", allow_extended)

    @classmethod
    def blank(cls, *, allow_extended: bool = False) -> "BrailleCell":
        """Return the empty cell."""
        return cls((), allow_extended=allow_extended)

    @classmethod
    def from_dots(cls, *dots: int, allow_extended: bool = False) -> "BrailleCell":
        """Return a cell built from dot numbers."""
        return cls(dots, allow_extended=allow_extended)

    @classmethod
    def from_bitmask(cls, mask: int, *, allow_extended: bool = False) -> "BrailleCell":
        """Return a cell built from a Unicode bitmask."""
        return cls(unicode_to_dots(chr(0x2800 + int(mask)), allow_extended=allow_extended))

    @classmethod
    def from_unicode(cls, char: str, *, allow_extended: bool = False) -> "BrailleCell":
        """Return a cell built from one Braille Patterns character.

        ``allow_extended`` is forwarded to the constructor.  It used to be
        applied only while reading the dots, so an eight-dot character raised
        "Invalid dot number: 7" even though the caller had opted in.
        """
        if not is_braille_char(char):
            raise BrailleBuddyError(
                f"Not a single Braille character: {char!r}",
                message_key="error.notBraille",
            )
        return cls(unicode_to_dots(char, allow_extended=allow_extended), allow_extended=allow_extended)

    @classmethod
    def parse(cls, text: str, *, allow_extended: bool = False) -> "BrailleCell":
        """Parse ``"125"``, ``"1-2-5"``, a Braille character, or a combination.

        Raises:
            BrailleBuddyError: when *text* cannot be read as dots.
        """
        text = text.strip()
        if not text:
            return cls((), allow_extended=allow_extended)
        if all(is_braille_char(ch) for ch in text):
            dots: list[int] = []
            for ch in text:
                dots.extend(unicode_to_dots(ch, allow_extended=allow_extended))
            return cls(dots, allow_extended=allow_extended)
        return cls(parse_dots(text), allow_extended=allow_extended)

    # ------------------------------------------------------------------ views
    @property
    def unicode(self) -> str:
        """Braille Patterns character (U+2800 + bitmask)."""
        return dots_to_unicode(self.dots, allow_extended=self.allow_extended)

    @property
    def display(self) -> str:
        """Dot numbers as ``1-2-4``."""
        return dots_to_display(self.dots)

    @property
    def bitmask(self) -> int:
        """Integer bitmask, handy for set operations and database storage."""
        mask = 0
        for dot in self.dots:
            mask |= 1 << (dot - 1)
        return mask

    @property
    def is_blank(self) -> bool:
        """``True`` when no dot is raised."""
        return not self.dots

    @property
    def dot_count(self) -> int:
        """Number of raised dots."""
        return len(self.dots)

    def as_dict(self) -> dict[str, Any]:
        """Serialise to the plain dictionary used by JSON and the database."""
        return {"dots": list(self.dots), "unicode": self.unicode, "display": self.display}

    @classmethod
    def from_dict(cls, payload: dict[str, Any], *, allow_extended: bool = False) -> "BrailleCell":
        """Rebuild a cell from :meth:`as_dict` output."""
        if "dots" in payload:
            return cls(payload["dots"], allow_extended=allow_extended)
        if "unicode" in payload:
            return cls.from_unicode(payload["unicode"], allow_extended=allow_extended)
        raise BrailleBuddyError("Cell payload has neither 'dots' nor 'unicode'", message_key="error.invalidCell")

    # ------------------------------------------------------------------ logic
    def contains(self, dot: int) -> bool:
        """Whether *dot* is raised."""
        return int(dot) in self.dots

    def union(self, other: "BrailleCell") -> "BrailleCell":
        """Return a cell with the dots of both cells."""
        return BrailleCell(self.dots + other.dots, allow_extended=self.allow_extended or other.allow_extended)

    def intersection(self, other: "BrailleCell") -> "BrailleCell":
        """Return a cell with only the dots common to both."""
        return BrailleCell(
            sorted(set(self.dots) & set(other.dots)), allow_extended=self.allow_extended or other.allow_extended
        )

    def difference(self, other: "BrailleCell") -> "BrailleCell":
        """Return a cell with the dots of this cell that *other* does not have."""
        return BrailleCell(
            sorted(set(self.dots) - set(other.dots)), allow_extended=self.allow_extended or other.allow_extended
        )

    def matches(self, other: "BrailleCell | str | Iterable[int]") -> bool:
        """Compare against another cell, a Braille string, or a dot iterable."""
        return self == coerce_cell(other)

    def compare(self, other: "BrailleCell | str | Iterable[int]") -> CellDifference:
        """Return a :class:`CellDifference` describing the mismatch."""
        target = coerce_cell(other)
        ref, mine = set(target.dots), set(self.dots)
        return CellDifference(
            reference=target.dots,
            learner=self.dots,
            missing=tuple(sorted(ref - mine)),
            extra=tuple(sorted(mine - ref)),
        )

    def matches_pattern(self, pattern: str) -> bool:
        """Match against a query such as ``"125"``, ``"1-2-5"`` or ``"dots 1 2 5"``."""
        return self == BrailleCell.parse(pattern, allow_extended=self.allow_extended)

    def as_speech_pattern(self) -> str:
        """Return a pattern description suitable for speech.

        Example: ``"dots 1 2 4"`` rather than ``"1-2-4"``, because screen
        readers read hyphens inconsistently.
        """
        if self.is_blank:
            return "blank"
        return "dots " + " ".join(str(d) for d in self.dots)

    def to_text(self) -> str:
        """Textual form used in reference rows: ``"1-2-4"`` or the blank marker."""
        return self.display if not self.is_blank else BLANK_CELL_NAME

    # ------------------------------------------------------------------ misc
    def __str__(self) -> str:  # pragma: no cover - debugging helper
        return f"BrailleCell({self.display})"

    def __bool__(self) -> bool:
        return not self.is_blank


BLANK_CELL: Final = BrailleCell.blank()


def coerce_cell(value: "BrailleCell | str | Iterable[int] | None") -> BrailleCell:
    """Convert *value* into a :class:`BrailleCell` without raising on ``None``."""
    if value is None:
        return BLANK_CELL
    if isinstance(value, BrailleCell):
        return value
    if isinstance(value, str):
        return BrailleCell.parse(value)
    return BrailleCell(value)


def default_dots() -> tuple[int, ...]:
    """The six standard dots (re-exported for convenience in the UI layer)."""
    return STANDARD_DOTS


def text_space_placeholder() -> str:
    """The U+2809 character used to show a blank cell inside running text."""
    return DOTTED_CIRCLE
