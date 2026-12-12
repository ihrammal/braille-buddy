"""Dot-pattern primitives for the Braille cell.

Everything in this module is pure, Qt-free and unit tested.  It handles the
six-dot cell that is used today and reserves bits 7-8 so an eight-dot
(computer-braille) cell can be enabled later without changing call sites.
"""

from __future__ import annotations

from typing import Final, Iterable, Sequence

from app.utils.errors import BrailleBuddyError
from app.utils.logging_setup import get_logger

__all__ = [
    "BRAILLE_PATTERN_START",
    "STANDARD_DOTS",
    "EXTENDED_DOTS",
    "DOTTED_CIRCLE",
    "to_bitmask",
    "from_bitmask",
    "normalise_dots",
    "dots_to_unicode",
    "unicode_to_dots",
    "dots_to_display",
    "cells_to_unicode",
    "unicode_to_cells",
    "is_braille_char",
    "split_braille_text",
    "dot_position",
]

_LOG = get_logger("braille.patterns")

#: First code point of the Braille Patterns block (U+2800..U+28FF).
BRAILLE_PATTERN_START: Final = 0x2800

#: Dots of the classic six-dot cell.
STANDARD_DOTS: Final[tuple[int, ...]] = (1, 2, 3, 4, 5, 6)

#: Optional eighth dot, used by computer braille and tactile graphics.
EXTENDED_DOTS: Final[tuple[int, ...]] = (7, 8)

#: Bit position of each dot inside a cell bitmask.
_BIT_OF_DOT: Final[dict[int, int]] = {dot: dot - 1 for dot in (*STANDARD_DOTS, *EXTENDED_DOTS)}

#: U+2809, the "dot 3" placeholder used to draw a blank cell in running text.
DOTTED_CIRCLE: Final = "\u2809"


def _check_dots(dots: Iterable[int], *, allow_extended: bool) -> tuple[int, ...]:
    allowed = set(STANDARD_DOTS) | set(EXTENDED_DOTS) if allow_extended else set(STANDARD_DOTS)
    seen: set[int] = set()
    for dot in dots:
        number = int(dot)
        if number not in allowed:
            raise BrailleBuddyError(
                f"Invalid dot number: {dot}",
                message_key="error.invalidDot",
            )
        seen.add(number)
    return tuple(sorted(seen))


def normalise_dots(dots: Iterable[int], *, allow_extended: bool = False) -> tuple[int, ...]:
    """Return dots sorted, de-duplicated and validated.

    Args:
        dots: Any iterable of dot numbers.
        allow_extended: When ``True`` dots 7 and 8 are accepted.

    Raises:
        BrailleBuddyError: if a dot number is outside the permitted range.
    """
    return _check_dots(dots, allow_extended=allow_extended)


def to_bitmask(dots: Sequence[int], *, allow_extended: bool = False) -> int:
    """Convert dot numbers to the 8-bit mask used by the Unicode block."""
    mask = 0
    for dot in _check_dots(dots, allow_extended=allow_extended):
        mask |= 1 << _BIT_OF_DOT[dot]
    return mask


def from_bitmask(mask: int, *, allow_extended: bool = False) -> tuple[int, ...]:
    """Convert a Unicode-derived bitmask back to dot numbers."""
    allowed = set(STANDARD_DOTS) | set(EXTENDED_DOTS) if allow_extended else set(STANDARD_DOTS)
    return tuple(
        dot for dot in (*STANDARD_DOTS, *EXTENDED_DOTS) if (mask >> _BIT_OF_DOT[dot]) & 1 and dot in allowed
    )


def dots_to_unicode(dots: Sequence[int], *, allow_extended: bool = False) -> str:
    """Return the Braille Patterns character for *dots*."""
    return chr(BRAILLE_PATTERN_START + to_bitmask(dots, allow_extended=allow_extended))


def unicode_to_dots(char: str, *, allow_extended: bool = False) -> tuple[int, ...]:
    """Return the dot numbers encoded by a Braille Patterns *char*."""
    if not is_braille_char(char):
        raise BrailleBuddyError(
            f"Not a Braille character: {char!r}",
            message_key="error.notBraille",
        )
    return from_bitmask(ord(char) - BRAILLE_PATTERN_START, allow_extended=allow_extended)


def dots_to_display(dots: Sequence[int]) -> str:
    """Render dots in the conventional spoken/typed form ``1-2-5``."""
    if not dots:
        return "-"
    return "-".join(str(d) for d in dots)


def is_braille_char(char: str) -> bool:
    """Return ``True`` when *char* is a single Braille Patterns character."""
    return len(char) == 1 and BRAILLE_PATTERN_START <= ord(char) <= BRAILLE_PATTERN_START + 0xFF


def split_braille_text(text: str) -> list[str]:
    """Split a Braille string into individual cell characters, ignoring other text."""
    return [char for char in text if is_braille_char(char)]


def cells_to_unicode(cells: Iterable[object]) -> str:
    """Join cells/cell-strings/dot-tuples into a single Braille string."""
    out: list[str] = []
    for cell in cells:
        if isinstance(cell, str):
            out.extend(split_braille_text(cell))
        elif isinstance(cell, int):
            out.append(dots_to_unicode((cell,)))
        else:
            out.append(dots_to_unicode(tuple(cell)))  # type: ignore[arg-type]
    return "".join(out)


def unicode_to_cells(text: str) -> list[tuple[int, ...]]:
    """Return one dot tuple per Braille character found in *text*."""
    return [unicode_to_dots(char) for char in split_braille_text(text)]


def dot_position(dot: int) -> tuple[int, int]:
    """Return the ``(column, row)`` of *dot* in a standard six-dot cell.

    Columns are 0-1, rows are 0-2.  Dots 7 and 8 (computer braille) occupy a
    third column, which the visual renderer uses directly.
    """
    if dot in (1, 2, 3):
        return 0, dot - 1
    if dot in (4, 5, 6):
        return 1, dot - 4
    if dot in (7, 8):
        return 2, dot - 7
    raise BrailleBuddyError(f"Invalid dot number: {dot}", message_key="error.invalidDot")
