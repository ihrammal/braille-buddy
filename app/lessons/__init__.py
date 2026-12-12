"""Lesson content: models, loading, validation and the lesson engine."""

from __future__ import annotations

from .engine import LessonEngine, LessonSession, LessonStep, StepKind
from .loader import ContentIndex, ContentLibrary, require_content
from .models import (
    CATEGORIES,
    CURRICULUM_CLASSES,
    EXERCISE_TYPES,
    MAPPING_FREE_CATEGORIES,
    Lesson,
    LessonExample,
    LessonIndexEntry,
    LessonSection,
    parse_curriculum_class,
)
from .validate import validate_exercise, validate_lesson

__all__ = [
    "LessonEngine",
    "LessonSession",
    "LessonStep",
    "StepKind",
    "ContentIndex",
    "ContentLibrary",
    "require_content",
    "CATEGORIES",
    "CURRICULUM_CLASSES",
    "MAPPING_FREE_CATEGORIES",
    "EXERCISE_TYPES",
    "Lesson",
    "LessonExample",
    "LessonIndexEntry",
    "LessonSection",
    "parse_curriculum_class",
    "validate_exercise",
    "validate_lesson",
]
