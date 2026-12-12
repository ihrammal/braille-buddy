"""Exercise contract shared by every exercise type.

An exercise is a small, immutable, testable object.  It knows:

* what to ask (``question_key`` plus arguments, translated by the UI);
* what the expected answer is (``expected_answer`` / ``solution_cells``);
* how to grade a response (``check``);
* what to say afterwards (``ExerciseResult``).

The UI never grades anything itself, and no exercise type knows anything about
Qt.  This is what allows the same engine to drive a desktop screen, a test, and
later a different front end.
"""

from __future__ import annotations

import functools
import logging
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar, Sequence

from app.braille.cell import BrailleCell
from app.braille.engine import BrailleEngine
from app.utils.errors import BrailleBuddyError
from app.utils.text import normalise_text, strip_diacritics

_LOG = logging.getLogger(__name__)

__all__ = [
    "Exercise",
    "ExerciseResult",
    "AnswerKind",
    "normalise_answer",
    "cells_to_text",
    "text_to_cells",
    "symbol_key_for",
]


class AnswerKind:
    """What kind of widget an exercise needs."""

    NONE = "none"          #: a Continue button, no answer
    TEXT = "text"          #: a text field or a choice list of print symbols
    CELLS = "cells"        #: the six-key / dot-pattern input widget
    SELECT = "select"      #: a list of Braille options to pick from


def normalise_answer(value: Any) -> str:
    """Normalise typed text for comparison.

    Arabic diacritics within words, tatweel, surrounding whitespace and runs
    of whitespace are ignored. Standalone Arabic marks are preserved so a
    diacritic exercise cannot accept blank input or a different mark.
    Case is *not* ignored: a capital letter is a different Braille
    cell once the capital indicator is counted, and Arabic letters differ by
    their diacritics, so folding case would accept answers the learner did not
    give.  Punctuation is not stripped either: ``.`` and ``,`` are different
    cells.
    """
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    text = normalise_text(text).strip()
    if text and all("\u064b" <= char <= "\u0652" or char.isspace() for char in text):
        return "".join(text.split())
    text = strip_diacritics(text)
    return " ".join(text.split())


def cells_to_text(cells: Sequence[Sequence[int]]) -> str:
    """Render cells as a compact ``1-2-4 15`` string (also what a screen reader reads).

    Extended cells are accepted because a display string has to be able to
    describe whatever the data holds, including the eight-dot placeholder used
    for a symbol that has no known mapping.
    """
    # A Braille blank is an actual cell in full source transcriptions. Keep an
    # explicit U+2800 marker so the displayed answer round-trips through the
    # parser instead of silently losing word/equation spacing.
    return " ".join(BrailleCell(cell, allow_extended=True).display if cell else "\u2800" for cell in cells)


def symbol_key_for(exercise_type: str, subject: str) -> str:
    """Build the canonical key used for coverage scoring and spaced review.

    Coverage is the ratio of *taught* symbols the learner has answered, and the
    review queue is keyed by symbol, so both must derive the key the same way.
    An answered exercise contributes its key via
    :attr:`Exercise.symbol_key`; a lesson contributes the keys of the symbols
    it teaches via this function.  The exercise type is part of the key so that
    the same character practised as ``identify:a`` and as ``write:a`` counts as
    two distinct items, which is what a teacher means by "I still cannot write a".

    The subject is stripped and its whitespace collapsed so the same symbol
    typed as ``" a "`` and written in a content file as ``"a"`` share one key;
    without that they would appear as two separate review items and coverage
    would never add up.  Case is preserved because capitals are significant in
    UEB and Arabic Braille distinguishes joined forms by their diacritics.
    """
    canonical = " ".join(str(subject).split())
    return f"{exercise_type}:{canonical}" if canonical else exercise_type


def _has_answer_content(given: Any) -> bool:
    """Whether *given* holds anything a learner could have typed.

    Whitespace-only text and empty sequences count as no answer, so a blank
    submission is graded wrong rather than compared against a blank expected
    answer.
    """
    if given is None:
        return False
    if isinstance(given, str):
        return bool(normalise_answer(given))
    if isinstance(given, (list, tuple, set, frozenset)):
        return bool(given)
    return True


def text_to_cells(text: str) -> list[tuple[int, ...]]:
    """Parse ``"1-2-4 15"`` or a run of Braille characters into cells.

    Extended dots are accepted so that a cell the standard leaves unmapped can
    still be shown to the learner and typed back by them; rejecting dot 7 here
    would make such an exercise impossible to answer.
    """
    from app.braille.patterns import is_braille_char

    cells: list[tuple[int, ...]] = []
    buffer: list[str] = []
    for char in text.strip():
        if is_braille_char(char):
            if buffer:
                cells.append(BrailleCell.parse("".join(buffer), allow_extended=True).dots)
                buffer = []
            cells.append(BrailleCell.from_unicode(char, allow_extended=True).dots)
        elif char.isspace():
            if buffer:
                cells.append(BrailleCell.parse("".join(buffer), allow_extended=True).dots)
                buffer = []
        else:
            buffer.append(char)
    if buffer:
        cells.append(BrailleCell.parse("".join(buffer), allow_extended=True).dots)
    return cells


@dataclass(frozen=True, slots=True)
class ExerciseResult:
    """The graded outcome of one exercise."""

    correct: bool
    message_key: str = ""
    message_args: dict[str, Any] = field(default_factory=dict)
    expected_display: str = ""
    given_display: str = ""
    cells_given: tuple[tuple[int, ...], ...] = ()
    cells_expected: tuple[tuple[int, ...], ...] = ()
    missing_dots: tuple[int, ...] = ()
    extra_dots: tuple[int, ...] = ()

    @property
    def is_correct(self) -> bool:
        """Convenience alias for :attr:`correct`."""
        return self.correct

    def describe_difference(self) -> str:
        """Return ``"dots 1-2-4"``-style detail for incorrect cell answers."""
        parts: list[str] = []
        if self.missing_dots:
            parts.append("missing " + "-".join(str(d) for d in self.missing_dots))
        if self.extra_dots:
            parts.append("extra " + "-".join(str(d) for d in self.extra_dots))
        return ", ".join(parts)

    @classmethod
    def correct_result(cls, expected: str, given: str = "") -> "ExerciseResult":
        """Build a successful result."""
        return cls(
            correct=True,
            message_key="feedback.correct",
            expected_display=expected,
            given_display=given or expected,
        )

    @classmethod
    def incorrect(cls, expected: str, given: str, *, key: str = "feedback.incorrect", **args: Any) -> "ExerciseResult":
        """Build a failed result with the expected answer attached."""
        return cls(
            correct=False,
            message_key=key,
            message_args=args,
            expected_display=expected,
            given_display=given,
        )


class Exercise(ABC):
    """Base class for every exercise type.

    Args:
        payload: One entry from a lesson's ``exercises`` list.
        engine: The Braille engine for the lesson's language, used to derive
            cells when the content file does not spell them out.
    """

    type_name: ClassVar[str] = ""
    #: Widget kind needed by this type.  Exposed through :attr:`answer_kind`.
    ANSWER_KIND: ClassVar[str] = AnswerKind.TEXT
    #: Whether the engine may generate a graded question from the lesson symbol
    #: list when the content file does not define an explicit exercise.
    generatable: ClassVar[bool] = True

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Wrap every subclass ``check`` with the shared answer guard.

        Two failures are impossible to fix in the individual types because each
        one re-implements ``check``:

        * a blank submission compared equal to a blank expected answer, so
          submitting nothing was graded *correct*;
        * unparseable cell input (letters typed into a "write the dots" field)
          raised ``ValueError`` out of the grading call instead of producing
          feedback.

        Wrapping here means a new exercise type inherits the behaviour.
        """
        super().__init_subclass__(**kwargs)
        inner = cls.__dict__.get("check")
        if inner is None or getattr(inner, "_answer_guarded", False):
            return

        @functools.wraps(inner)
        def guarded(self: "Exercise", given: Any) -> ExerciseResult:
            if not _has_answer_content(given):
                return ExerciseResult.incorrect(self.expected_answer, "", key="feedback.blank")
            try:
                return inner(self, given)
            except (ValueError, BrailleBuddyError) as exc:
                _LOG.warning("Unreadable answer for exercise %s: %s", self.id, exc)
                return ExerciseResult.incorrect(
                    self.expected_answer, normalise_answer(given), key="feedback.unreadable"
                )

        guarded._answer_guarded = True  # type: ignore[attr-defined]
        cls.check = guarded  # type: ignore[assignment]

    def __init__(self, payload: dict[str, Any], engine: BrailleEngine | None = None) -> None:
        self._payload = dict(payload)
        self._engine = engine
        self._id = str(payload.get("id", "")) or f"{self.type_name}-auto"
        self._symbol = str(payload.get("symbol", ""))
        self._text = str(payload.get("text", ""))
        self._explanation = str(payload.get("explanation", ""))
        self._audio_text = str(payload.get("audio_text", ""))
        self._difficulty = int(payload.get("difficulty", 1) or 1)
        self._hints: tuple[str, ...] = tuple(str(h) for h in payload.get("hints", []) or [])
        self._optional = bool(payload.get("optional", False))
        self._exercised_symbol_key = str(payload.get("symbol_key", ""))

    # -------------------------------------------------------------- metadata
    @property
    def id(self) -> str:
        """Stable identifier of this exercise inside its lesson."""
        return self._id

    @property
    def type(self) -> str:
        """The exercise type name, e.g. ``"identify"``."""
        return self.type_name

    @property
    def payload(self) -> dict[str, Any]:
        """The raw content this exercise was built from."""
        return dict(self._payload)

    @property
    def symbol(self) -> str:
        """The print symbol the exercise is about (may be empty)."""
        return self._symbol

    @property
    def text(self) -> str:
        """The print text the exercise is about (may be empty)."""
        return self._text

    @property
    def difficulty(self) -> int:
        """Author-assigned difficulty, 1 (easiest) upwards."""
        return self._difficulty

    @property
    def optional(self) -> bool:
        """Optional exercises never block completion."""
        return self._optional

    @property
    def explanation(self) -> str:
        """Explanation shown after answering."""
        return self._explanation

    @property
    def audio_text(self) -> str:
        """What the Listen button should speak."""
        return self._audio_text

    def hint(self, index: int = 0) -> str:
        """Return the *index*-th hint, or an empty string."""
        if 0 <= index < len(self._hints):
            return self._hints[index]
        return ""

    @property
    def hint_count(self) -> int:
        """How many hints this exercise offers."""
        return len(self._hints)

    # ---------------------------------------------------------------- prompt
    @property
    @abstractmethod
    def question_key(self) -> str:
        """Translation key of the question to display and announce."""

    @property
    def question_args(self) -> dict[str, Any]:
        """Placeholders for :attr:`question_key`."""
        return {}

    @property
    def question_override(self) -> str:
        """A verbatim question supplied by the content file, if any.

        Every question normally comes from a translation key plus arguments so
        that the wording can be translated and announced consistently.  Some
        exercises have nothing a key could be filled with: a foundational
        exercise names no symbol and no print text, so the arguments would all
        be empty and the learner would be shown "Which letter uses dots …?"
        with the dots missing.  For those, the content file writes the
        question itself.  It replaces the question line only - ``prompt``
        still feeds the multiple-choice wording - so nothing that works today
        changes.
        """
        return str(self._payload.get("question", "") or "")

    @property
    @abstractmethod
    def expected_answer(self) -> str:
        """The expected answer in a form a learner can hear or read."""

    @property
    def answer_kind(self) -> str:
        """Widget kind this exercise needs."""
        return self.ANSWER_KIND

    @property
    def options(self) -> tuple[tuple[str, str], ...]:
        """``(value, display)`` pairs for a selection widget, if any."""
        return ()

    def solution_cells(self) -> tuple[tuple[int, ...], ...]:
        """Expected cells for cell-based exercises."""
        return ()

    def symbol_key(self) -> str:
        """A stable review key for the symbol this exercise teaches."""
        if self._exercised_symbol_key:
            return self._exercised_symbol_key
        return symbol_key_for(self.type, self._symbol or self._text or self._id)

    def accessible_label(self) -> str:
        """One-line description used as the accessible name of the prompt widget."""
        return f"{self.type_name}: {self._subject_label() or self._id}".strip()

    def _subject_label(self, subject: str | None = None) -> str:
        if subject is None:
            subject = self._symbol or self._text
        if subject and all("\u064b" <= char <= "\u0652" for char in subject) and self._engine is not None:
            entry = self._engine.usable_entry_for(subject)
            if entry is not None and entry.name:
                return entry.name
        return subject

    # ----------------------------------------------------------------- logic
    @abstractmethod
    def check(self, given: Any) -> ExerciseResult:
        """Grade a response."""

    # ------------------------------------------------------------------ misc
    def spoken_prompt(self) -> str:
        """What to speak for this exercise (overridden by audio types)."""
        return self._subject_label() or self.question_override

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<{type(self).__name__} id={self._id!r}>"

    # ------------------------------------------------------------- utilities
    def _engine_required(self) -> BrailleEngine:
        if self._engine is None:
            from app.utils.errors import BrailleBuddyError

            raise BrailleBuddyError(
                "This exercise needs a Braille engine but none was supplied",
                message_key="error.missingStandard",
                detail=self._id,
            )
        return self._engine

    def _cells_for_text(self, text: str, *, level: str = "grade1") -> tuple[tuple[int, ...], ...]:
        engine = self._engine_required()
        return engine.convert(text, level=level).cells
