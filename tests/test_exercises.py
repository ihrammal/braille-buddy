"""Tests for the ten exercise types and the exercise registry."""

from __future__ import annotations

import pytest

from app.braille.engine import BrailleEngine
from app.exercises.base import Exercise, symbol_key_for
from app.exercises.types import (
    EXERCISE_REGISTRY,
    DictationExercise,
    ErrorCorrectionExercise,
    IdentifyExercise,
    LearnExercise,
    ListeningExercise,
    MatchExercise,
    MultipleChoiceExercise,
    ReadExercise,
    SpeedExercise,
    WriteExercise,
    build_exercise,
    generate_exercises,
)

#: One payload per type, each with the answer the exercise is looking for.
PAYLOADS: dict[str, dict[str, object]] = {
    "learn": {"type": "learn", "symbol": "a", "explanation": "First letter."},
    "identify": {"type": "identify", "symbol": "a", "choices": ["b", "c"]},
    "read": {"type": "read", "text": "ab", "solution": "ab"},
    "write": {"type": "write", "text": "ab"},
    "match": {"type": "match", "symbol": "a", "choices": ["1-2", "1-2-3"]},
    "multiple_choice": {
        "type": "multiple_choice",
        "text": "ab",
        "choices": ["ab", "cd"],
        "answer": 0,
    },
    "listening": {"type": "listening", "text": "ab", "audio_text": "ab"},
    "dictation": {"type": "dictation", "text": "ab"},
    "error_correction": {
        "type": "error_correction",
        "text": "ab",
        "wrong": [[1], [1, 3]],
        "solution": [[1], [1, 2]],
    },
    "speed": {"type": "speed", "text": "ab", "limit": 30},
}

ALL_TYPES = sorted(PAYLOADS)


def make(type_name: str, engine: BrailleEngine) -> Exercise:
    return build_exercise(dict(PAYLOADS[type_name]), engine)


class TestRegistry:
    def test_every_type_is_registered(self) -> None:
        assert sorted(EXERCISE_REGISTRY) == ALL_TYPES

    def test_type_name_matches_the_registry_key(self) -> None:
        # Enforced at import time too; this pins the contract for readers.
        for key, cls in EXERCISE_REGISTRY.items():
            assert cls.type_name == key

    def test_unknown_type_is_rejected(self, ueb: BrailleEngine) -> None:
        with pytest.raises(ValueError):
            build_exercise({"type": "telepathy"}, ueb)

    def test_missing_type_is_rejected(self, ueb: BrailleEngine) -> None:
        with pytest.raises(ValueError):
            build_exercise({}, ueb)

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_registry_metadata_is_sane(self, type_name: str) -> None:
        cls = EXERCISE_REGISTRY[type_name]
        assert cls.type_name == type_name
        assert issubclass(cls, Exercise)
        assert cls.ANSWER_KIND is not None


class TestGrading:
    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_the_expected_answer_grades_correct(self, type_name: str, ueb: BrailleEngine) -> None:
        exercise = make(type_name, ueb)
        result = exercise.check(exercise.expected_answer)
        assert result.correct, f"{type_name} rejected its own answer: {result.message_key}"

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_a_wrong_answer_is_not_correct(self, type_name: str, ueb: BrailleEngine) -> None:
        if type_name == "learn":
            pytest.skip("a learn step is a demonstration and is never graded")
        exercise = make(type_name, ueb)
        assert not exercise.check("zzz not the answer").correct

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_grading_is_repeatable(self, type_name: str, ueb: BrailleEngine) -> None:
        exercise = make(type_name, ueb)
        first = exercise.check(exercise.expected_answer)
        second = exercise.check(exercise.expected_answer)
        assert first.correct == second.correct

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_blank_answers_are_never_correct(self, type_name: str, ueb: BrailleEngine) -> None:
        # A blank submission used to compare equal to a blank expected answer
        # and be graded correct, which would let a learner pass by pressing
        # Enter.
        exercise = make(type_name, ueb)
        for blank in ("", "   ", "\t", None):
            assert not exercise.check(blank).correct

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_unreadable_answers_give_feedback_not_an_error(
        self, type_name: str, ueb: BrailleEngine
    ) -> None:
        if type_name == "learn":
            pytest.skip("a learn step is a demonstration and is never graded")
        # Letters typed into a "write the dots" field must produce feedback, not
        # a ValueError escaping the grading call.
        exercise = make(type_name, ueb)
        result = exercise.check("qqq")
        assert not result.correct
        assert result.message_key

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_results_name_a_translation_key(self, type_name: str, ueb: BrailleEngine) -> None:
        exercise = make(type_name, ueb)
        for given in (exercise.expected_answer, "wrong"):
            result = exercise.check(given)
            assert result.message_key.strip()
            assert result.message_key.startswith("feedback.")


class TestAccessibility:
    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_every_exercise_has_an_accessible_label(self, type_name: str, ueb: BrailleEngine) -> None:
        exercise = make(type_name, ueb)
        assert exercise.accessible_label().strip()
        assert exercise.question_key.strip()
        assert exercise.spoken_prompt().strip()

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_the_label_names_the_type(self, type_name: str, ueb: BrailleEngine) -> None:
        label = make(type_name, ueb).accessible_label()
        assert type_name in label or type_name.replace("_", " ") in label

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_symbol_keys_are_never_empty(self, type_name: str, ueb: BrailleEngine) -> None:
        key = make(type_name, ueb).symbol_key()
        assert key
        assert key.split(":", 1)[0] == type_name

    @pytest.mark.parametrize("type_name", ALL_TYPES)
    def test_solution_cells_are_usable(self, type_name: str, ueb: BrailleEngine) -> None:
        cells = make(type_name, ueb).solution_cells()
        assert isinstance(cells, tuple)


class TestTypeSpecificBehaviour:
    def test_write_ignores_dot_order(self, ueb: BrailleEngine) -> None:
        exercise = WriteExercise({"type": "write", "text": "ab", "solution": [[1, 2], [1]]}, ueb)
        assert exercise.check("1-2 1").correct
        # A compact digit run is one cell, so its dot order cannot matter.
        assert exercise.check("12 1").correct
        assert not exercise.check("1 1").correct

    def test_write_expected_answer_is_dot_numbers(self, ueb: BrailleEngine) -> None:
        # A cell-answer type must not hand the UI the print text as its answer.
        assert WriteExercise({"type": "write", "text": "ab"}, ueb).expected_answer == "1 1-2"

    def test_error_correction_reports_the_wrong_dots(self, ueb: BrailleEngine) -> None:
        exercise = ErrorCorrectionExercise(
            {"type": "error_correction", "text": "ab", "wrong": [[1], [1, 3]], "solution": [[1], [1, 2]]},
            ueb,
        )
        assert exercise.check(exercise.expected_answer).correct
        wrong = exercise.check("1 1-3")
        assert not wrong.correct
        assert "extra 3" in wrong.describe_difference()

    def test_multiple_choice_grades_the_expected_text(self, ueb: BrailleEngine) -> None:
        exercise = MultipleChoiceExercise(
            {"type": "multiple_choice", "text": "ab", "choices": ["ab", "cd"]}, ueb
        )
        assert exercise.check("ab").correct
        assert not exercise.check("cd").correct

    def test_multiple_choice_ignores_padding(self, ueb: BrailleEngine) -> None:
        exercise = MultipleChoiceExercise(
            {"type": "multiple_choice", "text": "ab", "choices": ["ab", "cd"]}, ueb
        )
        assert exercise.check("  ab  ").correct

    def test_multiple_choice_respects_capitals(self, ueb: BrailleEngine) -> None:
        # A capital letter is a different cell once the indicator is counted.
        exercise = MultipleChoiceExercise(
            {"type": "multiple_choice", "text": "ab", "choices": ["ab", "cd"]}, ueb
        )
        assert not exercise.check("AB").correct

    def test_multiple_choice_falls_back_to_the_answer_index(self, ueb: BrailleEngine) -> None:
        # With no symbol or text the ``answer`` key names the correct choice.
        exercise = MultipleChoiceExercise(
            {"type": "multiple_choice", "choices": ["ab", "cd"], "answer": "cd"}, ueb
        )
        assert exercise.expected_answer == "cd"
        assert exercise.check("cd").correct

    def test_multiple_choice_options_come_from_choices(self, ueb: BrailleEngine) -> None:
        exercise = MultipleChoiceExercise(
            {"type": "multiple_choice", "text": "ab", "choices": ["ab", "cd"]}, ueb
        )
        assert [value for value, _ in exercise.options] == ["ab", "cd"]

    def test_match_grades_the_correct_cell(self, ueb: BrailleEngine) -> None:
        exercise = MatchExercise(PAYLOADS["match"], ueb)
        assert exercise.check("1").correct
        assert not exercise.check("1-2").correct

    def test_match_without_choices_still_offers_decoys(self, ueb: BrailleEngine) -> None:
        # A one-option radio group is passable without reading anything.
        exercise = MatchExercise({"type": "match", "symbol": "a"}, ueb)
        options = exercise.options
        assert len(options) >= 2
        assert options[0][0] == "1"
        assert len({value for value, _ in options}) == len(options)

    def test_match_options_are_deterministic(self, ueb: BrailleEngine) -> None:
        payload = {"type": "match", "symbol": "a"}
        assert MatchExercise(payload, ueb).options == MatchExercise(payload, ueb).options

    def test_listening_exposes_speech_text(self, ueb: BrailleEngine) -> None:
        assert ListeningExercise(PAYLOADS["listening"], ueb).audio_text.strip()
        assert ListeningExercise(PAYLOADS["listening"], ueb).spoken_prompt().strip()

    def test_dictation_prompts_from_braille(self, ueb: BrailleEngine) -> None:
        exercise = DictationExercise(PAYLOADS["dictation"], ueb)
        assert exercise.question_key.strip()
        # The learner types dots, not the spoken word.
        assert exercise.check("1 1-2").correct
        assert not exercise.check("ab").correct

    def test_speed_reports_the_outcome(self, ueb: BrailleEngine) -> None:
        exercise = SpeedExercise(PAYLOADS["speed"], ueb)
        assert exercise.check("ab").correct
        assert exercise.check("nope").message_key

    def test_learn_shows_the_explanation(self, ueb: BrailleEngine) -> None:
        exercise = LearnExercise(PAYLOADS["learn"], ueb)
        assert exercise.check("a").correct
        assert exercise.explanation


class TestSymbolKeys:
    def test_keys_are_namespaced_by_type(self) -> None:
        assert symbol_key_for("identify", "a") == "identify:a"
        assert symbol_key_for("write", "a") == "write:a"

    def test_keys_ignore_surrounding_and_repeated_whitespace(self) -> None:
        # Otherwise " a " typed in the UI and "a" from a content file would be
        # two review items and coverage would never add up.
        assert symbol_key_for("identify", "  a  ") == symbol_key_for("identify", "a")
        assert symbol_key_for("identify", "a  b") == symbol_key_for("identify", "a b")

    def test_case_is_significant(self) -> None:
        assert symbol_key_for("identify", "A") != symbol_key_for("identify", "a")

    def test_a_blank_symbol_still_produces_a_key(self) -> None:
        # Better a slightly odd key than an empty one: an empty key silently
        # drops the item from coverage and the review queue.
        assert symbol_key_for("identify", "")


class TestGeneration:
    def test_generation_covers_the_symbols(self, ueb: BrailleEngine) -> None:
        generated = generate_exercises(["a", "b"], ueb, level="grade1", seed=0)
        assert generated
        assert all(item["type"] in EXERCISE_REGISTRY for item in generated)

    def test_generation_is_deterministic_for_a_seed(self, ueb: BrailleEngine) -> None:
        first = generate_exercises(["a", "b", "c"], ueb, level="grade1", seed=7)
        second = generate_exercises(["a", "b", "c"], ueb, level="grade1", seed=7)
        assert first == second

    def test_generated_payloads_build(self, ueb: BrailleEngine) -> None:
        for payload in generate_exercises(["a", "b"], ueb, level="grade1", seed=0):
            assert build_exercise(dict(payload), ueb) is not None

    def test_generation_covers_every_symbol(self, ueb: BrailleEngine) -> None:
        generated = generate_exercises(["a", "b", "c", "d"], ueb, level="grade1", seed=0)
        covered = {payload.get("symbol") for payload in generated}
        assert {"a", "b", "c", "d"} <= covered

    def test_generation_only_produces_generatable_types(self, ueb: BrailleEngine) -> None:
        # The generatable flag is the contract between the generator and the
        # types: anything False needs authored content, so asking for a lot of
        # it must not produce exercises of that type.
        generated = generate_exercises(
            ["a", "b", "c", "d", "e", "f"],
            ueb,
            level="grade1",
            seed=0,
            identify_count=4,
            read_count=3,
            write_count=3,
            dictation_count=3,
        )
        for payload in generated:
            assert EXERCISE_REGISTRY[payload["type"]].generatable, payload["type"]
