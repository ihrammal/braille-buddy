"""Tests for progress tracking, lesson status, and the review scheduler."""

from __future__ import annotations

import pytest

from app.database.repositories import SettingsRepository
from app.progress.review import MASTERY_BOX, ReviewEngine
from app.progress.tracker import (
    MASTERY_COMPLETION_THRESHOLD,
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
    STATUS_NOT_STARTED,
    ProgressTracker,
    status_for,
)

TRACK = "en:grade1"
LESSON = "en-g1-02"


@pytest.fixture(autouse=True)
def _registered(lesson_engine) -> None:
    """Every test here needs lessons in the database.

    ``lesson_progress`` has a foreign key onto ``lessons``, so an unregistered
    catalogue turns every ``record_answer`` into an integrity error.
    """
    return None


def answer(
    tracker: ProgressTracker,
    symbol: str,
    *,
    correct: bool = True,
    track_id: str = TRACK,
    lesson_id: str = LESSON,
    expected_symbols: tuple[str, ...] = (),
    elapsed_ms: int = 0,
) -> None:
    """Record one graded answer for *symbol*."""
    tracker.record_answer(
        lesson_id=lesson_id,
        track_id=track_id,
        exercise_id=f"{lesson_id}:identify:{symbol}",
        exercise_type="identify",
        correct=correct,
        answer=symbol if correct else "wrong",
        expected=symbol,
        symbol_key=f"identify:{symbol}",
        symbol_text=symbol,
        elapsed_ms=elapsed_ms,
        expected_symbols=expected_symbols,
    )


class TestStatusRule:
    def test_nothing_answered_is_not_started(self) -> None:
        assert status_for(0.0, 0.0) == STATUS_NOT_STARTED

    def test_no_answers_with_full_coverage_is_in_progress(self) -> None:
        assert status_for(0.0, 1.0) == STATUS_IN_PROGRESS

    def test_perfect_answer_and_coverage_completes(self) -> None:
        assert status_for(1.0, 1.0) == STATUS_COMPLETED

    def test_low_accuracy_does_not_complete(self) -> None:
        assert status_for(0.5, 1.0) == STATUS_IN_PROGRESS

    def test_full_coverage_with_misses_does_not_complete(self) -> None:
        assert status_for(0.7, 1.0) == STATUS_IN_PROGRESS

    def test_threshold_is_respected(self) -> None:
        assert status_for(0.8, 1.0) == STATUS_COMPLETED
        assert status_for(0.79, 1.0) == STATUS_IN_PROGRESS


class TestLessonProgressNumbers:
    def test_accuracy_never_exceeds_one(self, tracker: ProgressTracker) -> None:
        for _ in range(4):
            answer(tracker, "a")
        record = tracker.lesson_progress(LESSON)
        assert record is not None
        assert record.accuracy == pytest.approx(1.0)
        assert record.best_accuracy <= 1.0

    def test_best_accuracy_keeps_the_peak(self, tracker: ProgressTracker) -> None:
        # A perfect run first, then a miss: the stored peak must not fall.
        for symbol in ("a", "b", "c"):
            answer(tracker, symbol)
        answer(tracker, "d", correct=False)
        record = tracker.lesson_progress(LESSON)
        assert record is not None
        assert record.best_accuracy == pytest.approx(1.0)
        assert record.accuracy == pytest.approx(0.75)

    def test_accuracy_counts_misses(self, tracker: ProgressTracker) -> None:
        answer(tracker, "a", correct=False)
        record = tracker.lesson_progress(LESSON)
        assert record is not None
        assert record.accuracy == pytest.approx(0.0)
        assert record.incorrect_answers == 1
        assert record.best_accuracy == pytest.approx(0.0)

    def test_seconds_never_go_negative(self, tracker: ProgressTracker) -> None:
        answer(tracker, "a", elapsed_ms=-100_000)
        record = tracker.lesson_progress(LESSON)
        assert record is not None and record.seconds_spent == 0

    def test_attempts_count_every_graded_answer(self, tracker: ProgressTracker) -> None:
        for _ in range(3):
            answer(tracker, "a")
        record = tracker.lesson_progress(LESSON)
        assert record is not None and record.attempts == 3

    def test_completion_is_recorded_once_per_transition(self, tracker: ProgressTracker) -> None:
        expected = ("identify:a", "identify:b")
        answer(tracker, "a", expected_symbols=expected)
        answer(tracker, "b", expected_symbols=expected)
        record = tracker.lesson_progress(LESSON)
        assert record is not None
        assert record.status == STATUS_COMPLETED
        assert record.is_completed
        assert record.times_completed == 1
        assert record.mastery >= MASTERY_COMPLETION_THRESHOLD
        assert record.completed_at is not None
        # A further correct answer must not inflate the completion count.
        answer(tracker, "a", expected_symbols=expected)
        record = tracker.lesson_progress(LESSON)
        assert record is not None and record.times_completed == 1

    def test_completion_needs_full_coverage(self, tracker: ProgressTracker) -> None:
        # Accuracy 1.0 with coverage 0.5 gives 0.6*1.0 + 0.4*0.5 = 0.8, but the
        # lesson stays in progress because coverage is not complete.
        answer(tracker, "a", expected_symbols=("identify:a", "identify:b"))
        record = tracker.lesson_progress(LESSON)
        assert record is not None
        assert record.status == STATUS_IN_PROGRESS
        assert record.mastery == pytest.approx(0.8)


class TestOpeningALesson:
    def test_starting_a_lesson_does_not_count_an_attempt(self, tracker: ProgressTracker) -> None:
        tracker.start_lesson(LESSON, TRACK)
        record = tracker.lesson_progress(LESSON)
        assert record is not None
        assert record.attempts == 0
        assert record.correct_answers == 0
        assert record.first_started_at is not None
        assert record.status == STATUS_NOT_STARTED

    def test_opening_twice_does_not_accumulate_attempts(self, tracker: ProgressTracker) -> None:
        tracker.start_lesson(LESSON, TRACK)
        tracker.start_lesson(LESSON, TRACK)
        record = tracker.lesson_progress(LESSON)
        assert record is not None and record.attempts == 0

    def test_opening_caches_the_taught_symbols(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        session = lesson_engine.session(LESSON)
        tracker.start_lesson(LESSON, TRACK)
        stored = tracker._stored_symbols(LESSON)
        assert stored
        for key in session.symbol_keys():
            assert key in stored


class TestTrackerWithBareSettingsRepository:
    """Phase 4B: the symbol cache works when the tracker is handed a bare
    ``SettingsRepository`` rather than a ``SettingsManager``.

    ``scripts/smoke_check.py`` builds its tracker that way.  Before 4B the
    internal-storage helpers existed only on the manager, so every cache write,
    read and removal raised an ``AttributeError`` that was caught and logged as
    a traceback, silently skipping the bookkeeping this class pins down.
    """

    @pytest.fixture()
    def bare_settings(self, repositories) -> SettingsRepository:
        return repositories["settings"]  # type: ignore[return-value]

    @pytest.fixture()
    def repo_tracker(
        self, repositories, bare_settings: SettingsRepository
    ) -> ProgressTracker:
        return ProgressTracker(
            repositories["lessons"],  # type: ignore[arg-type]
            repositories["attempts"],  # type: ignore[arg-type]
            repositories["reviews"],  # type: ignore[arg-type]
            bare_settings,
        )

    def test_caching_the_taught_symbols_does_not_raise(
        self, lesson_engine, repo_tracker: ProgressTracker
    ) -> None:
        repo_tracker.register_lesson(
            lesson_id=LESSON,
            language="en",
            category="grade1",
            level="grade1",
            standard_id="ueb",
            title="Lesson",
            symbols=("identify:a", "identify:b"),
        )
        stored = repo_tracker._stored_symbols(LESSON)
        assert stored == {"identify:a", "identify:b"}

    def test_coverage_falls_back_to_the_bare_repository_cache(
        self, lesson_engine, repo_tracker: ProgressTracker
    ) -> None:
        repo_tracker.register_lesson(
            lesson_id=LESSON,
            language="en",
            category="grade1",
            level="grade1",
            standard_id="ueb",
            title="Lesson",
            symbols=("identify:a", "identify:b"),
        )
        answer(repo_tracker, "a")
        record = repo_tracker.lesson_progress(LESSON)
        # accuracy 1.0, coverage 0.5 -> mastery 0.8.  Had the cache read
        # raised, coverage would have defaulted to 1.0 and mastery to 1.0.
        assert record is not None
        assert record.mastery == pytest.approx(0.8)

    def test_reset_removes_internal_keys_through_the_bare_repository(
        self, lesson_engine, repo_tracker: ProgressTracker, bare_settings: SettingsRepository
    ) -> None:
        repo_tracker.register_lesson(
            lesson_id=LESSON,
            language="en",
            category="grade1",
            level="grade1",
            standard_id="ueb",
            title="Lesson",
            symbols=("identify:a", "identify:b"),
        )
        repo_tracker.start_lesson(LESSON, TRACK)
        assert bare_settings.get(f"lesson_symbols:{LESSON}")
        repo_tracker.reset_track(TRACK)
        assert bare_settings.get(f"lesson_symbols:{LESSON}") is None


class TestCoverageKeys:
    def test_session_exposes_coverage_keys(self, lesson_engine) -> None:
        assert lesson_engine.session(LESSON).symbol_keys()

    def test_coverage_keys_exclude_undemonstrated_steps(self, lesson_engine) -> None:
        # A "learn" step is pressed through, never answered, so counting it would
        # make coverage impossible to reach.
        for key in lesson_engine.session(LESSON).symbol_keys():
            assert key.split(":", 1)[0] != "learn"

    def test_registered_symbols_match_the_session(self, lesson_engine, tracker: ProgressTracker) -> None:
        # Registration and the session must agree, otherwise every answer looks
        # like it was for an untested symbol and coverage stays at zero.
        session = lesson_engine.session(LESSON)
        tracker.start_lesson(LESSON, TRACK)
        stored = tracker._stored_symbols(LESSON)
        for key in session.symbol_keys():
            assert key in stored

    def test_partial_coverage_leaves_the_lesson_in_progress(self, tracker: ProgressTracker) -> None:
        answer(tracker, "a", expected_symbols=("identify:a", "identify:b"))
        record = tracker.lesson_progress(LESSON)
        assert record is not None
        assert record.status == STATUS_IN_PROGRESS
        assert record.mastery < 1.0


class TestReviewScheduling:
    def test_first_correct_answer_is_not_due_immediately(
        self, review_engine: ReviewEngine, repositories
    ) -> None:
        record = review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        assert record.box_index == 1
        assert record.right_streak == 1
        assert not record.is_due
        assert repositories["reviews"].due_items(TRACK, limit=10) == []

    def test_repeated_correct_answers_advance_the_box(self, review_engine: ReviewEngine) -> None:
        for _ in range(3):
            review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        queue = review_engine.queue(TRACK)
        assert queue and queue[0].box_index == 3

    def test_a_wrong_answer_returns_the_item_to_box_zero(self, review_engine: ReviewEngine) -> None:
        review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        record = review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=False)
        assert record.box_index == 0
        assert record.right_streak == 0
        assert record.lapses == 1
        assert record.is_due
        assert [item.symbol_text for item in review_engine.due(TRACK)] == ["a"]

    def test_a_right_streak_is_not_incremented_twice(self, review_engine: ReviewEngine) -> None:
        record = review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        assert record.right_streak == 1

    def test_enough_correct_answers_master_the_item(self, review_engine: ReviewEngine) -> None:
        for _ in range(MASTERY_BOX + 1):
            review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        assert review_engine.mastered_count(TRACK) == 1

    def test_a_mastered_item_leaves_the_due_queue(self, review_engine: ReviewEngine) -> None:
        for _ in range(MASTERY_BOX + 2):
            review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        assert review_engine.due(TRACK) == []

    def test_a_lapse_undoes_mastery(self, review_engine: ReviewEngine) -> None:
        for _ in range(MASTERY_BOX + 1):
            review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=False)
        assert review_engine.mastered_count(TRACK) == 0
        assert [item.symbol_text for item in review_engine.due(TRACK)] == ["a"]

    def test_metadata_is_preserved_across_updates(self, review_engine: ReviewEngine) -> None:
        review_engine.register(
            track_id=TRACK,
            symbol_key="a",
            symbol_text="a",
            prompt="p",
            answer="A",
            category="letters",
            correct=True,
        )
        review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        queue = review_engine.queue(TRACK)
        assert queue
        assert queue[0].symbol_text == "a"
        assert queue[0].category == "letters"

    def test_review_state_survives_a_new_engine(self, repositories, review_engine: ReviewEngine) -> None:
        review_engine.register(track_id=TRACK, symbol_key="a", symbol_text="a", correct=True)
        # A fresh engine over the same database must see the same queue.
        assert ReviewEngine(repositories["reviews"]).queue(TRACK)


class TestResetScope:
    def test_reset_clears_only_the_named_track(
        self, tracker: ProgressTracker, repositories, review_engine: ReviewEngine
    ) -> None:
        # record_answer registers a review item for each answered symbol, so
        # both tracks have attempts and review items before the reset.
        answer(tracker, "a", track_id="ar:grade1", lesson_id="ar-g1-01")
        answer(tracker, "b", track_id=TRACK)
        assert review_engine.queue("ar:grade1")
        assert review_engine.queue(TRACK)

        tracker.reset_track("ar:grade1")

        assert repositories["attempts"].attempts_for_track("ar:grade1") == []
        assert repositories["attempts"].attempts_for_track(TRACK)
        # queue(), not due_items(): a first correct answer is not due yet.
        assert review_engine.queue("ar:grade1") == []
        assert [item.symbol_text for item in review_engine.queue(TRACK)] == ["b"]

    def test_reset_leaves_the_lesson_catalogue_intact(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        before = repositories["lessons"].count_lessons("en", "grade1")
        assert before > 0
        tracker.reset_track(TRACK)
        assert repositories["lessons"].count_lessons("en", "grade1") == before

    def test_reset_removes_the_cached_lesson_symbols(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        # The cache is keyed by lesson id, so it has to be collected before the
        # progress rows are deleted or it is never cleaned up.
        tracker.start_lesson(LESSON, TRACK)
        assert repositories["settings"].get(f"lesson_symbols:{LESSON}")
        tracker.reset_track(TRACK)
        assert repositories["settings"].get(f"lesson_symbols:{LESSON}") is None

    def test_reset_keeps_another_track_symbol_cache(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        tracker.start_lesson("ar-g1-01", "ar:grade1")
        tracker.reset_track(TRACK)
        assert repositories["settings"].get("lesson_symbols:ar-g1-01")


class TestTrackRollupColumns:
    """The stored aggregate must match the lesson rows it sums.

    ``refresh_track_progress`` builds its value tuple and its column list
    separately, so the two can drift without a single test failing: the
    function's return value was assembled from the same tuple by index and was
    therefore correct, while the row it wrote put every aggregate in the wrong
    column.  A learner who answered two questions correctly was shown twelve
    seconds, and twelve seconds as questions answered.

    These compare what was written against what was returned, which is the only
    way the difference shows up.
    """

    def test_the_stored_row_matches_the_returned_record(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        answer(tracker, "a", elapsed_ms=4_000)
        answer(tracker, "b", elapsed_ms=5_000)
        answer(tracker, "c", correct=False, elapsed_ms=3_000)

        returned = tracker.track_progress(TRACK)
        stored = repositories["lessons"].get_track_progress(TRACK)

        assert returned is not None and stored is not None
        assert stored == returned

    def test_each_aggregate_lands_in_its_own_column(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        answer(tracker, "a", elapsed_ms=4_000)
        answer(tracker, "b", elapsed_ms=5_000)
        answer(tracker, "c", correct=False, elapsed_ms=3_000)
        stored = repositories["lessons"].get_track_progress(TRACK)

        assert stored is not None
        # Three answers: two right, one wrong, twelve seconds.
        assert stored.correct_answers == 2
        assert stored.incorrect_answers == 1
        assert stored.seconds_spent == 12
        assert stored.lessons_started == 1
        assert stored.lessons_completed == 0

    def test_the_rollup_sums_its_lessons(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        other = next(
            entry.lesson_id
            for entry in lesson_engine.lessons("en", "grade1")
            if entry.lesson_id != LESSON
        )
        answer(tracker, "a", elapsed_ms=2_000)
        answer(tracker, "b", lesson_id=other, elapsed_ms=7_000)
        stored = repositories["lessons"].get_track_progress(TRACK)

        assert stored is not None
        assert stored.correct_answers == 2
        assert stored.seconds_spent == 9
        assert stored.lessons_started == 2

    def test_counters_are_integers_not_fractions(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        # The scrambled column order put the 0..1 mastery value into
        # incorrect_answers, which is how the shift was first spotted.
        answer(tracker, "a", elapsed_ms=4_000)
        stored = repositories["lessons"].get_track_progress(TRACK)

        assert stored is not None
        assert isinstance(stored.incorrect_answers, int)
        assert isinstance(stored.correct_answers, int)
        assert 0.0 <= stored.mastery <= 1.0

    def test_a_completed_lesson_is_counted_as_completed(
        self, lesson_engine, tracker: ProgressTracker, repositories
    ) -> None:
        symbols = ("identify:a", "identify:b")
        answer(tracker, "a", expected_symbols=symbols)
        answer(tracker, "b", expected_symbols=symbols)
        stored = repositories["lessons"].get_track_progress(TRACK)

        assert stored is not None
        assert stored.lessons_started == 1
        assert stored.lessons_completed == 1
