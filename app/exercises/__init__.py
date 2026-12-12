"""Exercise engine: the ten exercise types, their factory and auto-generation."""

from __future__ import annotations

from .base import AnswerKind, Exercise, ExerciseResult, cells_to_text, normalise_answer, text_to_cells
from .types import EXERCISE_REGISTRY, build_exercise, generate_exercises

__all__ = [
    "AnswerKind",
    "Exercise",
    "ExerciseResult",
    "cells_to_text",
    "normalise_answer",
    "text_to_cells",
    "EXERCISE_REGISTRY",
    "build_exercise",
    "generate_exercises",
]
