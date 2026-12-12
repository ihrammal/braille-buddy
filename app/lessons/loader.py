"""Content loading.

Lessons are read on demand:

* :class:`ContentIndex` scans the tree once and keeps only metadata, so start-up
  cost does not grow with the size of the curriculum;
* :meth:`ContentIndex.load` parses and validates a single file;
* results are cached per path and invalidated by mtime, so a teacher can edit
  a lesson and see the change after re-entering the screen.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from app.lessons.models import (
    CATEGORIES,
    Lesson,
    LessonExample,
    LessonIndexEntry,
    LessonSection,
    content_hash,
    parse_curriculum_class,
)
from app.standards.policy import ReleaseClass
from app.lessons.validate import validate_lesson
from app.utils.errors import ContentError, ContentValidationError
from app.utils.logging_setup import get_logger

__all__ = ["ContentIndex", "ContentLibrary", "ContentCache"]

_LOG = get_logger("lessons.loader")

#: Folders under ``content/`` that hold their own kind of JSON.  They are read
#: by their own loaders and are not lessons, so the content index skips them.
_NON_LESSON_DIRS = frozenset({"schema", "help"})


@dataclass(slots=True)
class ContentCache:
    """A tiny mtime-aware cache of parsed lessons."""

    _entries: dict[Path, tuple[float, Lesson]] = field(default_factory=dict)

    def get(self, path: Path) -> Lesson | None:
        """Return the cached lesson when the file has not changed."""
        cached = self._entries.get(path)
        if cached is None:
            return None
        stamp, lesson = cached
        try:
            if path.stat().st_mtime == stamp:
                return lesson
        except OSError:  # pragma: no cover - file removed mid-run
            return None
        self._entries.pop(path, None)
        return None

    def put(self, path: Path, lesson: Lesson) -> None:
        """Store a parsed lesson."""
        try:
            stamp = path.stat().st_mtime
        except OSError:  # pragma: no cover
            return
        self._entries[path] = (stamp, lesson)

    def clear(self) -> None:
        """Forget every cached lesson."""
        self._entries.clear()


class ContentIndex:
    """Scans ``content/`` and exposes lesson metadata without loading bodies."""

    def __init__(self, content_dir: Path) -> None:
        self._root = Path(content_dir)
        self._entries: dict[str, LessonIndexEntry] = {}
        self._problems: dict[str, list[str]] = {}
        self._cache = ContentCache()
        self._scanned = False

    # ------------------------------------------------------------------ scan
    @property
    def root(self) -> Path:
        """The content directory this index reads."""
        return self._root

    def scan(self, *, force: bool = False) -> None:
        """Walk the content tree and record one index entry per lesson file."""
        if self._scanned and not force:
            return
        self._entries.clear()
        self._problems.clear()
        if not self._root.exists():
            _LOG.warning("Content directory not found: %s", self._root)
            self._scanned = True
            return
        for path in sorted(self._root.rglob("*.json")):
            if self._is_not_a_lesson(path):
                continue
            payload = self._read(path)
            if payload is None:
                continue
            problems = validate_lesson(payload, source=self._relative(path))
            if problems:
                self._problems[str(path)] = problems
                _LOG.error("Invalid content file %s: %s", self._relative(path), "; ".join(problems))
                continue
            try:
                entry = LessonIndexEntry.from_json(payload, source=self._relative(path))
            except (KeyError, TypeError, ValueError) as exc:
                self._problems[str(path)] = [f"could not build an index entry: {exc}"]
                continue
            self._entries[entry.lesson_id] = entry
        self._scanned = True
        _LOG.info("Indexed %d lessons from %s", len(self._entries), self._root)

    def _is_not_a_lesson(self, path: Path) -> bool:
        """Whether *path* holds something other than a lesson.

        ``content/`` is a home for several kinds of file, and they do not all
        share the lesson schema.  The schemas under ``schema/`` and the help
        prose under ``help/`` are both valid JSON objects that are not lessons,
        so scanning them would report them as broken content every start-up.
        Anything hidden, and anything with a recognised non-lesson folder in its
        path, is skipped.
        """
        if path.name.startswith("."):
            return True
        try:
            parts = path.relative_to(self._root).parts[:-1]
        except ValueError:  # pragma: no cover - defensive
            return False
        return any(part in _NON_LESSON_DIRS for part in parts)

    def _relative(self, path: Path) -> str:
        try:
            return str(path.relative_to(self._root.parent))
        except ValueError:  # pragma: no cover - defensive
            return path.name

    def _read(self, path: Path) -> dict[str, Any] | None:
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except json.JSONDecodeError as exc:
            _LOG.error("Content file is not valid JSON: %s (%s)", path, exc)
            self._problems[str(path)] = [f"invalid JSON at line {exc.lineno}: {exc.msg}"]
            return None
        except OSError as exc:
            _LOG.error("Content file unreadable: %s (%s)", path, exc)
            self._problems[str(path)] = [f"could not be read: {exc}"]
            return None
        return payload if isinstance(payload, dict) else None

    # ------------------------------------------------------------------ read
    def entries(self, language: str | None = None, category: str | None = None) -> list[LessonIndexEntry]:
        """Index entries, optionally filtered, in teaching order."""
        self.scan()
        items: Iterator[LessonIndexEntry] = iter(self._entries.values())
        if language:
            items = (entry for entry in items if entry.language == language)
        if category:
            items = (entry for entry in items if entry.category == category)
        return sorted(items, key=lambda entry: (entry.ordinal, entry.lesson_id))

    def languages(self) -> list[str]:
        """Every language that has content."""
        self.scan()
        return sorted({entry.language for entry in self._entries.values()})

    def categories(self, language: str) -> list[str]:
        """Categories that have at least one lesson for *language*."""
        found = {entry.category for entry in self.entries(language)}
        ordered = [category for category in CATEGORIES if category in found]
        return ordered + sorted(found - set(CATEGORIES))

    def entry(self, lesson_id: str) -> LessonIndexEntry | None:
        """One index entry, or ``None``."""
        self.scan()
        return self._entries.get(lesson_id)

    def has(self, language: str, category: str) -> bool:
        """Whether a track contains at least one valid lesson."""
        return bool(self.entries(language, category))

    def problems(self) -> dict[str, list[str]]:
        """Validation problems keyed by absolute file path."""
        self.scan()
        return dict(self._problems)

    def lesson_count(self, language: str, category: str) -> int:
        """How many lessons a track contains."""
        return len(self.entries(language, category))

    def load(self, lesson_id: str) -> Lesson:
        """Load, validate and cache one lesson.

        Raises:
            ContentValidationError: when the file is missing or invalid.
        """
        self.scan()
        entry = self._entries.get(lesson_id)
        if entry is None:
            raise ContentValidationError(
                f"Lesson not found: {lesson_id}",
                message_key="error.lessonNotFound",
                detail=f"known={len(self._entries)} lessons",
            )
        path = self._root.parent / entry.source_path if entry.source_path else None
        if path is None or not path.exists():
            raise ContentValidationError(
                f"Lesson file is missing: {entry.source_path or lesson_id}",
                message_key="error.lessonFileMissing",
                detail=lesson_id,
            )
        cached = self._cache.get(path)
        if cached is not None:
            return cached
        payload = self._read(path)
        if payload is None:
            raise ContentValidationError(
                f"Lesson file could not be read: {path.name}",
                message_key="error.lessonFileMissing",
                detail=str(path),
            )
        problems = validate_lesson(payload, source=entry.source_path)
        if problems:
            raise ContentValidationError(
                "Lesson content is not valid",
                message_key="error.invalidLesson",
                source=entry.source_path,
                problems=problems,
            )
        lesson = _build_lesson(payload, path)
        self._cache.put(path, lesson)
        return lesson

    def invalidate(self) -> None:
        """Forget the scan and every cached lesson."""
        self._scanned = False
        self._cache.clear()


def _build_lesson(payload: dict[str, Any], path: Path) -> Lesson:
    """Turn a validated payload into a :class:`Lesson`."""
    try:
        sections = tuple(LessonSection.from_json(item) for item in payload.get("sections", []) or [])
        examples = tuple(LessonExample.from_json(item) for item in payload.get("examples", []) or [])
        exercises = tuple(dict(item) for item in payload.get("exercises", []) or [])
    except ContentValidationError:
        raise
    except (TypeError, ValueError) as exc:
        raise ContentValidationError(
            "Lesson content could not be parsed", message_key="error.invalidLesson", source=path.name
        ) from exc
    return Lesson(
        lesson_id=str(payload["id"]),
        language=str(payload["language"]),
        category=str(payload["category"]),
        level=str(payload.get("level", payload["category"])),
        title=str(payload.get("title", payload["id"])),
        objective=str(payload.get("objective", "")),
        introduction=str(payload.get("introduction", "")),
        sections=sections,
        symbols=tuple(str(symbol) for symbol in payload.get("symbols", []) or []),
        examples=examples,
        exercises=exercises,
        difficulty=int(payload.get("difficulty", 1) or 1),
        estimated_minutes=int(payload.get("estimated_minutes", 5) or 5),
        standard_id=str(payload.get("standard", "")),
        audio_text=str(payload.get("audio_text", "")),
        review=dict(payload.get("review", {}) or {}),
        source_path=path,
        content_hash=content_hash(payload),
        order=int(payload.get("order", 0) or 0),
        release_class=ReleaseClass.parse(str(payload.get("release_class", ""))).value,
        curriculum_class=parse_curriculum_class(payload.get("curriculum_class", "")),
        objectives=tuple(str(item) for item in payload.get("objectives", []) or []),
        prerequisites=tuple(str(item) for item in payload.get("prerequisites", []) or []),
        paired_lesson_id=str(payload.get("paired_lesson_id", "")),
        assessment_criteria=tuple(str(item) for item in payload.get("assessment_criteria", []) or []),
        teacher_guidance=str(payload.get("teacher_guidance", "")),
        pedagogical_sources=tuple(
            dict(item) for item in payload.get("pedagogical_sources", []) or [] if isinstance(item, dict)
        ),
        required_mappings=tuple(
            dict(item) for item in payload.get("required_mappings", []) or [] if isinstance(item, dict)
        ),
    )


class ContentLibrary:
    """Convenience façade combining the index with the standards registry.

    The UI depends on this class rather than on the filesystem, so it can be
    replaced by a fixture in tests.
    """

    def __init__(self, content_dir: Path) -> None:
        self._index = ContentIndex(content_dir)

    @property
    def index(self) -> ContentIndex:
        """The underlying index."""
        return self._index

    def lessons(self, language: str, category: str) -> list[LessonIndexEntry]:
        """Lessons of a track, in order."""
        return self._index.entries(language, category)

    def categories(self, language: str) -> list[str]:
        """Available categories for a language."""
        return self._index.categories(language)

    def load(self, lesson_id: str) -> Lesson:
        """Load one lesson in full."""
        return self._index.load(lesson_id)

    def next_lesson(self, language: str, category: str, after: str | None = None) -> LessonIndexEntry | None:
        """The lesson that follows *after* in a track, or the first one."""
        entries = self._index.entries(language, category)
        if not entries:
            return None
        if after is None:
            return entries[0]
        for index, entry in enumerate(entries):
            if entry.lesson_id == after and index + 1 < len(entries):
                return entries[index + 1]
        return None

    def previous_lesson(self, language: str, category: str, before: str) -> LessonIndexEntry | None:
        """The lesson before *before* in a track, or ``None``."""
        entries = self._index.entries(language, category)
        for index, entry in enumerate(entries):
            if entry.lesson_id == before and index > 0:
                return entries[index - 1]
        return None

    def problems(self) -> dict[str, list[str]]:
        """Content validation problems."""
        return self._index.problems()

    def reload(self) -> None:
        """Re-scan the content tree."""
        self._index.invalidate()
        self._index.scan(force=True)


def require_content(content_dir: Path) -> ContentLibrary:
    """Build a library and fail loudly when the content tree is missing.

    Raises:
        ContentError: when ``content/`` does not exist at all.
    """
    if not Path(content_dir).is_dir():
        raise ContentError(
            "The lesson content folder is missing from the installation",
            message_key="error.missingContent",
            detail=str(content_dir),
        )
    return ContentLibrary(Path(content_dir))
