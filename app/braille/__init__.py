"""Braille engine: cells, dot patterns and translation.

>>> from app.braille import BrailleCell
>>> BrailleCell.from_dots(1, 2, 4).unicode
'\u2807'
"""

from __future__ import annotations

from .cell import BLANK_CELL, BrailleCell, CellDifference, coerce_cell
from .engine import BrailleEngine, ConversionResult, DecodedText, engine_for
from .patterns import (
    BRAILLE_PATTERN_START,
    STANDARD_DOTS,
    cells_to_unicode,
    dots_to_display,
    dots_to_unicode,
    is_braille_char,
    normalise_dots,
    split_braille_text,
    to_bitmask,
    unicode_to_dots,
)

__all__ = [
    "BLANK_CELL",
    "BrailleCell",
    "CellDifference",
    "coerce_cell",
    "BrailleEngine",
    "ConversionResult",
    "DecodedText",
    "engine_for",
    "BRAILLE_PATTERN_START",
    "STANDARD_DOTS",
    "cells_to_unicode",
    "dots_to_display",
    "dots_to_unicode",
    "is_braille_char",
    "normalise_dots",
    "split_braille_text",
    "to_bitmask",
    "unicode_to_dots",
]
