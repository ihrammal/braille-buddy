"""The lesson engine.

A :class:`LessonSession` is the ordered playback of one lesson: its teaching
sections first, then its exercises.  The UI renders whatever step is current
and never needs to know whether a step is prose or a question.

The engine also owns the *policy* decisions that are not content:

* whether a lesson generates exercises automatically from its symbol list;
* which exercise types a level is allowed to use;
* what the learner is told at the end of a lesson.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Sequence

from app.braille.engine import BrailleEngine
from app.exercises.base import Exercise, symbol_key_for
from app.exercises.types import build_exercise, generate_exercises
from app.lessons.loader import ContentLibrary
from app.lessons.models import Lesson, LessonIndexEntry, LessonSection, MAPPING_FREE_CATEGORIES
from app.progress.tracker import ProgressTracker
from app.standards.models import Verification
from app.standards.policy import (
    DEVELOPMENT_POLICY,
    LessonSafetyReport,
    ReleaseClass,
    check_lesson_safety,
)
from app.standards.registry import StandardRegistry
from app.utils.errors import ContentError
from app.utils.logging_setup import get_logger

__all__ = [
    "LessonEngine",
    "LessonSession",
    "LessonStep",
    "StepKind",
    "TrackAvailability",
]

_LOG = get_logger("lessons.engine")


@dataclass(frozen=True, slots=True)
class TrackAvailability:
    """Whether a learning track can be taught, and why not when it cannot.

    ``reason`` is a stable key the UI turns into a localised sentence, rather
    than a sentence built here, so the message can be translated and so the
    logic stays testable without strings.
    """

    language: str
    category: str
    available: bool
    reason: str = ""
    detail: str = ""
    standard_id: str = ""
    usable_symbols: int = 0

    def describe(self) -> dict[str, object]:
        """Machine-readable form."""
        return {
            "language": self.language,
            "category": self.category,
            "available": self.available,
            "reason": self.reason,
            "detail": self.detail,
            "standard_id": self.standard_id,
            "usable_symbols": self.usable_symbols,
        }


def _describe_unavailable(standard, policy) -> str:
    """One sentence explaining why a dataset has nothing teachable."""
    if standard.is_sample:
        return (
            f"'{standard.id}' is a stand-in for a publication the project does not "
            "hold, so none of its rows may be taught."
        )
    blocked = sum(1 for entry in standard.iter_entries() if entry.is_blocked)
    return (
        f"'{standard.id}' has {blocked} row(s) that are placeholders, conflicting or "
        f"deprecated, so the '{policy.name}' policy has nothing to teach."
    )


class StepKind:
    """What a session step represents."""

    SECTION = "section"
    EXERCISE = "exercise"
    REVIEW = "review"
    ASSESSMENT = "assessment"


#: Exercise types that count towards lesson completion by default.
ASSESSMENT_TYPES: frozenset[str] = frozenset({"identify", "read", "write", "match", "multiple_choice", "error_correction", "dictation"})


@dataclass(frozen=True, slots=True)
class LessonStep:
    """One screen in a lesson."""

    kind: str
    index: int
    total: int
    section: LessonSection | None = None
    exercise: Exercise | None = None

    @property
    def is_exercise(self) -> bool:
        """Whether this step must be answered."""
        return self.exercise is not None

    @property
    def title(self) -> str:
        """A short label for the step, used in headings and announcements."""
        if self.exercise is not None:
            return self.exercise.type
        if self.section is not None:
            return self.section.title or self.section.kind
        return self.kind


class LessonSession:
    """The ordered steps of one lesson attempt."""

    def __init__(
        self,
        lesson: Lesson,
        engine: BrailleEngine,
        *,
        include_sections: bool = True,
        exercises: Sequence[Exercise] | None = None,
    ) -> None:
        self.lesson = lesson
        self.engine = engine
        self._exercises: list[Exercise] = list(exercises or self._build_exercises())
        self._sections: list[LessonSection] = list(lesson.sections) if include_sections else []
        self._steps: list[LessonStep] = []
        self._index = 0
        self._rebuild()

    # ------------------------------------------------------------------ build
    def _build_exercises(self) -> list[Exercise]:
        payloads: list[dict[str, Any]] = [dict(item) for item in self.lesson.exercise_payloads()]
        if not payloads and self.lesson.symbols:
            payloads = generate_exercises(self.lesson.symbols, self.engine, level=self.lesson.level)
        return [build_exercise(payload, self.engine) for payload in payloads]

    def _rebuild(self) -> None:
        steps: list[LessonStep] = []
        for section in self._sections:
            kind = StepKind.SECTION
            if section.kind == "review":
                kind = StepKind.REVIEW
            elif section.kind == "assessment":
                kind = StepKind.ASSESSMENT
            steps.append(LessonStep(kind=kind, index=0, total=0, section=section))
        for exercise in self._exercises:
            steps.append(LessonStep(kind=StepKind.EXERCISE, index=0, total=0, exercise=exercise))
        total = len(steps)
        self._steps = [
            LessonStep(
                kind=step.kind,
                index=position + 1,
                total=total,
                section=step.section,
                exercise=step.exercise,
            )
            for position, step in enumerate(steps)
        ]
        self._index = min(self._index, max(0, total - 1))

    # ------------------------------------------------------------ navigation
    @property
    def steps(self) -> tuple[LessonStep, ...]:
        """Every step in order."""
        return tuple(self._steps)

    @property
    def position(self) -> int:
        """Zero-based index of the current step."""
        return self._index

    @property
    def total(self) -> int:
        """Number of steps."""
        return len(self._steps)

    def current(self) -> LessonStep | None:
        """The step the learner is looking at."""
        if not self._steps:
            return None
        return self._steps[self._index]

    def current_exercise(self) -> Exercise | None:
        """The exercise at the current position, if any."""
        step = self.current()
        return step.exercise if step else None

    def next(self) -> LessonStep | None:
        """Advance one step and return the new one."""
        if self._index + 1 < len(self._steps):
            self._index += 1
            return self._steps[self._index]
        return None

    def back(self) -> LessonStep | None:
        """Go back one step and return the new one."""
        if self._index > 0:
            self._index -= 1
            return self._steps[self._index]
        return None

    def go_to(self, position: int) -> LessonStep | None:
        """Jump to an absolute step index."""
        if 0 <= position < len(self._steps):
            self._index = position
            return self._steps[self._index]
        return None

    def first_exercise_position(self) -> int:
        """Index of the first graded exercise (used to skip the reading part)."""
        for position, step in enumerate(self._steps):
            if step.is_exercise:
                return position
        return 0

    @property
    def is_complete(self) -> bool:
        """Whether the last step is the current one."""
        return bool(self._steps) and self._index == len(self._steps) - 1

    @property
    def exercises(self) -> tuple[Exercise, ...]:
        """Every graded exercise in the lesson."""
        return tuple(self._exercises)

    @property
    def assessment_exercises(self) -> tuple[Exercise, ...]:
        """Exercises that count towards completion."""
        return tuple(
            exercise for exercise in self._exercises if exercise.type in ASSESSMENT_TYPES
        )

    def symbol_keys(self) -> tuple[str, ...]:
        """Symbol keys used for coverage scoring.

        Only graded exercises contribute; a ``learn`` step is never answered so
        it must not be part of the taught set.  The keys must agree with what
        the progress tracker stored at registration time (see
        :meth:`LessonEngine._symbols_for`), otherwise every answer looks like it
        was for an untested symbol and coverage stays at zero.
        """
        keys: list[str] = []
        for exercise in self._exercises:
            if exercise.type not in ASSESSMENT_TYPES:
                continue
            key = exercise.symbol_key()
            if key not in keys:
                keys.append(key)
        return tuple(keys)

    def progress_text_args(self) -> dict[str, Any]:
        """Values for the ``"Step {current} of {total}"`` announcement."""
        step = self.current()
        if step is None:
            return {"current": 0, "total": 0}
        exercise_position = sum(
            1 for candidate in self._steps[: self._index] if candidate.is_exercise
        ) + (1 if step.is_exercise else 0)
        return {
            "current": exercise_position,
            "total": len(self._exercises),
            "step": step.index,
            "steps": len(self._steps),
        }

    def __iter__(self) -> Iterator[LessonStep]:
        return iter(self._steps)


class LessonEngine:
    """Assembles lessons, sessions and curriculum navigation."""

    def __init__(
        self,
        content: ContentLibrary,
        registry: StandardRegistry,
        tracker: ProgressTracker | None = None,
    ) -> None:
        self._content = content
        self._registry = registry
        self._tracker = tracker
        self._engines: dict[str, BrailleEngine] = {}

    # ---------------------------------------------------------------- engines
    def engine_for(self, language: str) -> BrailleEngine:
        """Return (and cache) the Braille engine for a learning language."""
        cached = self._engines.get(language)
        if cached is None:
            standard = self._registry.standard_for(language)
            cached = BrailleEngine(standard)
            self._engines[language] = cached
        return cached

    def invalidate(self) -> None:
        """Drop cached engines after a standards import."""
        self._engines.clear()

    # ------------------------------------------------- Phase 2: learner safety
    def policy_for(self, language: str):
        """The audience policy in force for *language*.

        A dataset that is a sample stand-in gets the development policy, which
        is the most permissive one that still refuses placeholders, so a
        sample can never be promoted into official material by accident.
        """
        del language  # the policy is language-independent today
        return DEVELOPMENT_POLICY

    def safety_for(self, lesson_id: str) -> LessonSafetyReport:
        """Check whether a lesson may be shown, given the rows it needs.

        This is the programmatic half of the learner-safety policy.  It is a
        pure query, so a screen can ask before navigating and the report
        script can ask without a GUI.

        A taught string is checked the way it will actually be rendered, not by
        looking it up as if it were one table row.  Exercises put single cells
        ("a"), words ("cab") and whole sentences ("Hello, world.") in front of
        learners, and only the first of those is a row in the standard; the
        rest are translated by the engine character by character.  Checking a
        sentence against the row table would report it as unmapped when it
        renders perfectly well, so single-cell strings are checked against the
        policy and everything else is checked by converting it.  Because the
        engine indexes only rows the policy allows, an unmapped character means
        exactly "this would have shown something the policy forbids".
        """
        lesson = self._content.load(lesson_id)
        standard = self._registry.standard_for(lesson.language)
        policy = self.policy_for(lesson.language)
        release_class = ReleaseClass.parse(lesson.release_class)
        taught = self._taught_symbols(lesson)
        reference_entries = []
        by_id = {entry.entry_id: entry for entry in standard.iter_entries()}
        for exercise in lesson.exercises:
            reference_id = exercise.get("reference_entry_id")
            if not reference_id:
                continue
            entry = by_id.get(reference_id)
            if (entry is None or not policy.allows(entry)
                    or exercise.get("type") != "write"
                    or exercise.get("symbol") != entry.symbol
                    or exercise.get("solution") != [list(cell) for cell in entry.cells]):
                return LessonSafetyReport(lesson_id=lesson_id, release_class=release_class.value,
                    policy=policy.name, is_safe=False,
                    reason="Reference exercise does not match its usable source entry.")
            reference_entries.append(entry)
        report = check_lesson_safety(
            lesson.lesson_id,
            taught,
            (*policy.usable_entries(standard), *reference_entries),
            release_class=release_class,
            converter=BrailleEngine(standard, policy=policy).convert,
        )
        blocked = self._blocked_required_mappings(lesson, standard)
        if blocked and report.is_safe:
            # The row-level check above answers "may these characters be
            # shown?".  This one answers the narrower question the curriculum
            # declares: "has the human review of these particular rows
            # finished?".  A lesson may name rows it needs long before any of
            # them is verified, and until then it must not start, or the
            # declaration would be decoration.
            from dataclasses import replace

            report = replace(
                report,
                is_safe=False,
                reason=(
                    f"{len(blocked)} required mapping(s) this lesson declares are not "
                    "verified: " + ", ".join(f"{symbol} ({why})" for symbol, why in blocked[:5])
                ),
                rejected_symbols=tuple(report.rejected_symbols) + blocked,
            )

        declaration_block = self._official_declaration_block(lesson)
        if declaration_block and report.is_safe:
            from dataclasses import replace

            report = replace(report, is_safe=False, reason=declaration_block)
        return report

    def _blocked_required_mappings(
        self, lesson: Lesson, standard
    ) -> tuple[tuple[str, str], ...]:
        """Rows the lesson declares it needs that are not VERIFIED yet.

        An empty ``required_mappings`` list means the lesson declares nothing,
        which is every shipped lesson today: this gate is opt-in, so it adds a
        restriction without taking one away.
        """
        if not lesson.required_mappings:
            return ()
        by_id = {entry.entry_id: entry for entry in standard.iter_entries() if entry.entry_id}
        blocked: list[tuple[str, str]] = []
        for spec in lesson.required_mappings:
            wanted_standard = str(spec.get("standard", ""))
            wanted_id = str(spec.get("entry_id", ""))
            label = f"{wanted_standard}:{wanted_id}" if wanted_standard else wanted_id
            if wanted_standard and wanted_standard != standard.id:
                blocked.append(
                    (label, f"row belongs to '{wanted_standard}', not to '{standard.id}'")
                )
                continue
            entry = by_id.get(wanted_id)
            if entry is None:
                blocked.append((label, "no such row in this dataset"))
            elif entry.verification != Verification.VERIFIED:
                blocked.append((label, f"row is {entry.verification}"))
            elif not DEVELOPMENT_POLICY.allows(entry):
                blocked.append((label, "row has no cell data to show"))
        return tuple(blocked)

    def _official_declaration_block(self, lesson: Lesson) -> str | None:
        """Why an *official* mapping-dependent lesson is unsafe without rows.

        This mirrors the schema rule in ``app.lessons.validate``: an official
        lesson that teaches language symbols must name, row by row, the
        verified standard rows it depends on.  Enforced here as well so the
        runtime cannot open a mis-tagged lesson even during development.

        Foundational (mapping-free) categories teach no rows, so they are not
        subject to the declaration.
        """
        release_class = ReleaseClass.parse(lesson.release_class)
        if release_class is not ReleaseClass.OFFICIAL:
            return None
        if lesson.category in MAPPING_FREE_CATEGORIES:
            return None
        if lesson.required_mappings:
            return None
        return (
            "this official lesson teaches standard symbols but declares no "
            "'required_mappings'; an official mapping-dependent lesson must name "
            "the verified rows it depends on"
        )

    @staticmethod
    def _taught_symbols(lesson: Lesson) -> tuple[str, ...]:
        """Every print symbol a lesson puts in front of a learner.

        Includes the graded exercises, not just the declared ``symbols`` list.
        """
        symbols: list[str] = [symbol for symbol in lesson.symbols if symbol]
        for exercise in lesson.exercises:
            if not isinstance(exercise, dict):
                continue
            subject = exercise.get("symbol") or exercise.get("text")
            if isinstance(subject, str) and subject.strip():
                symbols.append(subject)
            elif isinstance(subject, (list, tuple)):
                symbols.extend(str(item) for item in subject if str(item).strip())
        return tuple(dict.fromkeys(symbols))

    def track_availability(self, language: str, category: str) -> TrackAvailability:
        """Can *language*/*category* be taught at all, and if not, why not?

        This is what the track list and the lesson screen use to decide
        between running a lesson and explaining that the data is not there.
        """
        try:
            standard = self._registry.standard_for(language)
        except Exception as exc:  # noqa: BLE001 - reported, never raised here
            return TrackAvailability(
                language=language,
                category=category,
                available=False,
                reason="missing_standard",
                detail=str(exc),
                standard_id="",
            )
        policy = self.policy_for(language)
        if category in MAPPING_FREE_CATEGORIES:
            # Foundational material teaches the cell, not any language's
            # transcription of it, so it needs no row and "there are no usable
            # rows" is not a reason to refuse it.  Without this branch the
            # whole foundational track would read as unavailable in Arabic,
            # hiding the one part of the curriculum a learner can start while
            # the Arabic table is still a placeholder.
            return TrackAvailability(
                language=language,
                category=category,
                available=True,
                reason="",
                detail="",
                standard_id=standard.id,
                usable_symbols=0,
            )
        usable = policy.usable_entries(standard, level=category)
        if usable:
            return TrackAvailability(
                language=language,
                category=category,
                available=True,
                reason="",
                detail="",
                standard_id=standard.id,
                usable_symbols=len(usable),
            )
        if standard.is_sample:
            reason = "sample_dataset"
        elif not any(entry.is_usable for entry in standard.iter_entries()):
            reason = "all_rows_blocked"
        else:
            reason = "no_rows_for_level"
        return TrackAvailability(
            language=language,
            category=category,
            available=False,
            reason=reason,
            detail=_describe_unavailable(standard, policy),
            standard_id=standard.id,
            usable_symbols=0,
        )

    # -------------------------------------------------------------- sessions
    def session(self, lesson_id: str) -> LessonSession:
        """Build the session for a lesson.

        Raises:
            ContentError: when the lesson cannot be loaded, or when the rows it
                teaches are not usable under the active policy.  The second
                case is the learner-safety rule: an unstartable lesson must not
                be startable by navigating to it.
        """
        lesson = self._content.load(lesson_id)
        report = self.safety_for(lesson_id)
        if not report.is_safe:
            raise ContentError(
                f"Lesson '{lesson_id}' cannot be shown: {report.reason}",
                message_key="error.unverifiedLesson",
                detail=", ".join(f"{symbol}={status}" for symbol, status in report.rejected_symbols[:8]),
            )
        engine = self.engine_for(lesson.language)
        return LessonSession(lesson, engine)

    def practice_session(
        self, language: str, category: str, symbols: Sequence[str] | None = None
    ) -> LessonSession:
        """Build an ad-hoc practice session outside the curriculum.

        Used by the Practice and Review screens, where the learner chooses a
        track but not a specific lesson.

        Raises:
            ContentError: when the track has nothing the policy allows.  An
                earlier version returned an empty session here, which reached
                the learner as "practice finished, 0 of 0" - indistinguishable
                from a real session they had failed.  Practising needs the same
                gate as a lesson, and the gate belongs in the engine so that
                every consumer of this method gets it rather than each screen
                remembering to check.
        """
        availability = self.track_availability(language, category)
        if not availability.available:
            raise ContentError(
                f"Track '{language}/{category}' has no usable data: {availability.reason}",
                message_key={
                    "sample_dataset": "error.sampleDataset",
                    "all_rows_blocked": "error.noVerifiedData",
                    "no_rows_for_level": "error.noVerifiedData",
                    "missing_standard": "error.missingStandard",
                }.get(availability.reason, "error.noVerifiedData"),
                detail=availability.detail,
            )
        if category in MAPPING_FREE_CATEGORIES:
            # Practice drills the rows of a track.  A mapping-free track has
            # none, and the engine used to build one anyway, which reached the
            # learner as "practice finished, 0 of 0".  Saying plainly that
            # there is nothing here to drill is the honest answer; the track's
            # lessons still open normally.
            raise ContentError(
                f"Track '{language}/{category}' teaches the cell itself, so there are no "
                "mappings to practise",
                message_key="error.noMappingsToPractise",
                detail=f"{language}/{category}",
            )
        engine = self.engine_for(language)
        if symbols is None:
            symbols = [entry.symbol for entry in engine.entry_pool(level=category) if entry.symbol]
        from app.lessons.models import Lesson as LessonModel

        lesson = LessonModel(
            lesson_id=f"practice:{language}:{category}",
            language=language,
            category=category,
            level=category,
            title="Practice",
            objective="",
            introduction="",
            sections=(),
            symbols=tuple(symbols),
            exercises=(),
        )
        return LessonSession(lesson, engine, include_sections=False)

    # ------------------------------------------------------------ curriculum
    def categories(self, language: str) -> list[str]:
        """Categories that have content for *language*."""
        return self._content.categories(language)

    def lessons(self, language: str, category: str) -> list[LessonIndexEntry]:
        """Lessons of a track, in teaching order."""
        return self._content.lessons(language, category)

    def next_lesson(self, language: str, category: str, after: str | None = None) -> LessonIndexEntry | None:
        """The next lesson in a track, or the first one."""
        candidate = self._content.next_lesson(language, category, after)
        while candidate is not None and not self.safety_for(candidate.lesson_id).is_safe:
            candidate = self._content.next_lesson(language, category, candidate.lesson_id)
        return candidate

    def previous_lesson(self, language: str, category: str, before: str) -> LessonIndexEntry | None:
        """The previous lesson in a track."""
        candidate = self._content.previous_lesson(language, category, before)
        while candidate is not None and not self.safety_for(candidate.lesson_id).is_safe:
            candidate = self._content.previous_lesson(language, category, candidate.lesson_id)
        return candidate

    def continue_target(self, language: str, category: str) -> LessonIndexEntry | None:
        """Where Continue Learning should jump to."""
        if self._tracker is None:
            return self.next_lesson(language, category, None)
        record = self._tracker.continue_lesson()
        if record and record.get("language") == language and record.get("category") == category:
            entry = self._content.index.entry(str(record["lesson_id"]))
            if entry is not None and self.safety_for(entry.lesson_id).is_safe:
                return entry
        return self.next_lesson(language, category, None)

    # -------------------------------------------------------------- registry
    def register_all(self) -> int:
        """Register every discovered lesson with the progress tracker.

        The taught symbols are read from each lesson file rather than left
        empty, because the tracker stores them to compute coverage even when
        the content is not loaded again.

        Returns:
            The number of lessons registered.
        """
        if self._tracker is None:
            return 0
        count = 0
        for language in self._content.index.languages():
            for category in self._content.categories(language):
                for entry in self.lessons(language, category):
                    self._tracker.register_lesson(
                        lesson_id=entry.lesson_id,
                        language=entry.language,
                        category=entry.category,
                        level=entry.level,
                        standard_id=entry.standard_id or self._safe_standard_id(entry.language),
                        title=entry.title,
                        ordinal=entry.ordinal,
                        difficulty=entry.difficulty,
                        content_hash=entry.content_hash,
                        symbols=self._symbols_for(entry),
                    )
                    count += 1
        return count

    def _symbols_for(self, entry: LessonIndexEntry) -> tuple[str, ...]:
        """Symbol keys a lesson teaches, without failing on a bad file.

        Only *graded* exercise types contribute, using the same
        :func:`app.exercises.base.symbol_key_for` the session uses.  A ``learn``
        step is a demonstration the learner presses Continue on; counting it as
        a taught symbol would make coverage impossible to reach, because those
        steps are never answered.
        """
        try:
            lesson = self._content.load(entry.lesson_id)
        except ContentError as exc:
            _LOG.warning(
                "Skipping symbols for lesson %s: %s", entry.lesson_id, exc.technical_text()
            )
            return ()
        payloads: list[dict[str, Any]] = [dict(item) for item in lesson.exercise_payloads()]
        if not payloads and lesson.symbols:
            # No explicit exercises: the session generates graded ones from the
            # symbol list, so the generated identifiers are what is taught.
            return tuple(
                symbol_key_for(generated["type"], generated.get("symbol") or generated.get("text") or "")
                for generated in generate_exercises(
                    lesson.symbols,
                    self.engine_for(entry.language),
                    level=entry.level,
                    seed=0,
                )
            )
        keys: list[str] = []
        for exercise in payloads:
            exercise_type = str(exercise.get("type", ""))
            if exercise_type not in ASSESSMENT_TYPES:
                continue
            subject = exercise.get("symbol") or exercise.get("text")
            if not subject or not isinstance(subject, str):
                continue
            key = symbol_key_for(exercise_type, subject)
            if key not in keys:
                keys.append(key)
        return tuple(keys)

    def _safe_standard_id(self, language: str) -> str:
        binding = self._registry.binding_for(language)
        return binding.standard_id if binding is not None else ""

    def track_id(self, language: str, category: str) -> str:
        """Canonical progress-track identifier."""
        return f"{language}:{category}"

    def validate_content(self) -> dict[str, list[str]]:
        """Content validation problems, keyed by file path."""
        return self._content.problems()

    def require_language(self, language: str) -> None:
        """Raise when a language has neither standards data nor content.

        Raises:
            ContentError: when the language is unknown.
        """
        if not self._registry.supports_language(language):
            raise ContentError(
                f"No Braille standard is available for '{language}'",
                message_key="error.missingStandard",
                detail=f"known={sorted(self._registry.languages())}",
            )
