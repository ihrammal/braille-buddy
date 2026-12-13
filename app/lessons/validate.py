"""Structural validation of lesson content.

Validation is intentionally hand-written rather than delegated to
``jsonschema`` so the application keeps working offline with no third-party
dependency.  ``content/schema/lesson.schema.json`` documents the same contract
for editors and for the ``scripts/validate_content.py`` report.

The validator returns *problems*, it does not raise on the first one: a teacher
should see every error in a file at once.
"""

from __future__ import annotations

import re
from typing import Any, Final

from app.lessons.models import (
    CATEGORIES,
    CURRICULUM_CLASSES,
    DEFAULT_CURRICULUM_CLASS,
    EXERCISE_TYPES,
    LESSON_ID_PATTERN,
    MAPPING_FREE_CATEGORIES,
    SECTION_KINDS,
)

__all__ = ["validate_lesson", "validate_exercise", "REQUIRED_FIELDS"]

#: Fields every lesson must define.
REQUIRED_FIELDS: Final[tuple[str, ...]] = ("id", "language", "category", "title")

_LESSON_ID_RE: Final = re.compile(LESSON_ID_PATTERN)

_KNOWN_EXERCISE_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "include_indicators",
        "reference_entry_id",
        "id",
        "type",
        "prompt",
        "question",
        "instruction_key",
        "symbol",
        "braille",
        "answer",
        "choices",
        "pairs",
        "text",
        "solution",
        "wrong",
        "explanation",
        "audio_text",
        "difficulty",
        "hints",
        "seconds",
        "symbol_key",
        "optional",
    }
)


def validate_lesson(payload: Any, *, source: str = "") -> list[str]:
    """Return a list of human-readable problems with a lesson payload.

    An empty list means the lesson is structurally valid.
    """
    problems: list[str] = []
    if not isinstance(payload, dict):
        return [f"{source or 'lesson'}: the file must contain a JSON object"]

    for field_name in REQUIRED_FIELDS:
        if not payload.get(field_name):
            problems.append(f"missing required field '{field_name}'")

    language = payload.get("language")
    if language and not isinstance(language, str):
        problems.append("'language' must be a text string")

    category = payload.get("category")
    if category and category not in CATEGORIES:
        problems.append(f"unknown category {category!r}; expected one of {list(CATEGORIES)}")

    if not isinstance(payload.get("title", ""), str):
        problems.append("'title' must be a text string")

    for key, value, kind in (
        ("difficulty", payload.get("difficulty", 1), int),
        ("estimated_minutes", payload.get("estimated_minutes", 5), int),
        ("order", payload.get("order", 0), int),
    ):
        if value is not None and not isinstance(value, kind):
            problems.append(f"'{key}' must be a whole number")

    symbols = payload.get("symbols", [])
    if not isinstance(symbols, list):
        problems.append("'symbols' must be a list of print characters")
    else:
        for index, symbol in enumerate(symbols):
            if not isinstance(symbol, str) or not symbol:
                problems.append(f"symbols[{index}] must be a non-empty string")

    sections = payload.get("sections", [])
    if not isinstance(sections, list):
        problems.append("'sections' must be a list")
    else:
        for index, section in enumerate(sections):
            if isinstance(section, str):
                continue
            if not isinstance(section, dict):
                problems.append(f"sections[{index}] must be a string or an object")
                continue
            kind = section.get("kind", "explanation")
            if kind not in SECTION_KINDS:
                problems.append(
                    f"sections[{index}] has unknown kind {kind!r}; expected one of {list(SECTION_KINDS)}"
                )
            if not str(section.get("body", section.get("text", ""))).strip():
                problems.append(f"sections[{index}] has no text")
            for key in ("body_ar", "title_ar"):
                if key in section and not isinstance(section[key], str):
                    problems.append(f"sections[{index}].{key} must be a string")

    exercises = payload.get("exercises", [])
    if not isinstance(exercises, list):
        problems.append("'exercises' must be a list")
    elif not exercises:
        # A lesson with no exercises is a dead end for the learner, and this is
        # also what a mis-spelled key such as "exercisess" looks like.
        problems.append("'exercises' must contain at least one exercise")
    else:
        seen: set[str] = set()
        for index, exercise in enumerate(exercises):
            for problem in validate_exercise(exercise, index=index):
                problems.append(problem)
            if isinstance(exercise, dict) and exercise.get("id"):
                if exercise["id"] in seen:
                    problems.append(f"duplicate exercise id {exercise['id']!r}")
                seen.add(str(exercise["id"]))

    if payload.get("review") is not None and not isinstance(payload.get("review"), dict):
        problems.append("'review' must be an object")

    problems.extend(_curriculum_problems(payload))

    if problems and source:
        return [f"{source}: {problem}" for problem in problems]
    return problems


def _string_list(payload: dict[str, Any], key: str, problems: list[str]) -> tuple[str, ...]:
    """Read a list of non-empty strings, reporting anything else."""
    value = payload.get(key, [])
    if value is None:
        return ()
    if not isinstance(value, list):
        problems.append(f"'{key}' must be a list of text strings")
        return ()
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            problems.append(f"{key}[{index}] must be a non-empty text string")
            continue
        result.append(item.strip())
    return tuple(result)


def _curriculum_problems(payload: dict[str, Any]) -> list[str]:
    """Phase 4A: the rules that keep draft curriculum honest.

    Two properties are enforced here rather than documented and hoped for:

    * a *foundational* lesson cannot smuggle in a language-specific mapping,
      because a mapping is introduced by a ``symbol``, a ``text`` or a declared
      ``symbols`` list, and a mapping-free lesson may declare none of them;
    * nothing can be ``official`` in one field and draft in the other, so the
      two release vocabularies cannot be played off against each other.
    """
    problems: list[str] = []
    category = str(payload.get("category", "") or "")
    release_class = str(payload.get("release_class", "") or "").strip().casefold()
    raw = payload.get("curriculum_class", "")
    declared = str(raw or "").strip().casefold()
    curriculum_class = declared or DEFAULT_CURRICULUM_CLASS

    if declared and curriculum_class not in CURRICULUM_CLASSES:
        problems.append(
            f"unknown curriculum_class {raw!r}; expected one of {list(CURRICULUM_CLASSES)}"
        )
    elif not declared and raw is not None and not isinstance(raw, str):
        problems.append("'curriculum_class' must be a text string")

    if curriculum_class == "official" and release_class != "official":
        problems.append("curriculum_class 'official' only with release_class 'official'")
    if release_class == "official" and curriculum_class != "official":
        problems.append("release_class 'official' only with curriculum_class 'official'")

    mapping_free = category in MAPPING_FREE_CATEGORIES
    if mapping_free and curriculum_class != "draft_foundational":
        problems.append(
            f"a lesson in the '{category}' category must be curriculum_class "
            "'draft_foundational'"
        )
    if not mapping_free and curriculum_class == "draft_foundational":
        problems.append(
            f"curriculum_class 'draft_foundational' needs a mapping-free category, "
            f"not {category!r}"
        )

    if mapping_free:
        symbols = payload.get("symbols", [])
        if isinstance(symbols, list):
            for index, symbol in enumerate(symbols):
                if isinstance(symbol, str) and symbol.strip():
                    problems.append(
                        f"symbols[{index}] names {symbol!r}; a foundational lesson teaches "
                        "the cell, not any language's transcription of it"
                    )
        exercises = payload.get("exercises", [])
        if isinstance(exercises, list):
            for index, exercise in enumerate(exercises):
                if not isinstance(exercise, dict):
                    continue
                for key in ("symbol", "text"):
                    value = exercise.get(key)
                    if isinstance(value, str) and value.strip():
                        problems.append(
                            f"exercises[{index}].{key} names {value!r}; a foundational "
                            "lesson must not introduce a language-specific mapping"
                        )

    _check_lesson_ids(payload, "prerequisites", problems)
    paired = payload.get("paired_lesson_id", "")
    if paired:
        if not isinstance(paired, str) or not _LESSON_ID_RE.match(paired):
            problems.append(f"'paired_lesson_id' is not a lesson id: {paired!r}")

    _string_list(payload, "objectives", problems)
    _string_list(payload, "assessment_criteria", problems)

    guidance = payload.get("teacher_guidance", "")
    if guidance is not None and not isinstance(guidance, str):
        problems.append("'teacher_guidance' must be a text string")

    sources = payload.get("pedagogical_sources", [])
    if sources is not None and not isinstance(sources, list):
        problems.append("'pedagogical_sources' must be a list")
    elif isinstance(sources, list):
        for index, item in enumerate(sources):
            if not isinstance(item, dict):
                problems.append(f"pedagogical_sources[{index}] must be an object")
                continue
            source_id = item.get("source_id")
            if not isinstance(source_id, str) or not source_id.strip():
                problems.append(
                    f"pedagogical_sources[{index}] needs a non-empty 'source_id' that "
                    "refers to sources/registry.json"
                )
            location = item.get("location", "")
            if location is not None and not isinstance(location, str):
                problems.append(f"pedagogical_sources[{index}].location must be a text string")
            unknown = set(item) - {"source_id", "location"}
            if unknown:
                problems.append(
                    f"pedagogical_sources[{index}] has unknown fields: {sorted(unknown)}"
                )

    required = payload.get("required_mappings", [])
    if required is not None and not isinstance(required, list):
        problems.append("'required_mappings' must be a list")
    elif isinstance(required, list):
        for index, item in enumerate(required):
            if not isinstance(item, dict):
                problems.append(f"required_mappings[{index}] must be an object")
                continue
            for key in ("standard", "entry_id", "symbol"):
                value = item.get(key)
                if not isinstance(value, str) or not value.strip():
                    problems.append(f"required_mappings[{index}] needs a non-empty '{key}'")
            unknown = set(item) - {"standard", "entry_id", "symbol"}
            if unknown:
                problems.append(f"required_mappings[{index}] has unknown fields: {sorted(unknown)}")

    # An official mapping-dependent lesson must say, row by row, exactly which
    # standards rows it depends on.  A lesson that teaches language symbols but
    # cannot name its verified rows cannot be reviewed for correctness, so the
    # omission is rejected at validation time rather than discovered after
    # shipping.  Foundational (mapping-free) lessons teach no rows, so they are
    # not subject to the declaration.
    if curriculum_class == "official" and not mapping_free and not (
        isinstance(required, list) and len(required) > 0
    ):
        problems.append(
            "an official mapping-dependent lesson must declare non-empty "
            "'required_mappings' naming every standards row it teaches"
        )
    return problems


def _check_lesson_ids(payload: dict[str, Any], key: str, problems: list[str]) -> None:
    """Every id in *key* must look like a lesson id."""
    value = payload.get(key, [])
    if value is None:
        return
    if not isinstance(value, list):
        problems.append(f"'{key}' must be a list of lesson ids")
        return
    for index, item in enumerate(value):
        if not isinstance(item, str) or not _LESSON_ID_RE.match(item):
            problems.append(f"{key}[{index}] is not a lesson id: {item!r}")


def validate_exercise(payload: Any, *, index: int = 0) -> list[str]:
    """Return problems with one exercise payload."""
    prefix = f"exercises[{index}]"
    if not isinstance(payload, dict):
        return [f"{prefix} must be an object"]

    problems: list[str] = []
    unknown = set(payload) - _KNOWN_EXERCISE_FIELDS
    if unknown:
        problems.append(f"{prefix} has unknown fields: {sorted(unknown)}")
    if "include_indicators" in payload and not isinstance(payload["include_indicators"], bool):
        problems.append(f"{prefix}: 'include_indicators' must be a boolean")
    if "reference_entry_id" in payload:
        if not isinstance(payload["reference_entry_id"], str) or not payload["reference_entry_id"].strip():
            problems.append(f"{prefix}: 'reference_entry_id' must be a non-empty string")
        if payload.get("type") != "write" or not payload.get("symbol") or not payload.get("solution"):
            problems.append(f"{prefix}: reference exercises require write, symbol and solution")

    exercise_type = payload.get("type")
    if not exercise_type:
        problems.append(f"{prefix} is missing 'type'")
        return problems
    if exercise_type not in EXERCISE_TYPES:
        problems.append(f"{prefix} has unknown type {exercise_type!r}; expected one of {list(EXERCISE_TYPES)}")
        return problems

    if not payload.get("id"):
        problems.append(f"{prefix} is missing 'id'")

    if exercise_type in {
        "identify",
        "learn",
        "read",
        "write",
        "dictation",
        "error_correction",
        "speed",
        "listening",
    }:
        if not (payload.get("symbol") or payload.get("text") or payload.get("solution")):
            problems.append(f"{prefix} of type {exercise_type!r} needs 'symbol', 'text' or 'solution'")

    if exercise_type == "multiple_choice" and not payload.get("choices"):
        problems.append(f"{prefix} of type 'multiple_choice' needs a 'choices' list")
    if exercise_type == "match" and not (payload.get("symbol") or payload.get("text") or payload.get("solution")):
        problems.append(f"{prefix} of type 'match' needs a 'symbol', 'text' or 'solution'")

    pairs = payload.get("pairs")
    if pairs is not None:
        if not isinstance(pairs, list) or not all(
            isinstance(pair, (list, tuple)) and len(pair) == 2 for pair in pairs
        ):
            problems.append(f"{prefix}: 'pairs' must be a list of two-item lists")

    for key in ("choices", "hints", "solution"):
        value = payload.get(key)
        if value is not None and not isinstance(value, list):
            problems.append(f"{prefix}: '{key}' must be a list")

    if payload.get("difficulty") is not None and not isinstance(payload["difficulty"], int):
        problems.append(f"{prefix}: 'difficulty' must be a whole number")

    return problems
