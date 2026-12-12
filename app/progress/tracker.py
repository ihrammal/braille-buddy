"""Progress tracking.

Scoring is intentionally *transparent* rather than clever.  Every number the
Progress screen shows is derived by a formula that is documented here and
repeated in the Help screen, so a teacher can explain exactly how mastery is
computed:

Lesson mastery
    ``0.6 x accuracy + 0.4 x coverage``
    *accuracy*  = correct answers / total answers in the best full attempt;
    *coverage*   = distinct symbols answered / symbols the lesson teaches.

Track mastery
    The mean of the mastery of the lessons that have been started; lessons that
    have never been started contribute zero.

Lesson status
    ``not_started`` -> ``in_progress`` on the first attempt, and
    ``completed`` once accuracy >= :data:`MASTERY_COMPLETION_THRESHOLD` and
    coverage >= the same threshold.

Time spent
    Measured from the attempt log (sum of per-exercise elapsed time) and from
    wall-clock time while a lesson screen is open, whichever is available.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from app.braille.engine import BrailleEngine
from app.database.repositories import (
    AttemptRecord,
    AttemptRepository,
    LessonProgressRecord,
    LessonRepository,
    ReviewRepository,
    SettingsRepository,
    TrackProgressRecord,
)
from app.utils.logging_setup import get_logger
from app.utils.text import parse_dots

__all__ = [
    "ProgressTracker",
    "AttemptOutcome",
    "MASTERY_ACCURACY_WEIGHT",
    "MASTERY_COVERAGE_WEIGHT",
    "MASTERY_COMPLETION_THRESHOLD",
    "status_for",
]

_LOG = get_logger("progress.tracker")

MASTERY_ACCURACY_WEIGHT = 0.6
MASTERY_COVERAGE_WEIGHT = 0.4
#: A lesson counts as completed at or above this accuracy *and* coverage.
MASTERY_COMPLETION_THRESHOLD = 0.8

STATUS_NOT_STARTED = "not_started"
STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"


def status_for(accuracy: float, coverage: float) -> str:
    """Return the lesson status implied by accuracy and coverage."""
    if accuracy >= MASTERY_COMPLETION_THRESHOLD and coverage >= MASTERY_COMPLETION_THRESHOLD:
        return STATUS_COMPLETED
    if accuracy > 0.0 or coverage > 0.0:
        return STATUS_IN_PROGRESS
    return STATUS_NOT_STARTED


@dataclass(frozen=True, slots=True)
class AttemptOutcome:
    """The result of recording one answer.

    Returned to the exercise layer so a screen can react (announcements,
    review-queue updates) without re-querying the database.
    """

    correct: bool
    mastery: float
    status: str
    accuracy: float
    coverage: float
    review_due: bool
    feedback_key: str
    feedback_args: dict[str, Any] = field(default_factory=dict)

    @property
    def is_completed(self) -> bool:
        """Whether this answer completed the lesson."""
        return self.status == STATUS_COMPLETED


class ProgressTracker:
    """Records answers and answers questions about progress.

    The tracker owns no global state; everything it needs is injected, which
    makes it straightforward to exercise with an in-memory database.
    """

    def __init__(
        self,
        lessons: LessonRepository,
        attempts: AttemptRepository,
        reviews: ReviewRepository,
        settings: SettingsRepository | None = None,
    ) -> None:
        self._lessons = lessons
        self._attempts = attempts
        self._reviews = reviews
        self._settings = settings

    # ------------------------------------------------------------- lifecycle
    def register_lesson(
        self,
        *,
        lesson_id: str,
        language: str,
        category: str,
        level: str,
        standard_id: str,
        title: str,
        ordinal: int = 0,
        difficulty: int = 1,
        content_hash: str = "",
        symbols: Sequence[str] = (),
    ) -> None:
        """Record that a lesson exists on disk, creating its progress row.

        Args:
            symbols: The symbol keys the lesson teaches.  Stored so that
                coverage can be computed even when the content files are not
                currently loaded.
        """
        self._lessons.register_lesson(
            lesson_id=lesson_id,
            language=language,
            category=category,
            level=level,
            standard_id=standard_id,
            ordinal=ordinal,
            title=title,
            difficulty=difficulty,
            content_hash=content_hash,
        )
        track_id = f"{language}:{category}"
        self._lessons.ensure_lesson_progress(lesson_id, track_id)
        self._lessons.refresh_track_progress(track_id, language, category)
        if symbols:
            self._remember_symbols(lesson_id, symbols)

    def start_lesson(self, lesson_id: str, track_id: str) -> None:
        """Mark a lesson as started without recording an answer.

        The row is created and ``last_studied_at`` is stamped, but no attempt
        is counted: opening a lesson is not an answer, and inflating
        ``attempts`` here would distort the accuracy average.
        """
        self._lessons.ensure_lesson_progress(lesson_id, track_id)
        self._lessons.touch_lesson_progress(lesson_id, track_id)

    # --------------------------------------------------------------- answers
    def record_answer(
        self,
        *,
        lesson_id: str,
        track_id: str,
        exercise_id: str,
        exercise_type: str,
        correct: bool,
        answer: str = "",
        expected: str = "",
        symbol_key: str = "",
        symbol_text: str = "",
        elapsed_ms: int = 0,
        hints_used: int = 0,
        expected_symbols: Sequence[str] = (),
    ) -> AttemptOutcome:
        """Persist one answer and return the updated lesson state.

        Args:
            expected_symbols: Every symbol key the lesson teaches, used to
                compute coverage.  Passing it keeps the calculation honest even
                when a learner has only answered part of the lesson.
        """
        attempt = AttemptRecord(
            track_id=track_id,
            exercise_id=exercise_id,
            exercise_type=exercise_type,
            correct=correct,
            lesson_id=lesson_id,
            symbol_key=symbol_key or None,
            symbol_text=symbol_text or None,
            prompt=exercise_id,
            answer=answer,
            elapsed_ms=elapsed_ms,
            hints_used=hints_used,
        )
        self._attempts.record(attempt)

        accuracy, coverage = self._accuracy_and_coverage(lesson_id, track_id, expected_symbols)
        mastery = round(
            MASTERY_ACCURACY_WEIGHT * accuracy + MASTERY_COVERAGE_WEIGHT * coverage, 4
        )
        status = status_for(accuracy, coverage)
        if status == STATUS_COMPLETED:
            mastery = max(mastery, MASTERY_COMPLETION_THRESHOLD)

        language, _, category = track_id.partition(":")
        self._lessons.update_lesson_progress(
            lesson_id,
            track_id,
            correct_delta=1 if correct else 0,
            incorrect_delta=0 if correct else 1,
            seconds_delta=max(0, int(round(elapsed_ms / 1000))),
            mastery=mastery,
            status=status,
        )
        self._lessons.refresh_track_progress(track_id, language, category)

        review_due = self._update_review_queue(
            track_id=track_id,
            symbol_key=symbol_key,
            symbol_text=symbol_text,
            correct=correct,
            answer=answer,
            expected=expected,
            category=category,
        )

        outcome = AttemptOutcome(
            correct=correct,
            mastery=mastery,
            status=status,
            accuracy=accuracy,
            coverage=coverage,
            review_due=review_due,
            feedback_key="feedback.correct" if correct else "feedback.incorrect",
            feedback_args={"expected": expected} if not correct else {},
        )
        _LOG.info(
            "answer lesson=%s type=%s correct=%s mastery=%.2f", lesson_id, exercise_type, correct, mastery
        )
        return outcome

    def _accuracy_and_coverage(
        self, lesson_id: str, track_id: str, expected_symbols: Sequence[str]
    ) -> tuple[float, float]:
        attempts = self._attempts.attempts_for_lesson(lesson_id)
        total = len(attempts)
        correct = sum(1 for attempt in attempts if attempt.correct)
        accuracy = correct / total if total else 0.0
        taught = set(expected_symbols) or self._stored_symbols(lesson_id)
        if not taught:
            coverage = 1.0 if total else 0.0
        else:
            answered = {attempt.symbol_key for attempt in attempts if attempt.symbol_key}
            coverage = min(1.0, len(answered & taught) / len(taught))
        del track_id
        return round(accuracy, 4), round(coverage, 4)

    def _update_review_queue(
        self,
        *,
        track_id: str,
        symbol_key: str,
        symbol_text: str,
        correct: bool,
        answer: str,
        expected: str,
        category: str,
    ) -> bool:
        """Push or refresh a review item.  Returns ``True`` when it is due now."""
        if not symbol_key:
            return False
        from app.progress.review import ReviewEngine

        engine = ReviewEngine(self._reviews)
        item = engine.register(
            track_id=track_id,
            symbol_key=symbol_key,
            symbol_text=symbol_text,
            prompt=answer,
            answer=expected,
            category=category,
            correct=correct,
        )
        return item.is_due

    # ------------------------------------------------------------- reporting
    def lesson_progress(self, lesson_id: str) -> LessonProgressRecord | None:
        """Progress for one lesson."""
        return self._lessons.get_lesson_progress(lesson_id)

    def track_progress(self, track_id: str) -> TrackProgressRecord:
        """Recomputed aggregate for one track."""
        language, _, category = track_id.partition(":")
        return self._lessons.refresh_track_progress(track_id, language, category)

    def all_tracks(self) -> list[TrackProgressRecord]:
        """Every configured track, recomputed so the numbers match the log."""
        from app.config.app_config import ALL_TRACKS

        return [self.track_progress(f"{language}:{category}") for language, category in ALL_TRACKS]

    def lesson_statuses(self, track_id: str) -> dict[str, LessonProgressRecord]:
        """``{lesson_id: progress}`` for a track."""
        return {record.lesson_id: record for record in self._lessons.lesson_progress_for_track(track_id)}

    def weak_symbols(self, track_id: str, *, limit: int = 20) -> list[tuple[str, int, int]]:
        """Symbols answered incorrectly most often: ``(key, wrong, right)``."""
        stats = self._attempts.symbol_stats(track_id)
        ranked = sorted(
            ((key, wrong, right) for key, (right, wrong) in stats.items() if wrong > 0),
            key=lambda item: (-item[1], -item[2], item[0]),
        )
        return ranked[:limit]

    def symbol_key_for(self, engine: BrailleEngine, symbol: str, *, level: str, table: str | None = None) -> str:
        """Build a stable, non-identifying review key for a symbol.

        The key is ``"<category>:<print text>"``; the cell is *not* included so
        that a corrected dataset does not orphan old review items.
        """
        entry = engine.standard.find(symbol, table=table) or engine.entry_for_char(symbol)
        category = entry.category if entry is not None and entry.category else level
        return f"{category}:{symbol}"

    # ----------------------------------------------------------------- reset
    def reset_track(self, track_id: str) -> None:
        """Delete every attempt, review item and progress row for one track.

        Other tracks are untouched, and the lesson catalogue itself survives so
        the track can be rebuilt from the content directory.
        """
        if self._settings is not None:
            # The lesson ids must be collected *before* the rows are deleted,
            # otherwise there is nothing left to look up and the cached
            # ``lesson_symbols`` entries for this track are never removed.
            stale = [record.lesson_id for record in self._lessons.lesson_progress_for_track(track_id)]
        else:
            stale = []
        self._attempts.clear_track(track_id)
        self._reviews.clear_track(track_id)
        self._lessons.reset_track(track_id)
        for lesson_id in stale:
            try:
                self._settings.remove_internal(f"lesson_symbols:{lesson_id}")
            except Exception:  # pragma: no cover - storage failures are not fatal
                _LOG.warning("Could not drop the cached symbols of %s", lesson_id, exc_info=True)
        _LOG.info("progress reset track=%s lessons=%d", track_id, len(stale))

    def reset_everything(self) -> None:
        """Delete all progress data.  Settings and standards metadata survive."""
        self._attempts.clear()
        self._reviews.clear()
        self._lessons.reset_all()

    # ---------------------------------------------------------------- import
    def apply_imported_lesson(self, record: dict[str, Any]) -> bool:
        """Restore one lesson record from an export.

        Returns ``True`` when the record was applied and ``False`` when it was
        skipped, which happens for a record with no lesson or track id and for
        a lesson that is not in the catalogue.  Skipping rather than raising
        lets a partly stale export still restore everything it can.
        """
        lesson_id = str(record.get("lesson_id", "")).strip()
        track_id = str(record.get("track_id", "")).strip()
        if not lesson_id or not track_id:
            return False
        if self._lessons.lesson(lesson_id) is None:
            _LOG.info("Skipping an exported lesson that is not installed: %s", lesson_id)
            return False
        self._lessons.restore_lesson_progress(
            lesson_id,
            track_id,
            correct=_as_int(record.get("correct_answers")),
            incorrect=_as_int(record.get("incorrect_answers")),
            attempts=_as_int(record.get("attempts")),
            seconds=_as_int(record.get("seconds_spent")),
            mastery=_as_float(record.get("mastery")),
            status=str(record.get("status") or "not_started"),
            last_studied_at=record.get("last_studied_at") or None,
        )
        return True

    def apply_imported_review(self, record: dict[str, Any]) -> bool:
        """Restore one review queue item from an export."""
        track_id = str(record.get("track_id", "")).strip()
        symbol_key = str(record.get("symbol_key", "")).strip()
        if not track_id or not symbol_key:
            return False
        self._reviews.restore_item(
            track_id=track_id,
            symbol_key=symbol_key,
            symbol_text=str(record.get("symbol_text") or ""),
            wrong_count=_as_int(record.get("wrong_count")),
            box_index=_as_int(record.get("box_index")),
            due_at=record.get("due_at") or None,
            mastered=bool(record.get("mastered", False)),
        )
        return True

    def refresh_rollups(self) -> int:
        """Recompute every track summary after an import.

        Imported lesson rows change the aggregates, and the rollup is normally
        maintained as answers arrive, so it has to be brought up to date once
        the import is finished rather than per record.  The list of tracks is
        read from the restored lesson rows rather than from the aggregate
        table, because a ``replace=True`` import has just emptied that.
        """
        tracks = self._lessons.tracks_with_lesson_progress()
        for track_id, language, category in tracks:
            self._lessons.refresh_track_progress(track_id, language, category)
        return len(tracks)

    # ---------------------------------------------------------------- export
    def export_payload(self) -> dict[str, Any]:
        """A JSON-serialisable snapshot of every progress record."""
        return {
            "schema": "braillebuddy.progress/1",
            "tracks": [
                {
                    "track_id": record.track_id,
                    "language": record.language,
                    "category": record.category,
                    "lessons_total": record.lessons_total,
                    "lessons_completed": record.lessons_completed,
                    "correct_answers": record.correct_answers,
                    "incorrect_answers": record.incorrect_answers,
                    "accuracy": record.accuracy,
                    "seconds_spent": record.seconds_spent,
                    "mastery": record.mastery,
                }
                for record in self._lessons.all_track_progress()
            ],
            "lessons": [
                {
                    "lesson_id": record.lesson_id,
                    "track_id": record.track_id,
                    "status": record.status,
                    "attempts": record.attempts,
                    "correct_answers": record.correct_answers,
                    "incorrect_answers": record.incorrect_answers,
                    "accuracy": record.accuracy,
                    "mastery": record.mastery,
                    "seconds_spent": record.seconds_spent,
                    "last_studied_at": record.last_studied_at,
                }
                for record in self._all_lesson_records()
            ],
            "review_queue": [
                {
                    "track_id": item.track_id,
                    "symbol_key": item.symbol_key,
                    "symbol_text": item.symbol_text,
                    "wrong_count": item.wrong_count,
                    "box_index": item.box_index,
                    "due_at": item.due_at,
                    "mastered": item.mastered,
                }
                for item in self._reviews.all_items()
            ],
        }

    def _all_lesson_records(self) -> Iterable[LessonProgressRecord]:
        for track in self._lessons.all_track_progress():
            yield from self._lessons.lesson_progress_for_track(track.track_id)

    def continue_lesson(self) -> dict[str, Any] | None:
        """The most recently studied lesson, for the Home screen shortcut."""
        return self._lessons.last_studied_lesson()

    # ------------------------------------------------------- symbol bookkeeping
    def _remember_symbols(self, lesson_id: str, symbols: Sequence[str]) -> None:
        """Cache the taught symbol keys in the settings table (best effort).

        This is bookkeeping rather than a user setting: the key is derived from
        the lesson id, so it is written through the internal storage helpers and
        a failure is logged rather than allowed to stop registration.
        """
        if self._settings is None:
            return
        try:
            self._settings.put_internal(
                f"lesson_symbols:{lesson_id}", sorted(set(symbols)), "json"
            )
        except Exception:  # pragma: no cover - storage failures are not fatal
            _LOG.warning("Could not cache the symbols of lesson %s", lesson_id, exc_info=True)

    def _stored_symbols(self, lesson_id: str) -> set[str]:
        if self._settings is None:
            return set()
        try:
            value = self._settings.get_internal(f"lesson_symbols:{lesson_id}", [])
        except Exception:  # pragma: no cover - storage failures are not fatal
            _LOG.warning("Could not read the symbols of lesson %s", lesson_id, exc_info=True)
            return set()
        if isinstance(value, list):
            return {str(item) for item in value}
        return set()


def _as_int(value: Any, default: int = 0) -> int:
    """Coerce an imported value to an int, rejecting anything unusable.

    An export is a file the learner may have edited, so every value is treated
    as untrusted input rather than assumed to match the schema.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float = 0.0) -> float:
    """Coerce an imported value to a float, rejecting anything unusable."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def parse_cell_sequence(text: str) -> list[tuple[int, ...]]:
    """Parse learner-typed dot input such as ``"1-2-4 15 3"``.

    Exposed here because both the progress tracker and the UI need to turn
    free-form typed input into cells without duplicating the parsing rules.
    """
    cells: list[tuple[int, ...]] = []
    for token in text.replace(";", " ").split():
        try:
            cells.append(parse_dots(token))
        except ValueError:
            continue
    return cells
