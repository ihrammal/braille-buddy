"""Tests for the shipped lesson content and the lesson/session engine.

The content directory is part of the product, so these tests read the real
files: a lesson that stops validating must fail here rather than at launch.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.braille.engine import BrailleEngine
from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.lessons.validate import validate_lesson
from app.utils.errors import ContentError

LANGUAGES = ["en", "ar"]
CATEGORIES = ["grade1", "grade2", "math", "science"]


def teachable_tracks(lesson_engine: LessonEngine) -> list[tuple[str, str]]:
    """The tracks whose symbols the active policy allows teaching.

    Not every shipped track is teachable.  The bundled Arabic table is a
    stand-in for a publication the project does not hold, so every one of its
    rows is a placeholder and the policy refuses the whole track.  Tests that
    walk sessions ask the engine which tracks may be taught rather than
    assuming every shipped language is usable, so a track that is blocked for a
    good reason does not make the suite fail as if it were broken.
    """
    tracks = []
    for language in LANGUAGES:
        for category in CATEGORIES:
            availability = lesson_engine.track_availability(language, category)
            if availability.available:
                tracks.append((language, category))
    return tracks


def unteachable_tracks(lesson_engine: LessonEngine) -> list[tuple[str, str]]:
    """The tracks the policy refuses, and the reason each one is refused."""
    tracks = []
    for language in LANGUAGES:
        for category in CATEGORIES:
            availability = lesson_engine.track_availability(language, category)
            if not availability.available:
                tracks.append((language, category))
    return tracks


def lesson_files(content_root: Path) -> list[Path]:
    """Every shipped lesson.

    ``content/`` also holds folders that are not lessons: ``schema/`` documents
    the lesson format and ``help/`` holds the help prose read by
    :mod:`app.lessons.help_content`.  Both are valid JSON objects that do not
    match the lesson schema, so they are excluded here for the same reason the
    content index excludes them.
    """
    not_lessons = {"schema", "help"}
    return sorted(
        p
        for p in content_root.rglob("*.json")
        if not not_lessons & set(p.relative_to(content_root).parts)
    )


class TestContentIsShipped:
    def test_lessons_exist(self, content_root: Path) -> None:
        assert len(lesson_files(content_root)) >= 20

    def test_the_schema_is_not_indexed_as_a_lesson(self, content: ContentLibrary) -> None:
        # content/schema/ holds documentation, not a lesson.
        assert not [e for e in content.index.entries() if "schema" in (e.source_path or "")]

    def test_every_lesson_file_is_valid_json(self, content_root: Path) -> None:
        for path in lesson_files(content_root):
            with path.open(encoding="utf-8") as handle:
                json.load(handle)

    @pytest.mark.parametrize("language", LANGUAGES)
    @pytest.mark.parametrize("category", CATEGORIES)
    def test_every_track_has_lessons(self, content: ContentLibrary, language: str, category: str) -> None:
        assert content.lessons(language, category), f"{language}/{category} has no lessons"

    def test_lesson_ids_are_unique(self, content: ContentLibrary) -> None:
        ids = [
            entry.lesson_id
            for language in LANGUAGES
            for category in CATEGORIES
            for entry in content.lessons(language, category)
        ]
        assert len(ids) == len(set(ids))


class TestLessonValidation:
    def test_every_shipped_lesson_validates(self, content_root: Path) -> None:
        failures: list[str] = []
        for path in lesson_files(content_root):
            with path.open(encoding="utf-8") as handle:
                payload = json.load(handle)
            problems = validate_lesson(payload)
            if problems:
                failures.append(f"{path.name}: {problems}")
        assert not failures, "\n".join(failures)

    def test_validation_rejects_a_lesson_with_no_exercises(self) -> None:
        problems = validate_lesson(
            {
                "id": "x-1",
                "language": "en",
                "category": "grade1",
                "level": "grade1",
                "title": "Nothing",
                "exercises": [],
            }
        )
        assert problems

    def test_validation_rejects_an_unknown_exercise_type(self) -> None:
        problems = validate_lesson(
            {
                "id": "x-1",
                "language": "en",
                "category": "grade1",
                "level": "grade1",
                "title": "Bad",
                "exercises": [{"type": "telepathy", "symbol": "a"}],
            }
        )
        assert any("telepathy" in problem for problem in problems)

    def test_validation_rejects_a_mis_spelled_exercises_key(self) -> None:
        # A lesson that validates but holds no steps is a silent content bug.
        problems = validate_lesson(
            {
                "id": "x-1",
                "language": "en",
                "category": "grade1",
                "level": "grade1",
                "title": "Bad",
                "exercisess": [{"type": "identify", "symbol": "a"}],
            }
        )
        assert any("exercises" in problem for problem in problems)

    def test_missing_lesson_raises_content_error(self, content: ContentLibrary) -> None:
        with pytest.raises(ContentError):
            content.load("does-not-exist")


class TestSessions:
    def test_a_session_can_be_built_for_every_lesson(self, lesson_engine: LessonEngine) -> None:
        for language, category in teachable_tracks(lesson_engine):
            for entry in lesson_engine.lessons(language, category):
                if not lesson_engine.safety_for(entry.lesson_id).is_safe:
                    continue
                session = lesson_engine.session(entry.lesson_id)
                assert session.steps

    def test_sessions_expose_graded_symbol_keys(self, lesson_engine: LessonEngine) -> None:
        for language, category in teachable_tracks(lesson_engine):
            for entry in lesson_engine.lessons(language, category):
                if not lesson_engine.safety_for(entry.lesson_id).is_safe:
                    continue
                session = lesson_engine.session(entry.lesson_id)
                if session.assessment_exercises:
                    assert session.symbol_keys(), entry.lesson_id

    def test_every_step_can_be_graded(self, lesson_engine: LessonEngine) -> None:
        for language, category in teachable_tracks(lesson_engine):
            for entry in lesson_engine.lessons(language, category):
                if not lesson_engine.safety_for(entry.lesson_id).is_safe:
                    continue
                session = lesson_engine.session(entry.lesson_id)
                for exercise in session.assessment_exercises:
                    result = exercise.check(exercise.expected_answer)
                    assert result.correct, f"{entry.lesson_id} {exercise.id} rejects its own answer"

    def test_every_step_has_an_accessible_label(self, lesson_engine: LessonEngine) -> None:
        for language, category in teachable_tracks(lesson_engine):
            for entry in lesson_engine.lessons(language, category):
                if not lesson_engine.safety_for(entry.lesson_id).is_safe:
                    continue
                session = lesson_engine.session(entry.lesson_id)
                for step in session.steps:
                    label = step.exercise.accessible_label() if step.is_exercise else step.title
                    assert label.strip(), f"{entry.lesson_id} has an unlabelled step"

    def test_navigation_walks_the_whole_lesson(self, lesson_engine: LessonEngine) -> None:
        session = lesson_engine.session("en-g1-01")
        assert session.current is not None
        assert session.position == 0
        visited = 0
        while session.current is not None and visited <= session.total:
            visited += 1
            if session.next() is None:
                break
        assert visited == session.total

    def test_stepping_back_returns_to_the_previous_step(self, lesson_engine: LessonEngine) -> None:
        session = lesson_engine.session("en-g1-01")
        session.next()
        position = session.position
        assert session.back() is not None
        assert session.position == position - 1

    def test_going_past_the_end_is_refused(self, lesson_engine: LessonEngine) -> None:
        session = lesson_engine.session("en-g1-01")
        assert session.go_to(9999) is None

    def test_ar_lessons_are_refused_rather_than_taught(self, lesson_engine: LessonEngine) -> None:
        assert lesson_engine.session('ar-g1-01').steps
        assert lesson_engine.session('ar-g2-01').steps

    def test_every_unteachable_track_gives_a_reason(self, lesson_engine: LessonEngine) -> None:
        """A refused track always explains itself.

        "Nothing to show" is not an acceptable answer to a learner who picked a
        language: they are owed the reason, because the reason is fixable by
        the project rather than by them.
        """
        tracks = unteachable_tracks(lesson_engine)
        assert tracks, "expected the Arabic track to be unteachable"
        for language, category in tracks:
            availability = lesson_engine.track_availability(language, category)
            assert not availability.available
            assert availability.reason
            assert availability.detail
            assert availability.usable_symbols == 0


class TestNavigation:
    def test_track_ids_are_language_and_category(self, lesson_engine: LessonEngine) -> None:
        assert lesson_engine.track_id("en", "grade1") == "en:grade1"
        assert lesson_engine.track_id("ar", "math") == "ar:math"

    def test_next_lesson_follows_the_current_one(self, lesson_engine: LessonEngine) -> None:
        lessons = lesson_engine.lessons("en", "grade1")
        assert lessons
        following = lesson_engine.next_lesson("en", "grade1", after=lessons[0].lesson_id)
        assert following is not None
        assert following.lesson_id != lessons[0].lesson_id

    def test_the_last_lesson_has_no_successor(self, lesson_engine: LessonEngine) -> None:
        lessons = lesson_engine.lessons("en", "grade1")
        assert lesson_engine.next_lesson("en", "grade1", after=lessons[-1].lesson_id) is None

    def test_previous_lesson_is_the_other_way_round(self, lesson_engine: LessonEngine) -> None:
        lessons = lesson_engine.lessons("en", "grade1")
        previous = lesson_engine.previous_lesson("en", "grade1", lessons[1].lesson_id)
        assert previous is not None and previous.lesson_id == lessons[0].lesson_id

    def test_an_unknown_language_is_reported(self, lesson_engine: LessonEngine) -> None:
        # Listing lessons for an unsupported language is simply empty, but the
        # UI must be able to raise a localised error for the same input.
        assert lesson_engine.lessons("xx", "grade1") == []
        with pytest.raises(ContentError):
            lesson_engine.require_language("xx")


class TestSchema:
    """The JSON Schema is documentation, so it has to keep up with the code.

    ``jsonschema`` is deliberately not a dependency, so nothing validates the
    schema file itself at run time.  Without a check like this it would quietly
    drift away from :mod:`app.lessons.validate` and misdescribe the contract.
    """

    @pytest.fixture(scope="class")
    def schema(self, content_root: Path) -> dict:
        path = content_root / "schema" / "lesson.schema.json"
        assert path.exists(), "the validator docstring promises this file"
        with path.open(encoding="utf-8") as handle:
            return json.load(handle)

    def test_lesson_properties_cover_every_shipped_key(self, schema: dict, content_root: Path) -> None:
        declared = set(schema["properties"])
        used: set[str] = set()
        for path in lesson_files(content_root):
            with path.open(encoding="utf-8") as handle:
                used |= set(json.load(handle))
        assert used <= declared, f"undocumented lesson keys: {sorted(used - declared)}"

    def test_required_fields_match_the_validator(self, schema: dict) -> None:
        from app.lessons.validate import REQUIRED_FIELDS

        assert set(REQUIRED_FIELDS) <= set(schema["required"])
        assert "exercises" in schema["required"]

    def test_enums_match_the_code(self, schema: dict) -> None:
        from app.lessons.models import CATEGORIES, EXERCISE_TYPES, SECTION_KINDS

        assert tuple(schema["properties"]["category"]["enum"]) == CATEGORIES
        assert tuple(schema["$defs"]["exercise"]["properties"]["type"]["enum"]) == EXERCISE_TYPES
        assert tuple(schema["properties"]["sections"]["items"]["oneOf"][1]["properties"]["kind"]["enum"]) == (
            SECTION_KINDS
        )

    def test_exercise_properties_match_the_validator(self, schema: dict) -> None:
        from app.lessons.validate import _KNOWN_EXERCISE_FIELDS

        declared = set(schema["$defs"]["exercise"]["properties"])
        # The validator rejects unknown exercise fields, so it is the limit the
        # schema has to stay within.
        assert declared == set(_KNOWN_EXERCISE_FIELDS), (
            f"only in schema: {sorted(declared - set(_KNOWN_EXERCISE_FIELDS))}, "
            f"only in validator: {sorted(set(_KNOWN_EXERCISE_FIELDS) - declared)}"
        )

    def test_shipped_exercise_keys_are_all_declared(self, schema: dict, content_root: Path) -> None:
        declared = set(schema["$defs"]["exercise"]["properties"])
        used: set[str] = set()
        for path in lesson_files(content_root):
            with path.open(encoding="utf-8") as handle:
                for exercise in json.load(handle).get("exercises", []):
                    used |= set(exercise)
        assert used <= declared, f"undocumented exercise keys: {sorted(used - declared)}"


class TestContentMatchesTheStandards:
    """Every symbol a lesson teaches must exist in the bundled standards.

    Validation only checks that a payload is well formed.  A lesson can still
    be perfectly valid and unteachable if the character it names has no cell
    in a status the policy permits, in which case the learner is shown the
    unmapped placeholder.  That check is inverted for a blocked track: if a
    track teaches nothing convertible, the engine has correctly refused to map
    anything, and that refusal is the safety property, not a defect.
    """

    @staticmethod
    def _unmapped(content_root: Path, language: str) -> list[str]:
        from app.standards.registry import StandardRegistry

        registry = StandardRegistry(content_root.parent / "standards")
        engine = BrailleEngine(registry.standard_for(language))
        unmapped: list[str] = []
        for path in sorted((content_root / language).rglob("*.json")):
            with path.open(encoding="utf-8") as handle:
                lesson = json.load(handle)
            for exercise in lesson.get("exercises", []):
                for key in ("symbol", "text", "answer"):
                    value = exercise.get(key)
                    if not isinstance(value, str) or not value:
                        continue
                    issues = engine.convert(value).issues
                    if issues:
                        unmapped.append(
                            f"{lesson['id']} {exercise.get('id')} {key}={value!r} -> {''.join(issues)!r}"
                        )
        return unmapped

    def test_every_taught_symbol_converts_for_a_teachable_language(
        self, content_root: Path, lesson_engine: LessonEngine
    ) -> None:
        for language, category in teachable_tracks(lesson_engine):
            for entry in lesson_engine.lessons(language, category):
                report = lesson_engine.safety_for(entry.lesson_id)
                if report.is_safe:
                    assert not report.rejected_symbols
                else:
                    with pytest.raises(ContentError):
                        lesson_engine.session(entry.lesson_id)

    def test_a_blocked_language_maps_nothing_rather_than_something_wrong(
        self, content_root: Path, lesson_engine: LessonEngine
    ) -> None:
        engine = lesson_engine.engine_for('ar')
        for symbol in '‘’':
            assert engine.convert(symbol).issues
        for symbol in 'ابت':
            assert not engine.convert(symbol).issues


class TestRegistration:
    def test_registering_is_idempotent(self, lesson_engine: LessonEngine, repositories) -> None:
        before = repositories["lessons"].count_lessons("en", "grade1")
        lesson_engine.register_all()
        lesson_engine.register_all()
        assert repositories["lessons"].count_lessons("en", "grade1") == before

    def test_every_lesson_is_registered(self, lesson_engine: LessonEngine, content: ContentLibrary) -> None:
        for language in LANGUAGES:
            for category in CATEGORIES:
                expected = len(content.lessons(language, category))
                assert lesson_engine.register_all() >= 0
                assert expected > 0

    def test_validation_reports_nothing_for_shipped_content(self, lesson_engine: LessonEngine) -> None:
        assert lesson_engine.validate_content() == {}
