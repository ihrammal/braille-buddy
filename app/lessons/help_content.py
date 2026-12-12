"""Help content, loaded from ``content/help``.

The help text is content, not code, so it lives in JSON beside the lessons
rather than as string literals in a screen.  That keeps the two translation
sets in step: a screen translated through :mod:`app.config.i18n` is switched by
changing one setting, and the longer help prose is switched by reading the
other file.

Each language has one file named after its code.  A language with no file falls
back to the base language, and a missing base file is reported rather than
raising, because a missing help file must not stop the application starting.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from app.utils.errors import ContentError
from app.utils.logging_setup import get_logger

__all__ = ["HelpSection", "HelpShortcut", "HelpDocument", "HelpLibrary", "get_help_library"]

_LOG = get_logger("content.help")

#: Used when the requested language has no help file of its own.
FALLBACK_LANGUAGE = "en"


@dataclass(frozen=True, slots=True)
class HelpSection:
    """One titled group of help paragraphs."""

    id: str
    heading: str
    paragraphs: tuple[str, ...] = ()

    @classmethod
    def from_json(cls, payload: dict[str, Any], *, source: str = "") -> "HelpSection":
        if not isinstance(payload, dict):
            raise ContentError(
                f"A help section in {source} is not an object",
                message_key="error.badHelp",
                detail=source,
            )
        section_id = str(payload.get("id", "")).strip()
        heading = str(payload.get("heading", "")).strip()
        if not section_id or not heading:
            raise ContentError(
                f"A help section in {source} has no id or heading",
                message_key="error.badHelp",
                detail=source,
            )
        body = payload.get("body", [])
        if isinstance(body, str):
            body = [body]
        if not isinstance(body, list):
            raise ContentError(
                f"The body of help section {section_id!r} is not a list of paragraphs",
                message_key="error.badHelp",
                detail=source,
            )
        return cls(
            id=section_id,
            heading=heading,
            paragraphs=tuple(str(paragraph) for paragraph in body),
        )


@dataclass(frozen=True, slots=True)
class HelpShortcut:
    """A key combination and what it does."""

    keys: str
    action: str
    #: The heading the shortcut is listed under, such as "Lessons".
    group: str = ""

    @classmethod
    def from_json(cls, payload: dict[str, Any], *, source: str = "") -> "HelpShortcut":
        if not isinstance(payload, dict):
            raise ContentError(
                f"A shortcut in {source} is not an object",
                message_key="error.badHelp",
                detail=source,
            )
        keys = str(payload.get("keys", "")).strip()
        action = str(payload.get("action", "")).strip()
        if not keys or not action:
            raise ContentError(
                f"A shortcut in {source} has no keys or no action",
                message_key="error.badHelp",
                detail=source,
            )
        group = str(payload.get("group", "")).strip()
        return cls(keys=keys, action=action, group=group)


@dataclass(frozen=True, slots=True)
class HelpDocument:
    """The whole help file for one language."""

    language: str
    title: str = ""
    sections: tuple[HelpSection, ...] = ()
    shortcuts: tuple[HelpShortcut, ...] = ()
    #: Set when the requested language fell back to another one.
    fallback_from: str = field(default="")

    def __iter__(self) -> Iterator[HelpSection]:
        return iter(self.sections)

    def section(self, section_id: str) -> HelpSection | None:
        """The section with *section_id*, or ``None``."""
        for section in self.sections:
            if section.id == section_id:
                return section
        return None


class HelpLibrary:
    """Reads help files from a directory, one per language."""

    def __init__(self, help_dir: Path) -> None:
        self._dir = Path(help_dir)
        self._cache: dict[str, HelpDocument | None] = {}

    @property
    def directory(self) -> Path:
        return self._dir

    def available_languages(self) -> list[str]:
        """The languages that have a help file."""
        if not self._dir.is_dir():
            return []
        return sorted(path.stem for path in self._dir.glob("*.json"))

    def load(self, language: str) -> HelpDocument | None:
        """The help for *language*, falling back to :data:`FALLBACK_LANGUAGE`.

        Returns ``None`` when even the fallback is missing.  A missing help
        file is not fatal: the Help screen reports it and the rest of the
        application carries on.
        """
        cached = self._cache.get(language)
        if cached is not None:
            return cached
        for candidate, fallback_from in ((language, ""), (FALLBACK_LANGUAGE, language)):
            if not candidate:
                continue
            document = self._read(candidate, fallback_from)
            if document is not None:
                self._cache[language] = document
                return document
        _LOG.warning("No help file for %s in %s", language, self._dir)
        self._cache[language] = None
        return None

    def invalidate(self) -> None:
        """Forget the cached documents (used after content is edited)."""
        self._cache.clear()

    def _read(self, language: str, fallback_from: str) -> HelpDocument | None:
        path = self._dir / f"{language}.json"
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _LOG.warning("Could not read the help file %s: %s", path.name, exc)
            return None
        if not isinstance(payload, dict):
            _LOG.warning("The help file %s does not contain an object", path.name)
            return None

        sections = tuple(
            HelpSection.from_json(item, source=path.name) for item in payload.get("sections", [])
        )
        shortcuts = tuple(
            HelpShortcut.from_json(item, source=path.name) for item in payload.get("shortcuts", [])
        )
        if fallback_from:
            _LOG.info("No help in %s; showing %s instead", fallback_from, language)
        return HelpDocument(
            language=str(payload.get("language", language)) or language,
            title=str(payload.get("title", "")),
            sections=sections,
            shortcuts=shortcuts,
            fallback_from=fallback_from,
        )


_LIBRARY: HelpLibrary | None = None


def get_help_library() -> HelpLibrary:
    """The process-wide help library."""
    global _LIBRARY
    if _LIBRARY is None:
        from app.config.paths import get_paths

        _LIBRARY = HelpLibrary(get_paths().help_dir)
    return _LIBRARY
