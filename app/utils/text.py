"""Text helpers shared by the Braille, lesson and UI layers.

These functions are deliberately free of Qt and of global state so that they
can be unit tested in isolation.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Iterator

__all__ = [
    "ARABIC_RANGE",
    "is_arabic_char",
    "contains_arabic",
    "detect_script",
    "normalise_text",
    "split_words",
    "strip_diacritics",
    "join_dots",
    "parse_dots",
    "title_case_words",
]

ARABIC_RANGE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_WORD_SPLIT = re.compile(r"(\s+)")

_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")


def is_arabic_char(ch: str) -> bool:
    """Return ``True`` when *ch* is a character of the Arabic script."""
    return bool(ARABIC_RANGE.match(ch))


def contains_arabic(text: str) -> bool:
    """Return ``True`` when *text* contains at least one Arabic character."""
    return bool(ARABIC_RANGE.search(text))


def detect_script(text: str) -> str:
    """Return ``"ar"`` for Arabic text, ``"en"`` otherwise (never raises)."""
    return "ar" if contains_arabic(text) else "en"


def normalise_text(text: str) -> str:
    """Normalise line endings and collapse runs of whitespace."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t\u00a0]+", " ", text)


def split_words(text: str) -> list[str]:
    """Split *text* into word tokens.

    Punctuation is kept attached to the token so that contraction rules can
    still see it; whitespace tokens are discarded.
    """
    return [token for token in _WORD_SPLIT.split(normalise_text(text)) if token and not token.isspace()]


def strip_diacritics(text: str) -> str:
    """Remove Arabic combining marks (harakat) and tatweel."""
    return _DIACRITICS.sub("", text)


def join_dots(dots: Iterable[int]) -> str:
    """Render dots as the conventional ``1-2-5`` form."""
    return "-".join(str(d) for d in dots)


def parse_dots(text: str) -> tuple[int, ...]:
    """Parse ``"125"``, ``"1-2-5"``, ``"1 2 5"`` or ``"1,2,5"`` into dots.

    A run of adjacent digits is split into individual dots, so the compact
    ``"125"`` form documented on :class:`~app.braille.cell.BrailleCell.parse`
    really works instead of being read as the single invalid dot ``125``.

    Raises:
        ValueError: if a non-numeric or out-of-range token is present.
    """
    cleaned = text.replace("-", " ").replace(",", " ").replace("\u00b7", " ")
    dots: list[int] = []
    for token in cleaned.split():
        if not token.isdigit():
            raise ValueError(f"not a dot number: {token!r}")
        if len(token) > 1:
            dots.extend(int(char) for char in token)
        else:
            dots.append(int(token))
    return tuple(dots)


def title_case_words(text: str) -> str:
    """Capitalise the first alphabetic character of every whitespace-delimited word."""
    out: list[str] = []
    for word in text.split(" "):
        if not word:
            out.append(word)
            continue
        stripped = word.lstrip("\"'([{\u00ab")
        lead = word[: len(word) - len(stripped)]
        out.append(lead + unicodedata.normalize("NFC", stripped[:1]).upper() + stripped[1:])
    return " ".join(out)


def iter_nonempty(items: Iterable[str]) -> Iterator[str]:
    """Yield only non-empty, stripped strings from *items*."""
    for item in items:
        cleaned = item.strip()
        if cleaned:
            yield cleaned
