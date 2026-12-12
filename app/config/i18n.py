"""Localisation.

All user-visible strings live in ``locales/<code>.json``.  Adding a new
interface language means dropping one more JSON file next to the others; no
Python change and no restart of the standards layer is required.

A locale file is a flat ``{key: "value"}`` mapping.  Values may contain
``{placeholder}`` fields.  Lookup falls back to English and then to the key
itself so a missing translation degrades to a visible, greppable marker
rather than an exception.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from app.utils.logging_setup import get_logger

__all__ = [
    "Translator",
    "get_translator",
    "set_translator",
    "available_languages",
    "RTL_LANGUAGES",
    "is_rtl",
    "FALLBACK_LANGUAGE",
]

_LOG = get_logger("config.i18n")

FALLBACK_LANGUAGE: Final = "en"
RTL_LANGUAGES: Final[frozenset[str]] = frozenset({"ar", "he", "fa", "ur"})
_FIELD = re.compile(r"\{(\w+)\}")


def is_rtl(language: str) -> bool:
    """Return ``True`` when *language* is written right-to-left."""
    return language.split("-")[0].lower() in RTL_LANGUAGES


@dataclass(frozen=True)
class Translator:
    """Immutable snapshot of one loaded locale.

    Create a new instance through :func:`get_translator` rather than mutating
    this one; the UI caches the string table to avoid per-widget I/O.
    """

    language: str
    _strings: dict[str, str]

    @classmethod
    def load(cls, path: Path, *, fallback_path: Path | None = None) -> "Translator":
        """Read a locale file, merging *fallback_path* underneath it.

        ``__language__`` in the file must be the language **code** (``"ar"``),
        not its display name: :attr:`is_rtl` and :meth:`choices` both work off
        it.  The name shown to the learner comes from ``language.name`` instead.
        """
        primary = _read_json(path)
        fallback = _read_json(fallback_path) if fallback_path and fallback_path.exists() else {}
        merged: dict[str, str] = dict(fallback)
        merged.update(primary)
        return cls(language=primary.get("__language__", path.stem), _strings=merged)

    def has(self, key: str) -> bool:
        """Return ``True`` when *key* is present in this locale."""
        return key in self._strings

    def tr(self, key: str, /, **fields: Any) -> str:
        """Translate *key*, formatting ``{placeholders}`` from *fields*."""
        template = self._strings.get(key)
        if template is None:
            if template is not None or key in self._strings:  # pragma: no cover - defensive
                template = key
            else:
                template = self._strings.get(key, f"[{key}]")
            return _safe_format(template, fields)
        return _safe_format(template, fields)

    # Convenience aliases used throughout the UI layer.
    def __call__(self, key: str, /, **fields: Any) -> str:  # noqa: D105
        return self.tr(key, **fields)

    def keys(self) -> list[str]:
        """Return every known key (used by the locale-completeness test)."""
        return sorted(self._strings)

    @property
    def is_rtl(self) -> bool:
        """Whether this locale needs a right-to-left layout."""
        return is_rtl(self.language)

    def choices(self) -> dict[str, str]:
        """Return ``{code: native name}`` for the language picker."""
        name = self._strings.get("language.name", self.language)
        return {self.language: name}


def _safe_format(template: str, fields: dict[str, Any]) -> str:
    if not fields:
        return template
    try:
        return template.format(**fields)
    except (KeyError, IndexError, ValueError):
        _LOG.warning("Locale placeholder mismatch while formatting %r", template)
        return _FIELD.sub(lambda m: str(fields.get(m.group(1), m.group(0))), template)


def _read_json(path: Path) -> dict[str, str]:
    if not path.exists():
        _LOG.warning("Locale file missing: %s", path)
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        _LOG.error("Locale file unreadable: %s (%s)", path, exc)
        return {}
    if not isinstance(data, dict):
        _LOG.error("Locale file must contain a JSON object: %s", path)
        return {}
    return {str(k): str(v) for k, v in data.items()}


class _TranslatorProxy:
    """Process-wide indirection so widgets can call ``tr(...)`` directly."""

    def __init__(self) -> None:
        self._translator = Translator(language=FALLBACK_LANGUAGE, _strings={})

    def install(self, translator: Translator) -> None:
        self._translator = translator

    def __call__(self, key: str, /, **fields: Any) -> str:
        return self._translator.tr(key, **fields)

    def __getattr__(self, item: str) -> Any:
        return getattr(self._translator, item)


_PROXY = _TranslatorProxy()


def get_translator() -> Translator:
    """Return the currently installed :class:`Translator`."""
    return _PROXY._translator


def set_translator(language: str) -> Translator:
    """Load and install the locale for *language*.

    Unknown languages silently fall back to :data:`FALLBACK_LANGUAGE`.
    """
    code = language if language in available_languages() else FALLBACK_LANGUAGE
    if code == FALLBACK_LANGUAGE:
        translator = _load_locale(FALLBACK_LANGUAGE)
    else:
        translator = _load_locale(code)
    _PROXY.install(translator)
    _LOG.info("Interface language set to %s", translator.language)
    return translator


@lru_cache(maxsize=16)
def _load_locale(code: str) -> Translator:
    from app.config.paths import get_paths

    base = get_paths().locales_dir
    return Translator.load(base / f"{code}.json", fallback_path=base / f"{FALLBACK_LANGUAGE}.json")


def available_languages(locales_dir: Path | None = None) -> list[str]:
    """Return the sorted list of interface languages that ship with the app."""
    from app.config.paths import get_paths

    base = locales_dir or get_paths().locales_dir
    if not base.exists():
        return [FALLBACK_LANGUAGE]
    codes = sorted(p.stem for p in base.glob("*.json"))
    return codes or [FALLBACK_LANGUAGE]
