"""The ten exercise types.

Every type is a small class that subclasses :class:`~app.exercises.base.Exercise`.
Registering a new type is one line in :data:`EXERCISE_REGISTRY`; content files
may then use it immediately.

Answer normalisation and grading rules live here, never in the UI, so a blind
and a sighted learner are graded by exactly the same code.
"""

from __future__ import annotations

import random
from typing import Any, Final, Sequence

from app.braille.cell import BrailleCell
from app.braille.engine import BrailleEngine
from app.exercises.base import (
    AnswerKind,
    Exercise,
    ExerciseResult,
    cells_to_text,
    normalise_answer,
    text_to_cells,
)
from app.standards.models import SymbolEntry
from app.utils.errors import BrailleBuddyError
from app.utils.logging_setup import get_logger

_LOG = get_logger(__name__)

__all__ = [
    "LearnExercise",
    "IdentifyExercise",
    "ReadExercise",
    "WriteExercise",
    "MatchExercise",
    "MultipleChoiceExercise",
    "ListeningExercise",
    "DictationExercise",
    "ErrorCorrectionExercise",
    "SpeedExercise",
    "EXERCISE_REGISTRY",
    "build_exercise",
    "generate_exercises",
]


# --------------------------------------------------------------------- Learn
class LearnExercise(Exercise):
    """Introduce a symbol.  Not graded - the learner presses Continue."""

    type_name = "learn"
    generatable = False
    ANSWER_KIND = AnswerKind.NONE

    @property
    def question_key(self) -> str:
        return "exercise.learn.learnAbout"

    @property
    def question_args(self) -> dict[str, Any]:
        entry = self._entry()
        return {
            "symbol": self._symbol or self._text,
            "name": entry.name if entry else "",
            "dots": self._dot_summary(),
        }

    @property
    def expected_answer(self) -> str:
        return self._symbol or self._text

    def check(self, given: Any) -> ExerciseResult:
        """A Learn exercise is always accepted."""
        return ExerciseResult.correct_result(self.expected_answer)

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        return self._cells_for_text(self._symbol or self._text)

    def _entry(self) -> SymbolEntry | None:
        if self._engine is None:
            return None
        return self._engine.usable_entry_for(self._symbol)

    def _dot_summary(self) -> str:
        cells = self.solution_cells()
        if not cells:
            return ""
        return "; ".join(BrailleCell(cell, allow_extended=True).as_speech_pattern() for cell in cells if cell)


# ------------------------------------------------------------------ Identify
class IdentifyExercise(Exercise):
    """Show a Braille cell and ask which print character it is."""

    type_name = "identify"
    ANSWER_KIND = AnswerKind.TEXT

    @property
    def question_key(self) -> str:
        return "exercise.identify.identifyCell"

    @property
    def question_args(self) -> dict[str, Any]:
        return {"dots": self._dot_summary()}

    @property
    def expected_answer(self) -> str:
        return self._symbol or self._text

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        explicit = self._payload.get("solution")
        if explicit:
            return tuple(_parse_cell_spec(item) for item in explicit)
        return self._cells_for_text(self._symbol or self._text)

    def check(self, given: Any) -> ExerciseResult:
        return ExerciseResult(
            correct=normalise_answer(given) == normalise_answer(self.expected_answer),
            message_key="feedback.identifyResult",
            message_args={"expected": self.expected_answer},
            expected_display=self.expected_answer,
            given_display=normalise_answer(given),
            cells_expected=self.solution_cells(),
        )

    def _dot_summary(self) -> str:
        return "; ".join(
            BrailleCell(cell, allow_extended=True).as_speech_pattern() for cell in self.solution_cells() if cell
        )


# ---------------------------------------------------------------------- Read
class ReadExercise(Exercise):
    """Present Braille and ask for the print text."""

    type_name = "read"
    ANSWER_KIND = AnswerKind.TEXT

    @property
    def question_key(self) -> str:
        return "exercise.read.readBraille"

    @property
    def question_args(self) -> dict[str, Any]:
        return {"text": self._text or self._symbol}

    @property
    def expected_answer(self) -> str:
        return self._text or self._symbol

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        return self._cells_for_text(self.expected_answer)

    def check(self, given: Any) -> ExerciseResult:
        return ExerciseResult(
            correct=normalise_answer(given) == normalise_answer(self.expected_answer),
            message_key="feedback.readResult",
            message_args={"expected": self.expected_answer},
            expected_display=self.expected_answer,
            given_display=normalise_answer(given),
            cells_expected=self.solution_cells(),
        )


# --------------------------------------------------------------------- Write
class WriteExercise(Exercise):
    """Give print text and ask the learner to type the Braille cells."""

    type_name = "write"
    ANSWER_KIND = AnswerKind.CELLS

    @property
    def question_key(self) -> str:
        return "exercise.write.writeFullBraille" if self._payload.get("include_indicators") else "exercise.write.writeBraille"

    @property
    def question_args(self) -> dict[str, Any]:
        return {"text": self._subject_label(self._text or self._symbol)}

    @property
    def expected_answer(self) -> str:
        """The dot numbers the learner should type, e.g. ``"1 1-2"``.

        A cell-answer type grades against *cells*, so returning the print text
        here made ``check(expected_answer)`` unparseable and the UI would have
        shown the answer in the wrong notation.
        """
        return cells_to_text(self.solution_cells())

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        explicit = self._payload.get("solution")
        if explicit:
            return tuple(_parse_cell_spec(item) for item in explicit)
        if self._engine is None:
            return ()
        if self._payload.get("include_indicators"):
            return self._engine.convert(self._text or self._symbol).cells
        # Bare cells, no indicators: the learner types the cells for the text,
        # not the capital or number indicator that a full transcription needs.
        return self._engine.convert_characters(self._text or self._symbol)

    def check(self, given: Any) -> ExerciseResult:
        expected = self.solution_cells()
        produced = _coerce_cells(given)
        correct, missing, extra = _compare_cells(produced, expected,
            preserve_blanks=bool(self._payload.get('reference_entry_id')))
        return ExerciseResult(
            correct=correct,
            message_key="feedback.writeResult" if correct else "feedback.writeResultWrong",
            message_args={"expected": cells_to_text(expected)},
            expected_display=cells_to_text(expected),
            given_display=cells_to_text(produced),
            cells_given=tuple(produced),
            cells_expected=expected,
            missing_dots=missing,
            extra_dots=extra,
        )


# --------------------------------------------------------------------- Match
class MatchExercise(Exercise):
    """Match a print symbol to one of several Braille cells.

    The learner is shown one print symbol and a short list of Braille cells as
    a keyboard-navigable radio group.  A future drag-and-drop matching board
    can be added on top of :attr:`options` without touching the engine.
    """

    type_name = "match"
    ANSWER_KIND = AnswerKind.SELECT

    @property
    def question_key(self) -> str:
        return "exercise.match.matchSymbol"

    @property
    def question_args(self) -> dict[str, Any]:
        return {"symbol": self._symbol or self._text}

    @property
    def expected_answer(self) -> str:
        """The cell the learner must pick, e.g. ``"1"``."""
        return cells_to_text(self.solution_cells())

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        explicit = self._payload.get("solution")
        if explicit:
            return tuple(_parse_cell_spec(item) for item in explicit)
        return self._cells_for_text(self._symbol or self._text)

    @property
    def options(self) -> tuple[tuple[str, str], ...]:
        """``(cell text, display)`` pairs; the correct one is included.

        A content file may list ``choices`` explicitly.  When it does not, the
        distractors are drawn from the same standard's entry pool: a match
        exercise with only the correct cell would render as a one-option radio
        group, which a learner can pass without reading anything.
        """
        expected = self.solution_cells()
        expected_text = cells_to_text(expected)
        options: list[tuple[str, str]] = [(expected_text, expected_text)]
        declared = [_parse_cell_spec(item) for item in (self._payload.get("choices") or [])]
        if not declared:
            declared = self._distractors(expected)
        for cells in declared:
            text = cells_to_text(cells)
            if text and text not in {value for value, _ in options}:
                options.append((text, text))
        return tuple(options)

    def _distractors(self, expected: tuple[tuple[int, ...], ...], *, count: int = 3) -> list[tuple[tuple[int, ...], ...]]:
        """Return *count* single-cell decoys from the standard, deterministically.

        Deterministic rather than random so a lesson always presents the same
        options and the UI can be tested.
        """
        try:
            engine = self._engine_required()
        except BrailleBuddyError:
            return []
        expected_text = cells_to_text(expected)
        seen = {expected_text}
        pool: list[tuple[tuple[int, ...], ...]] = []
        for entry in engine.entry_pool():
            if len(entry.cells) != 1 or not entry.symbol:
                continue
            text = cells_to_text(entry.cells)
            if text in seen:
                continue
            seen.add(text)
            pool.append(entry.cells)
        return pool[:count]

    def check(self, given: Any) -> ExerciseResult:
        expected = cells_to_text(self.solution_cells())
        produced = cells_to_text(_coerce_cells(given)) if not isinstance(given, str) else normalise_answer(given)
        return ExerciseResult(
            correct=normalise_answer(produced) == normalise_answer(expected),
            message_key="feedback.matchResult",
            message_args={"expected": expected},
            expected_display=expected,
            given_display=produced,
        )


# -------------------------------------------------------- Multiple choice
class MultipleChoiceExercise(Exercise):
    """Offer several answers, at least one of which is correct."""

    type_name = "multiple_choice"
    generatable = False
    ANSWER_KIND = AnswerKind.SELECT

    @property
    def question_key(self) -> str:
        return "exercise.choice.chooseAnswer"

    @property
    def question_args(self) -> dict[str, Any]:
        return {"prompt": str(self._payload.get("prompt", ""))}

    @property
    def expected_answer(self) -> str:
        return self._symbol or self._text or str(self._payload.get("answer", ""))

    @property
    def options(self) -> tuple[tuple[str, str], ...]:
        return tuple((str(choice), str(choice)) for choice in self._payload.get("choices", []) or [])

    def check(self, given: Any) -> ExerciseResult:
        return ExerciseResult(
            correct=normalise_answer(given) == normalise_answer(self.expected_answer),
            message_key="feedback.choiceResult",
            message_args={"expected": self.expected_answer},
            expected_display=self.expected_answer,
            given_display=normalise_answer(given),
        )


# ---------------------------------------------------------------- Listening
class ListeningExercise(Exercise):
    """Speak a symbol and ask the learner to identify it."""

    type_name = "listening"
    generatable = False
    ANSWER_KIND = AnswerKind.TEXT

    @property
    def question_key(self) -> str:
        return "exercise.listening.listenAndIdentify"

    @property
    def question_args(self) -> dict[str, Any]:
        return {}

    @property
    def expected_answer(self) -> str:
        return self._symbol or self._text

    def spoken_prompt(self) -> str:
        return self._audio_text or self._symbol or self._text

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        return self._cells_for_text(self.expected_answer)

    def check(self, given: Any) -> ExerciseResult:
        return ExerciseResult(
            correct=normalise_answer(given) == normalise_answer(self.expected_answer),
            message_key="feedback.listeningResult",
            message_args={"expected": self.expected_answer},
            expected_display=self.expected_answer,
            given_display=normalise_answer(given),
        )


# ---------------------------------------------------------------- Dictation
class DictationExercise(Exercise):
    """Speak a word or sentence and let the learner type the Braille."""

    type_name = "dictation"
    ANSWER_KIND = AnswerKind.CELLS

    @property
    def question_key(self) -> str:
        return "exercise.dictation.typeBraille"

    @property
    def question_args(self) -> dict[str, Any]:
        return {}

    @property
    def expected_answer(self) -> str:
        """The dot numbers the learner should type."""
        return cells_to_text(self.solution_cells())

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        # Dictation grades exactly like a write exercise, so it must resolve the
        # same expected cells; inheriting the base default of () would have made
        # any cell answer correct.
        return WriteExercise.solution_cells(self)  # type: ignore[arg-type]

    def spoken_prompt(self) -> str:
        return self._audio_text or self.expected_answer

    def check(self, given: Any) -> ExerciseResult:
        return WriteExercise.check(self, given)  # type: ignore[arg-type]


# ------------------------------------------------------- Error correction
class ErrorCorrectionExercise(Exercise):
    """Show a deliberately wrong cell and ask the learner to correct it."""

    type_name = "error_correction"
    generatable = False
    ANSWER_KIND = AnswerKind.CELLS

    @property
    def question_key(self) -> str:
        return "exercise.errorCorrection.findAndFix"

    @property
    def expected_answer(self) -> str:
        """The corrected dot numbers the learner should type."""
        return cells_to_text(self.solution_cells())

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        explicit = self._payload.get("solution")
        if explicit:
            return tuple(_parse_cell_spec(item) for item in explicit)
        return self._cells_for_text(self._symbol or self._text)

    def wrong_cells(self) -> tuple[tuple[int, ...], ...]:
        """The intentionally incorrect cells shown to the learner."""
        explicit = self._payload.get("wrong")
        if explicit:
            return tuple(_parse_cell_spec(item) for item in explicit)
        expected = self.solution_cells()
        if not expected:
            return ()
        first = expected[0]
        # Drop the last dot, or add dot 6 when the cell is already a single dot.
        damaged = first[:-1] if len(first) > 1 else tuple(sorted({*first, 6}))
        return (damaged, *expected[1:])

    def check(self, given: Any) -> ExerciseResult:
        expected = self.solution_cells()
        produced = _coerce_cells(given)
        correct, missing, extra = _compare_cells(produced, expected)
        return ExerciseResult(
            correct=correct,
            message_key="feedback.writeResult" if correct else "feedback.correctionResult",
            message_args={"expected": cells_to_text(expected), "wrong": cells_to_text(self.wrong_cells())},
            expected_display=cells_to_text(expected),
            given_display=cells_to_text(produced),
            cells_given=tuple(produced),
            cells_expected=expected,
            missing_dots=missing,
            extra_dots=extra,
        )

    def accessible_label(self) -> str:
        wrong = cells_to_text(self.wrong_cells())
        return f"error correction, incorrect pattern {wrong}, correct it"


# -------------------------------------------------------------------- Speed
class SpeedExercise(Exercise):
    """A timed round over several items.  Timing is never compulsory.

    The exercise grades the same way as :class:`IdentifyExercise`; the time
    limit only adds pressure when the learner wants it, and the result always
    reports accuracy first.
    """

    type_name = "speed"
    generatable = False
    ANSWER_KIND = AnswerKind.TEXT

    @property
    def question_key(self) -> str:
        return "exercise.speed.quickIdentify"

    @property
    def question_args(self) -> dict[str, Any]:
        return {"seconds": int(self._payload.get("seconds", 30) or 30)}

    @property
    def expected_answer(self) -> str:
        return self._symbol or self._text

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        return self._cells_for_text(self.expected_answer)

    def check(self, given: Any) -> ExerciseResult:
        return ExerciseResult(
            correct=normalise_answer(given) == normalise_answer(self.expected_answer),
            message_key="feedback.speedResult",
            message_args={"expected": self.expected_answer},
            expected_display=self.expected_answer,
            given_display=normalise_answer(given),
        )


#: Type name -> class.  Add a new type here and content files may use it.
EXERCISE_REGISTRY: Final[dict[str, type[Exercise]]] = {
    "learn": LearnExercise,
    "identify": IdentifyExercise,
    "read": ReadExercise,
    "write": WriteExercise,
    "match": MatchExercise,
    "multiple_choice": MultipleChoiceExercise,
    "listening": ListeningExercise,
    "dictation": DictationExercise,
    "error_correction": ErrorCorrectionExercise,
    "speed": SpeedExercise,
}


def _check_registry() -> None:
    """Fail loudly at import time if a type's metadata is incomplete.

    An empty ``type_name`` once shipped silently: it made ``exercise.type``
    empty, which emptied the coverage/review key and left the accessible label
    with no type name.  Both are invisible in normal use, so they are checked
    here rather than trusted.
    """
    for name, cls in EXERCISE_REGISTRY.items():
        if cls.type_name != name:
            raise RuntimeError(
                f"exercise type {name!r} is implemented by {cls.__name__} whose "
                f"type_name is {cls.type_name!r}; they must match"
            )
        if not issubclass(cls, Exercise):  # pragma: no cover - defensive
            raise RuntimeError(f"exercise type {name!r} does not subclass Exercise")


_check_registry()


def build_exercise(payload: dict[str, Any], engine: BrailleEngine | None = None) -> Exercise:
    """Instantiate the exercise described by *payload*.

    Raises:
        ValueError: when the payload names an unknown exercise type.
    """
    exercise_type = str(payload.get("type", "")).strip()
    try:
        factory = EXERCISE_REGISTRY[exercise_type]
    except KeyError as exc:
        raise ValueError(
            f"Unknown exercise type {exercise_type!r}; known types: {sorted(EXERCISE_REGISTRY)}"
        ) from exc
    return factory(payload, engine)


# ------------------------------------------------------------- auto-generation
def generate_exercises(
    symbols: Sequence[str],
    engine: BrailleEngine,
    *,
    level: str = "grade1",
    seed: int | None = None,
    identify_count: int = 4,
    read_count: int = 2,
    write_count: int = 3,
    dictation_count: int = 0,
) -> list[dict[str, Any]]:
    """Build a balanced set of exercises from a lesson's symbol list.

    This is what lets a teacher write a lesson as little as a list of symbols
    and still get identification, reading and writing practice.  Explicit
    exercises in the content file always take precedence - the lesson screen
    only calls this when a lesson has no ``exercises`` array.

    Only types that declare ``generatable = True`` are produced.  The others
    need content the symbol list cannot supply: a multiple-choice question needs
    its distractors, a listening question needs something to speak, and a speed
    or error-correction drill needs a mistake to correct.
    """
    usable = [symbol for symbol in symbols if symbol]
    if not usable:
        return []
    counts = {
        "identify": max(0, identify_count),
        "read": max(0, read_count),
        "write": max(0, write_count),
        "dictation": max(0, dictation_count),
    }
    refused = sorted(name for name in counts if not EXERCISE_REGISTRY[name].generatable)
    if refused:
        _LOG.debug("generate_exercises skipped non-generatable types: %s", refused)
    identify_count = counts["identify"] if EXERCISE_REGISTRY["identify"].generatable else 0
    read_count = counts["read"] if EXERCISE_REGISTRY["read"].generatable else 0
    write_count = counts["write"] if EXERCISE_REGISTRY["write"].generatable else 0
    dictation_count = counts["dictation"] if EXERCISE_REGISTRY["dictation"].generatable else 0

    rng = random.Random(seed)
    pool = list(usable)
    rng.shuffle(pool)

    payloads: list[dict[str, Any]] = []
    for index, symbol in enumerate(pool[:identify_count]):
        payloads.append(
            {
                "id": f"auto-identify-{index + 1}",
                "type": "identify",
                "symbol": symbol,
                "difficulty": 1,
            }
        )
    if read_count and len(pool) >= 2:
        chunk_size = max(2, min(4, len(pool) // read_count or 2))
        for index in range(read_count):
            start = (index * chunk_size) % len(pool)
            chunk = pool[start : start + chunk_size] or pool[:chunk_size]
            payloads.append(
                {
                    "id": f"auto-read-{index + 1}",
                    "type": "read",
                    "text": " ".join(chunk),
                    "symbol": chunk[0],
                    "difficulty": 2,
                }
            )
    for index, symbol in enumerate(pool[:write_count]):
        payloads.append(
            {
                "id": f"auto-write-{index + 1}",
                "type": "write",
                "text": symbol,
                "symbol": symbol,
                "difficulty": 2,
            }
        )
    for index, symbol in enumerate(pool[:dictation_count]):
        payloads.append(
            {
                "id": f"auto-dictation-{index + 1}",
                "type": "dictation",
                "text": symbol,
                "symbol": symbol,
                "audio_text": symbol,
                "difficulty": 3,
            }
        )
    del level
    return payloads


# ------------------------------------------------------------------ utilities
def _parse_cell_spec(spec: Any) -> tuple[int, ...]:
    """Parse ``"1-2-4"``, ``"124"`` or a Braille character into dots."""
    if isinstance(spec, (list, tuple)):
        return BrailleCell([int(dot) for dot in spec], allow_extended=True).dots
    return BrailleCell.parse(str(spec), allow_extended=True).dots


def _coerce_cells(value: Any) -> list[tuple[int, ...]]:
    """Accept cells, a ``1-2-4 15`` string, or a list of either."""
    if value is None:
        return []
    if isinstance(value, str):
        return text_to_cells(value)
    result: list[tuple[int, ...]] = []
    for item in value:
        if isinstance(item, (list, tuple)):
            result.append(BrailleCell([int(dot) for dot in item], allow_extended=True).dots)
        else:
            result.append(_parse_cell_spec(item))
    return result


def _compare_cells(
    produced: Sequence[Sequence[int]], expected: Sequence[Sequence[int]], *, preserve_blanks: bool = False
) -> tuple[bool, tuple[int, ...], tuple[int, ...]]:
    """Compare cell sequences, returning ``(correct, missing dots, extra dots)``."""
    left = [tuple(sorted(cell)) for cell in produced if cell or preserve_blanks]
    right = [tuple(sorted(cell)) for cell in expected if cell or preserve_blanks]
    if left == right:
        return True, (), ()
    missing: list[int] = []
    extra: list[int] = []
    if len(left) == len(right):
        for got, want in zip(left, right):
            missing.extend(sorted(set(want) - set(got)))
            extra.extend(sorted(set(got) - set(want)))
    return False, tuple(missing), tuple(extra)
