"""Application-wide, non-content configuration.

Anything that describes *teaching material* (symbols, contractions, lessons)
lives in the ``standards/`` and ``content/`` trees, never here.  This module
only holds product-level constants and factory defaults.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Final

from app import APP_ID, APP_NAME, __version__

__all__ = [
    "AppConfig",
    "get_config",
    "DEFAULT_DOT_KEYS",
    "LEARNING_CATEGORIES",
    "ALL_TRACKS",
]

#: Factory default for six-key chorded input (the classic Perkins/brailler
#: layout).  Users can rebind every key from Settings.
DEFAULT_DOT_KEYS: Final[dict[int, str]] = {
    1: "F",
    2: "D",
    3: "S",
    4: "J",
    5: "K",
    6: "L",
}

#: The curriculum axes, in presentation order.  ``grade`` values are free-form
#: strings so that future standards can add levels such as ``grade3``.
#: ``foundational`` leads because it is the pre-code track: the cell, the dot
#: numbering and the mechanics of reading and writing, taught without touching
#: a language's mapping.  ``reference`` is not a lesson track at all; it is the
#: standing entry for the standards reference screen.
LEARNING_CATEGORIES: Final[tuple[str, ...]] = (
    "foundational",
    "grade1",
    "grade2",
    "math",
    "science",
    "reference",
)

#: Every progress track the database knows about.  The database is created from
#: this tuple, which keeps reporting stable even if content is edited.
ALL_TRACKS: Final[tuple[tuple[str, str], ...]] = tuple(
    (language, category) for language in ("ar", "en") for category in LEARNING_CATEGORIES
)


@dataclass(frozen=True)
class AppConfig:
    """Immutable product configuration."""

    app_name: str = APP_NAME
    app_id: str = APP_ID
    version: str = __version__
    vendor: str = "BrailleBuddy"
    default_ui_language: str = "en"
    default_learning_language: str = "en"
    default_category: str = "grade1"
    dot_keys: dict[int, str] = field(default_factory=lambda: dict(DEFAULT_DOT_KEYS))
    base_font_point_size: int = 12

    def track_id(self, language: str, category: str) -> str:
        """Return the canonical progress-track identifier."""
        return f"{language}:{category}"

    def all_track_ids(self) -> list[str]:
        """Return every track identifier in reporting order."""
        return [self.track_id(lang, cat) for lang, cat in ALL_TRACKS]


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    """Return the process-wide :class:`AppConfig`."""
    return AppConfig()
