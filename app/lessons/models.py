"""Lesson content models.

Lesson material is data, not code.  A teacher edits a JSON file in
``content/<language>/<category>/`` and the application picks it up; the models
here define the contract that ``content/schema/lesson.schema.json`` mirrors and
that :mod:`app.lessons.validate` enforces at load time.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Sequence

from app.standards.policy import ReleaseClass
from app.utils.errors import ContentValidationError
from app.utils.text import normalise_text

__all__ = [
    "LessonSection",
    "LessonExample",
    "Lesson",
    "LessonIndexEntry",
    "EXERCISE_TYPES",
    "CATEGORIES",
    "MAPPING_FREE_CATEGORIES",
    "CURRICULUM_CLASSES",
    "DEFAULT_CURRICULUM_CLASS",
    "LESSON_ID_PATTERN",
    "parse_curriculum_class",
    "content_hash",
]

#: Every exercise type the engine can render.  Adding one means adding a class
#: in :mod:`app.exercises.types` and registering it - content files may already
#: use the new value.
EXERCISE_TYPES: Final[tuple[str, ...]] = (
    "learn",
    "identify",
    "read",
    "write",
    "match",
    "multiple_choice",
    "listening",
    "dictation",
    "error_correction",
    "speed",
)

#: Curriculum categories, in presentation order.
#:
#: ``foundational`` comes first because it is the track that teaches the cell
#: itself - shape, dot numbering, orientation, tactile discrimination and the
#: mechanics of reading and writing - before any language-specific mapping is
#: introduced.  It is a category in its own right rather than the opening of
#: ``grade1`` so that it can be offered in a language whose Braille standard
#: the project does not hold: nothing in it consults a standards row, so
#: refusing the track would refuse material that has no mapping to refuse.
CATEGORIES: Final[tuple[str, ...]] = ("foundational", "grade1", "grade2", "math", "science")

#: Categories whose lessons teach no language-specific mapping at all.
#:
#: A lesson in one of these declares an empty ``symbols`` list and no
#: exercise may name a ``symbol`` or a ``text``; :mod:`app.lessons.validate`
#: enforces that.  The consequence is that such a lesson is safe under every
#: audience policy, including a policy with zero usable rows, which is what
#: makes the track teachable while the Arabic standard is still a placeholder.
MAPPING_FREE_CATEGORIES: Final[tuple[str, ...]] = ("foundational",)

#: How a lesson relates to the standards data it depends on.
#:
#: ``draft_foundational``
#:     Foundational draft material.  It teaches the cell and the mechanics of
#:     reading and writing, declares no symbols, and depends on no standards
#:     row.  It is still a draft: no authority has reviewed it.
#: ``draft_mapping_dependent``
#:     The default, and what every letter, contraction, mathematics and
#:     science lesson shipped so far is.  It cannot be taught from
#:     placeholders, and it cannot be presented as official until every row it
#:     requires is VERIFIED.
#: ``official``
#:     Eligible for official use.  May only be set together with
#:     ``release_class: official``, and only when every row named in
#:     ``required_mappings`` is VERIFIED.  Nothing shipped is in this class.
CURRICULUM_CLASSES: Final[tuple[str, ...]] = (
    "draft_foundational",
    "draft_mapping_dependent",
    "official",
)

#: The class a lesson falls into when it says nothing.  It is deliberately the
#: *dependent* draft, so that omitting the field never makes a lesson look
#: standards-independent by accident.
DEFAULT_CURRICULUM_CLASS: Final[str] = "draft_mapping_dependent"

#: Shape of every lesson identifier, mirrored by the JSON Schema.
LESSON_ID_PATTERN: Final[str] = r"^[a-z]{2}-[a-z0-9]+-[0-9]+$"

#: Section kinds a lesson may contain.
SECTION_KINDS: Final[tuple[str, ...]] = (
    "explanation",
    "demonstration",
    "reading",
    "writing",
    "review",
    "assessment",
    "note",
)


def parse_curriculum_class(value: Any) -> str:
    """Read a curriculum class, defaulting to :data:`DEFAULT_CURRICULUM_CLASS`.

    Like :meth:`app.standards.policy.ReleaseClass.parse`, defaulting is the
    safety property: a lesson that says nothing must land in the class that
    still owes the standards, never in the one that owes nothing.
    """
    text = str(value or "").strip().casefold()
    if text in CURRICULUM_CLASSES:
        return text
    return DEFAULT_CURRICULUM_CLASS


def content_hash(payload: Any) -> str:
    """Stable short hash of a lesson payload, used to detect edits."""
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class LessonSection:
    """One prose block inside a lesson."""

    kind: str
    body: str
    title: str = ""
    #: Optional Arabic explanation, shown after the English text when the
    #: interface is Arabic.  Used by the Nemeth course, which is taught in
    #: English with Arabic explanations.
    body_ar: str = ""
    title_ar: str = ""

    def __post_init__(self) -> None:
        if self.kind not in SECTION_KINDS:
            raise ContentValidationError(
                f"Unknown section kind {self.kind!r}",
                message_key="error.badContent",
                detail=f"allowed={list(SECTION_KINDS)}",
            )

    @classmethod
    def from_json(cls, payload: Any) -> "LessonSection":
        """Parse a section, accepting a bare string for convenience."""
        if isinstance(payload, str):
            return cls(kind="explanation", body=payload)
        if not isinstance(payload, dict):
            raise ContentValidationError(
                "A lesson section must be a string or an object", message_key="error.badContent"
            )
        body = str(payload.get("body", payload.get("text", "")))
        if not body.strip():
            raise ContentValidationError(
                "A lesson section has no text", message_key="error.badContent"
            )
        return cls(
            kind=str(payload.get("kind", "explanation")),
            body=normalise_text(body).strip(),
            title=str(payload.get("title", "")),
            body_ar=normalise_text(str(payload.get("body_ar", ""))).strip(),
            title_ar=str(payload.get("title_ar", "")),
        )


@dataclass(frozen=True, slots=True)
class LessonExample:
    """A demonstration pair: print text beside its Braille."""

    print_text: str
    braille: str = ""
    note: str = ""

    @classmethod
    def from_json(cls, payload: Any) -> "LessonExample":
        """Accept a string, a two-element list, or an object."""
        if isinstance(payload, str):
            return cls(print_text=payload)
        if isinstance(payload, (list, tuple)) and payload:
            return cls(print_text=str(payload[0]), braille=str(payload[1]) if len(payload) > 1 else "")
        if isinstance(payload, dict):
            return cls(
                print_text=str(payload.get("print", payload.get("text", ""))),
                braille=str(payload.get("braille", "")),
                note=str(payload.get("note", "")),
            )
        raise ContentValidationError("A lesson example is malformed", message_key="error.badContent")


@dataclass(frozen=True, slots=True)
class LessonIndexEntry:
    """Lightweight lesson metadata used by the curriculum list.

    The home screen and the track list read only this, which is why the content
    tree is *not* fully loaded at start-up.
    """

    lesson_id: str
    language: str
    category: str
    level: str
    title: str
    ordinal: int = 0
    difficulty: int = 1
    estimated_minutes: int = 5
    standard_id: str = ""
    source_path: str = ""
    tags: tuple[str, ...] = ()
    content_hash: str = ""
    #: Phase 2: whether this lesson claims to be official material.  Defaults
    #: to ``development`` so a lesson cannot opt itself into the official class
    #: by omitting the field.
    release_class: str = "development"
    #: Phase 4A: how the lesson relates to the standards it depends on.
    #: Defaults to :data:`DEFAULT_CURRICULUM_CLASS`, for the same reason
    #: ``release_class`` does.
    curriculum_class: str = DEFAULT_CURRICULUM_CLASS

    @classmethod
    def from_json(cls, payload: dict[str, Any], *, source: str = "") -> "LessonIndexEntry":
        """Build an index entry from a lesson payload without reading the rest."""
        return cls(
            lesson_id=str(payload["id"]),
            language=str(payload["language"]),
            category=str(payload["category"]),
            level=str(payload.get("level", payload["category"])),
            title=str(payload.get("title", payload["id"])),
            ordinal=int(payload.get("order", payload.get("ordinal", 0)) or 0),
            difficulty=int(payload.get("difficulty", 1) or 1),
            estimated_minutes=int(payload.get("estimated_minutes", 5) or 5),
            standard_id=str(payload.get("standard", "")),
            source_path=source,
            tags=tuple(str(t) for t in payload.get("tags", []) or []),
            content_hash=content_hash(payload),
            release_class=ReleaseClass.parse(str(payload.get("release_class", ""))).value,
            curriculum_class=parse_curriculum_class(payload.get("curriculum_class", "")),
        )


@dataclass(frozen=True, slots=True)
class Lesson:
    """A complete, validated lesson."""

    lesson_id: str
    language: str
    category: str
    level: str
    title: str
    objective: str = ""
    introduction: str = ""
    sections: tuple[LessonSection, ...] = ()
    symbols: tuple[str, ...] = ()
    examples: tuple[LessonExample, ...] = ()
    exercises: tuple[dict[str, Any], ...] = ()
    difficulty: int = 1
    estimated_minutes: int = 5
    standard_id: str = ""
    audio_text: str = ""
    review: dict[str, Any] = field(default_factory=dict)
    source_path: Path | None = None
    content_hash: str = ""
    order: int = 0
    #: Phase 2: ``official`` or ``development``.  See
    #: :class:`~app.standards.policy.ReleaseClass`.
    release_class: str = "development"
    #: Phase 4A: ``draft_foundational``, ``draft_mapping_dependent`` or
    #: ``official``.  See :data:`CURRICULUM_CLASSES`.
    curriculum_class: str = DEFAULT_CURRICULUM_CLASS
    #: Phase 4A: the individual outcomes this lesson claims to deliver.  The
    #: one-line ``objective`` above is the headline; this is the checklist an
    #: assessment is written against.
    objectives: tuple[str, ...] = ()
    #: Lesson ids that should be finished first.  Used by the report and by a
    #: teacher reading the file; the application does not yet enforce order.
    prerequisites: tuple[str, ...] = ()
    #: The counterpart lesson in the other learning language, so the two
    #: tracks can be kept in step.
    paired_lesson_id: str = ""
    #: What counts as having learned this lesson, one criterion per string.
    assessment_criteria: tuple[str, ...] = ()
    #: Advice for a teacher running the lesson: what to watch for, how to
    #: adapt it, what to do when a learner gets stuck.
    teacher_guidance: str = ""
    #: Curriculum and pedagogical references this lesson was drafted from.
    #: Each item is ``{"source_id": ..., "location": ...}`` where ``source_id``
    #: must exist in ``sources/registry.json``.  These are *teaching* sources;
    #: they carry no authority over any Braille mapping.
    pedagogical_sources: tuple[dict[str, Any], ...] = ()
    #: Standards rows this lesson needs before it may be presented as
    #: verified.  Each item is ``{"standard": ..., "entry_id": ...,
    #: "symbol": ...}``.  While any named row is not VERIFIED the lesson may
    #: not be shown as official, and :class:`~app.lessons.engine.LessonEngine`
    #: refuses to start it when it is declared ``official``.
    required_mappings: tuple[dict[str, Any], ...] = ()

    # ------------------------------------------------------------------ views
    @property
    def is_official_material(self) -> bool:
        """Whether this lesson claims to present the standard as official."""
        return ReleaseClass.parse(self.release_class) is ReleaseClass.OFFICIAL

    @property
    def is_mapping_free(self) -> bool:
        """Whether this lesson depends on no standards row at all.

        True only for foundational material: it teaches the cell rather than
        any language's transcription of it, so it can be shown while every row
        in the dataset is still a placeholder.
        """
        return self.category in MAPPING_FREE_CATEGORIES

    @property
    def is_draft(self) -> bool:
        """Whether this is draft material rather than an official lesson."""
        return self.curriculum_class != "official"

    def index_entry(self) -> LessonIndexEntry:
        """The lightweight form used by lists."""
        return LessonIndexEntry(
            lesson_id=self.lesson_id,
            language=self.language,
            category=self.category,
            level=self.level,
            title=self.title,
            ordinal=self.order,
            difficulty=self.difficulty,
            estimated_minutes=self.estimated_minutes,
            standard_id=self.standard_id,
            source_path=str(self.source_path) if self.source_path else "",
            content_hash=self.content_hash,
            release_class=self.release_class,
            curriculum_class=self.curriculum_class,
        )

    def sections_of(self, *kinds: str) -> tuple[LessonSection, ...]:
        """Sections filtered by kind."""
        if not kinds:
            return self.sections
        return tuple(section for section in self.sections if section.kind in kinds)

    def exercise_payloads(self) -> tuple[dict[str, Any], ...]:
        """Raw exercise dictionaries, ready for the exercise factory."""
        return self.exercises

    def symbol_keys(self) -> tuple[str, ...]:
        """Symbol keys used for coverage scoring."""
        return tuple(f"{self.level}:{symbol}" for symbol in self.symbols)

    def speech_summary(self) -> str:
        """A short spoken introduction used by the Listen button."""
        parts = [self.title]
        if self.objective:
            parts.append(self.objective)
        return ". ".join(part for part in parts if part)
