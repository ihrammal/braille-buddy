"""Data-access objects.

Every SQL statement in the application lives in this module.  The rest of the
codebase talks to repositories and immutable record dataclasses, which keeps
the storage layout replaceable and makes the repositories trivial to fake in
tests.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.connection import Database
from app.utils.errors import StorageError
from app.utils.logging_setup import get_logger

__all__ = [
    "Repository",
    "ProfileRepository",
    "LessonRepository",
    "AttemptRepository",
    "ReviewRepository",
    "SettingsRepository",
    "StandardsMetadataRepository",
    "EventRepository",
    "LessonProgressRecord",
    "TrackProgressRecord",
    "ReviewItemRecord",
    "AttemptRecord",
    "now_iso",
]

_LOG = get_logger("database.repositories")


def now_iso() -> str:
    """Current UTC time in the SQLite-compatible ISO form."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


# ------------------------------------------------------------------- records
@dataclass(frozen=True, slots=True)
class LessonProgressRecord:
    """Aggregated progress for one lesson."""

    lesson_id: str
    track_id: str
    status: str = "not_started"
    attempts: int = 0
    correct_answers: int = 0
    incorrect_answers: int = 0
    seconds_spent: int = 0
    best_accuracy: float = 0.0
    mastery: float = 0.0
    times_completed: int = 0
    first_started_at: str | None = None
    last_studied_at: str | None = None
    completed_at: str | None = None

    @property
    def total_answers(self) -> int:
        """Correct plus incorrect answers."""
        return self.correct_answers + self.incorrect_answers

    @property
    def accuracy(self) -> float:
        """Fraction of answers that were correct, rounded to four places."""
        if not self.total_answers:
            return 0.0
        return round(self.correct_answers / self.total_answers, 4)

    @property
    def is_completed(self) -> bool:
        """Whether the lesson has been completed at least once."""
        return self.status == "completed"

    @classmethod
    def from_row(cls, row: Any) -> "LessonProgressRecord":
        return cls(
            lesson_id=row["lesson_id"],
            track_id=row["track_id"],
            status=row["status"],
            attempts=row["attempts"],
            correct_answers=row["correct_answers"],
            incorrect_answers=row["incorrect_answers"],
            seconds_spent=row["seconds_spent"],
            best_accuracy=row["best_accuracy"],
            mastery=row["mastery"],
            times_completed=row["times_completed"],
            first_started_at=row["first_started_at"],
            last_studied_at=row["last_studied_at"],
            completed_at=row["completed_at"],
        )


@dataclass(frozen=True, slots=True)
class TrackProgressRecord:
    """Aggregated progress for one ``language:category`` track."""

    track_id: str
    language: str
    category: str
    lessons_total: int = 0
    lessons_started: int = 0
    lessons_completed: int = 0
    correct_answers: int = 0
    incorrect_answers: int = 0
    seconds_spent: int = 0
    mastery: float = 0.0

    @property
    def total_answers(self) -> int:
        """Correct plus incorrect answers."""
        return self.correct_answers + self.incorrect_answers

    @property
    def accuracy(self) -> float:
        """Fraction of answers that were correct."""
        if not self.total_answers:
            return 0.0
        return round(self.correct_answers / self.total_answers, 4)

    @property
    def completion(self) -> float:
        """Fraction of lessons completed, 0.0 - 1.0."""
        if not self.lessons_total:
            return 0.0
        return round(self.lessons_completed / self.lessons_total, 4)

    @classmethod
    def from_row(cls, row: Any) -> "TrackProgressRecord":
        return cls(
            track_id=row["track_id"],
            language=row["language"],
            category=row["category"],
            lessons_total=row["lessons_total"],
            lessons_started=row["lessons_started"],
            lessons_completed=row["lessons_completed"],
            correct_answers=row["correct_answers"],
            incorrect_answers=row["incorrect_answers"],
            seconds_spent=row["seconds_spent"],
            mastery=row["mastery"],
        )


@dataclass(frozen=True, slots=True)
class ReviewItemRecord:
    """One item in the spaced-review queue."""

    id: int
    track_id: str
    symbol_key: str
    symbol_text: str | None = None
    prompt: str | None = None
    answer: str | None = None
    category: str | None = None
    wrong_count: int = 0
    right_streak: int = 0
    lapses: int = 0
    box_index: int = 0
    due_at: str = ""
    added_at: str = ""
    last_reviewed_at: str | None = None
    mastered: bool = False

    @property
    def is_due(self) -> bool:
        """Whether the item may be shown now."""
        due = _parse(self.due_at)
        return not self.mastered and (due is None or due <= datetime.now(timezone.utc))

    @classmethod
    def from_row(cls, row: Any) -> "ReviewItemRecord":
        return cls(
            id=row["id"],
            track_id=row["track_id"],
            symbol_key=row["symbol_key"],
            symbol_text=row["symbol_text"],
            prompt=row["prompt"],
            answer=row["answer"],
            category=row["category"],
            wrong_count=row["wrong_count"],
            right_streak=row["right_streak"],
            lapses=row["lapses"],
            box_index=row["box_index"],
            due_at=row["due_at"],
            added_at=row["added_at"],
            last_reviewed_at=row["last_reviewed_at"],
            mastered=bool(row["mastered"]),
        )


@dataclass(frozen=True, slots=True)
class AttemptRecord:
    """A single answered exercise."""

    track_id: str
    exercise_id: str
    exercise_type: str
    correct: bool
    lesson_id: str | None = None
    symbol_key: str | None = None
    symbol_text: str | None = None
    prompt: str | None = None
    answer: str | None = None
    elapsed_ms: int = 0
    hints_used: int = 0
    attempted_at: str = field(default_factory=now_iso)

    @classmethod
    def from_row(cls, row: Any) -> "AttemptRecord":
        return cls(
            track_id=row["track_id"],
            exercise_id=row["exercise_id"],
            exercise_type=row["exercise_type"],
            correct=bool(row["correct"]),
            lesson_id=row["lesson_id"],
            symbol_key=row["symbol_key"],
            symbol_text=row["symbol_text"],
            prompt=row["prompt"],
            answer=row["answer"],
            elapsed_ms=row["elapsed_ms"],
            hints_used=row["hints_used"],
            attempted_at=row["attempted_at"],
        )


# -------------------------------------------------------------- repositories
class Repository:
    """Base class holding the shared connection."""

    def __init__(self, database: Database) -> None:
        self._db = database

    @property
    def database(self) -> Database:
        """The underlying :class:`~app.database.connection.Database`."""
        return self._db


class ProfileRepository(Repository):
    """The local learner profile.

    Only a display name (which may be empty) and free-form notes are stored.
    No identity, contact or demographic data is collected.
    """

    DEFAULT_ID = "local"

    def ensure_default(self) -> str:
        """Create the default profile if it does not exist and return its id."""
        self._db.execute(
            """
            INSERT OR IGNORE INTO profiles (id, display_name, is_active)
            VALUES (?, '', 1)
            """,
            (self.DEFAULT_ID,),
        )
        return self.DEFAULT_ID

    def active(self) -> dict[str, Any]:
        """Return the active profile as a dictionary."""
        row = self._db.query_one(
            "SELECT * FROM profiles WHERE is_active = 1 ORDER BY created_at LIMIT 1"
        )
        if row is None:
            self.ensure_default()
            row = self._db.query_one("SELECT * FROM profiles WHERE id = ?", (self.DEFAULT_ID,))
        assert row is not None
        data = dict(row)
        try:
            data["settings"] = json.loads(data.get("settings_json") or "{}")
        except json.JSONDecodeError:
            data["settings"] = {}
        return data

    def set_display_name(self, name: str) -> None:
        """Store the learner's chosen display name."""
        self._db.execute(
            "UPDATE profiles SET display_name = ?, last_used_at = ? WHERE id = ?",
            (name[:120], now_iso(), self.ensure_default()),
        )

    def touch(self) -> None:
        """Record that the profile was used."""
        self._db.execute(
            "UPDATE profiles SET last_used_at = ? WHERE id = ?", (now_iso(), self.ensure_default())
        )

    def reset(self) -> None:
        """Delete every profile row (part of a full data reset)."""
        self._db.execute("DELETE FROM profiles")


class LessonRepository(Repository):
    """Lesson registry and lesson/track progress."""

    def register_lesson(
        self,
        *,
        lesson_id: str,
        language: str,
        category: str,
        level: str,
        standard_id: str,
        ordinal: int = 0,
        title: str = "",
        difficulty: int = 1,
        content_hash: str = "",
    ) -> None:
        """Insert or update a lesson record discovered on disk."""
        self._db.execute(
            """
            INSERT INTO lessons
                (lesson_id, language, category, level, standard_id, ordinal, title, difficulty, content_hash, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(lesson_id) DO UPDATE SET
                language = excluded.language,
                category = excluded.category,
                level = excluded.level,
                standard_id = excluded.standard_id,
                ordinal = excluded.ordinal,
                title = excluded.title,
                difficulty = excluded.difficulty,
                content_hash = excluded.content_hash,
                updated_at = excluded.updated_at
            """,
            (
                lesson_id,
                language,
                category,
                level,
                standard_id,
                ordinal,
                title,
                difficulty,
                content_hash,
                now_iso(),
            ),
        )

    def lessons_for_track(self, language: str, category: str) -> list[dict[str, Any]]:
        """Return lesson records for a track, in teaching order."""
        rows = self._db.query_all(
            """
            SELECT * FROM lessons
            WHERE language = ? AND category = ?
            ORDER BY ordinal ASC, lesson_id ASC
            """,
            (language, category),
        )
        return [dict(row) for row in rows]

    def lesson(self, lesson_id: str) -> dict[str, Any] | None:
        """Return one lesson record."""
        row = self._db.query_one("SELECT * FROM lessons WHERE lesson_id = ?", (lesson_id,))
        return dict(row) if row is not None else None

    def count_lessons(self, language: str, category: str) -> int:
        """Number of lessons registered for a track."""
        return int(
            self._db.query_value(
                "SELECT COUNT(*) FROM lessons WHERE language = ? AND category = ?", (language, category)
            )
            or 0
        )

    # ------------------------------------------------------------- progress
    def ensure_lesson_progress(self, lesson_id: str, track_id: str) -> None:
        """Create an empty progress row if the lesson is new."""
        self._db.execute(
            "INSERT OR IGNORE INTO lesson_progress (lesson_id, track_id, first_started_at) VALUES (?, ?, ?)",
            (lesson_id, track_id, now_iso()),
        )

    def get_lesson_progress(self, lesson_id: str) -> LessonProgressRecord | None:
        """Return progress for one lesson, or ``None``."""
        row = self._db.query_one("SELECT * FROM lesson_progress WHERE lesson_id = ?", (lesson_id,))
        return LessonProgressRecord.from_row(row) if row is not None else None

    def lesson_progress_for_track(self, track_id: str) -> list[LessonProgressRecord]:
        """Return every lesson progress row for a track."""
        rows = self._db.query_all(
            "SELECT * FROM lesson_progress WHERE track_id = ? ORDER BY lesson_id", (track_id,)
        )
        return [LessonProgressRecord.from_row(row) for row in rows]

    def touch_lesson_progress(self, lesson_id: str, track_id: str) -> None:
        """Stamp ``last_studied_at`` without touching any counter.

        Used when a lesson screen is opened, so that "Continue learning" knows
        where the user was without counting an answer that never happened.
        """
        self.ensure_lesson_progress(lesson_id, track_id)
        self._db.execute(
            "UPDATE lesson_progress SET first_started_at = COALESCE(first_started_at, ?), last_studied_at = ?"
            " WHERE lesson_id = ?",
            (now_iso(), now_iso(), lesson_id),
        )

    def update_lesson_progress(
        self,
        lesson_id: str,
        track_id: str,
        *,
        correct_delta: int = 0,
        incorrect_delta: int = 0,
        seconds_delta: int = 0,
        mastery: float | None = None,
        status: str | None = None,
    ) -> None:
        """Apply deltas to a lesson's progress row inside one transaction.

        The counters are read first and then written out, rather than being
        incremented in the ``SET`` clause.  SQLite evaluates every ``SET``
        expression against the *pre-update* row, so an accuracy expression such
        as ``(correct_answers + ?)`` inside ``SET`` silently counts the delta
        twice and can report an accuracy above 1.0.
        """
        self.ensure_lesson_progress(lesson_id, track_id)
        now = now_iso()
        with self._db.transaction() as connection:
            row = connection.execute(
                """
                SELECT correct_answers, incorrect_answers, status
                  FROM lesson_progress WHERE lesson_id = ?
                """,
                (lesson_id,),
            ).fetchone()
            if row is None:  # pragma: no cover - ensure_ just created it
                return
            correct = int(row["correct_answers"]) + correct_delta
            incorrect = int(row["incorrect_answers"]) + incorrect_delta
            answered = correct + incorrect
            accuracy = round(correct / answered, 4) if answered else 0.0
            was_completed = row["status"] == "completed"
            now_completed = status == "completed" and not was_completed
            connection.execute(
                """
                UPDATE lesson_progress
                   SET attempts = attempts + 1,
                       correct_answers = ?,
                       incorrect_answers = ?,
                       seconds_spent = MAX(0, seconds_spent + ?),
                       best_accuracy = MAX(best_accuracy, ?),
                       mastery = COALESCE(?, mastery),
                       status = COALESCE(?, status),
                       last_studied_at = ?,
                       times_completed = times_completed + ?,
                       completed_at = CASE WHEN ? = 1 THEN ? ELSE completed_at END
                 WHERE lesson_id = ?
                """,
                (
                    correct,
                    incorrect,
                    seconds_delta,
                    accuracy,
                    mastery,
                    status,
                    now,
                    1 if now_completed else 0,
                    1 if now_completed else 0,
                    now if now_completed else now,
                    lesson_id,
                ),
            )

    def reset_lesson_progress(self, lesson_id: str) -> None:
        """Clear progress for one lesson."""
        self._db.execute("DELETE FROM lesson_progress WHERE lesson_id = ?", (lesson_id,))

    def restore_lesson_progress(
        self,
        lesson_id: str,
        track_id: str,
        *,
        correct: int = 0,
        incorrect: int = 0,
        attempts: int = 0,
        seconds: int = 0,
        mastery: float = 0.0,
        status: str = "not_started",
        last_studied_at: str | None = None,
    ) -> None:
        """Write absolute progress values for one lesson.

        This is the counterpart of :meth:`update_lesson_progress` for restoring
        an export.  Deltas would be wrong here: an imported ``correct`` count
        is a total, not an increment, and adding it to whatever the database
        already holds would double count a lesson that was already studied.
        """
        answered = max(0, correct) + max(0, incorrect)
        accuracy = round(max(0, correct) / answered, 4) if answered else 0.0
        now = now_iso()
        self._db.execute(
            """
            INSERT INTO lesson_progress
                (lesson_id, track_id, status, attempts, correct_answers,
                 incorrect_answers, seconds_spent, best_accuracy, mastery,
                 first_started_at, last_studied_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(lesson_id) DO UPDATE SET
                track_id = excluded.track_id,
                status = excluded.status,
                attempts = excluded.attempts,
                correct_answers = excluded.correct_answers,
                incorrect_answers = excluded.incorrect_answers,
                seconds_spent = excluded.seconds_spent,
                best_accuracy = excluded.best_accuracy,
                mastery = excluded.mastery,
                last_studied_at = COALESCE(excluded.last_studied_at, lesson_progress.last_studied_at),
                completed_at = CASE
                    WHEN excluded.status = 'completed' THEN COALESCE(lesson_progress.completed_at, ?)
                    ELSE lesson_progress.completed_at
                END
            """,
            (
                lesson_id,
                track_id,
                status,
                max(0, attempts),
                max(0, correct),
                max(0, incorrect),
                max(0, seconds),
                accuracy,
                min(1.0, max(0.0, float(mastery))),
                now,
                last_studied_at or now,
                now if status == "completed" else None,
                now,
            ),
        )

    # ---------------------------------------------------------- track rollup
    def refresh_track_progress(self, track_id: str, language: str, category: str) -> TrackProgressRecord:
        """Recompute a track's aggregate row from its lessons."""
        totals = self._db.query_one(
            """
            SELECT
                COALESCE(SUM(correct_answers), 0)   AS correct_answers,
                COALESCE(SUM(incorrect_answers), 0) AS incorrect_answers,
                COALESCE(SUM(seconds_spent), 0)     AS seconds_spent,
                COALESCE(AVG(NULLIF(mastery, 0)), 0) AS mastery,
                COALESCE(SUM(CASE WHEN status <> 'not_started' THEN 1 ELSE 0 END), 0) AS lessons_started,
                COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0)    AS lessons_completed
            FROM lesson_progress
            WHERE track_id = ?
            """,
            (track_id,),
        )
        lessons_total = self.count_lessons(language, category)
        record = TrackProgressRecord(
            track_id=track_id,
            language=language,
            category=category,
            lessons_total=lessons_total,
            lessons_started=int(totals["lessons_started"]),
            lessons_completed=int(totals["lessons_completed"]),
            correct_answers=int(totals["correct_answers"]),
            incorrect_answers=int(totals["incorrect_answers"]),
            seconds_spent=int(totals["seconds_spent"]),
            mastery=round(float(totals["mastery"] or 0.0), 4),
        )
        # The values are named, not positional.  Binding a tuple against this
        # column list silently put every aggregate in the wrong column - a
        # learner who answered 2 questions correctly saw 2 seconds, and 2
        # seconds reported as 2 questions answered - and the return value
        # looked correct because it was built from the same tuple by index.
        self._db.execute(
            """
            INSERT INTO track_progress
                (track_id, language, category, lessons_total, lessons_started, lessons_completed,
                 correct_answers, incorrect_answers, seconds_spent, mastery, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(track_id) DO UPDATE SET
                language = excluded.language,
                category = excluded.category,
                lessons_total = excluded.lessons_total,
                lessons_started = excluded.lessons_started,
                lessons_completed = excluded.lessons_completed,
                correct_answers = excluded.correct_answers,
                incorrect_answers = excluded.incorrect_answers,
                seconds_spent = excluded.seconds_spent,
                mastery = excluded.mastery,
                updated_at = excluded.updated_at
            """,
            (
                record.track_id,
                record.language,
                record.category,
                record.lessons_total,
                record.lessons_started,
                record.lessons_completed,
                record.correct_answers,
                record.incorrect_answers,
                record.seconds_spent,
                record.mastery,
                now_iso(),
            ),
        )
        return record

    def get_track_progress(self, track_id: str) -> TrackProgressRecord | None:
        """Return the aggregate row for a track."""
        row = self._db.query_one("SELECT * FROM track_progress WHERE track_id = ?", (track_id,))
        return TrackProgressRecord.from_row(row) if row is not None else None

    def all_track_progress(self) -> list[TrackProgressRecord]:
        """Return every track aggregate, ordered by track id."""
        rows = self._db.query_all("SELECT * FROM track_progress ORDER BY track_id")
        return [TrackProgressRecord.from_row(row) for row in rows]

    def tracks_with_lesson_progress(self) -> list[tuple[str, str, str]]:
        """Return ``(track_id, language, category)`` for every track that has
        lesson progress.

        This is the list to rebuild aggregates from.  It reads
        :attr:`all_track_progress` for the wrong thing: a track only has a row
        there once an aggregate has been computed, so after a reset that
        deletes the aggregates there is nothing left to iterate and nothing
        would be recomputed.
        """
        rows = self._db.query_all(
            """
            SELECT DISTINCT lp.track_id, l.language, l.category
            FROM lesson_progress AS lp
            JOIN lessons AS l ON l.lesson_id = lp.lesson_id
            ORDER BY lp.track_id
            """
        )
        return [(str(r["track_id"]), str(r["language"]), str(r["category"])) for r in rows]

    def last_studied_lesson(self) -> dict[str, Any] | None:
        """Return the most recently studied lesson, used by Continue Learning."""
        row = self._db.query_one(
            """
            SELECT lp.*, l.language, l.category, l.title
            FROM lesson_progress AS lp
            JOIN lessons AS l ON l.lesson_id = lp.lesson_id
            WHERE lp.last_studied_at IS NOT NULL
            ORDER BY datetime(lp.last_studied_at) DESC
            LIMIT 1
            """
        )
        return dict(row) if row is not None else None

    def reset_all(self) -> None:
        """Clear every progress row (part of a full data reset)."""
        self._db.execute("DELETE FROM lesson_progress")
        self._db.execute("DELETE FROM track_progress")

    def reset_track(self, track_id: str) -> None:
        """Clear only the lesson-progress rows belonging to *track_id*.

        The lessons themselves are kept: they are the catalogue, not user
        data, and are re-registered from the content directory on next start.
        """
        self._db.execute("DELETE FROM lesson_progress WHERE track_id = ?", (track_id,))
        language, _, category = track_id.partition(":")
        self._db.execute("DELETE FROM track_progress WHERE track_id = ?", (track_id,))
        if language and category:
            self.refresh_track_progress(track_id, language, category)


class AttemptRepository(Repository):
    """Append-only log of answered exercises."""

    def record(self, attempt: AttemptRecord) -> int:
        """Insert one attempt and return its row id."""
        cursor = self._db.execute(
            """
            INSERT INTO exercise_attempts
                (lesson_id, track_id, exercise_id, exercise_type, symbol_key, symbol_text,
                 prompt, answer, correct, elapsed_ms, hints_used, attempted_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt.lesson_id,
                attempt.track_id,
                attempt.exercise_id,
                attempt.exercise_type,
                attempt.symbol_key,
                attempt.symbol_text,
                _clip(attempt.prompt),
                _clip(attempt.answer),
                1 if attempt.correct else 0,
                max(0, int(attempt.elapsed_ms)),
                max(0, int(attempt.hints_used)),
                attempt.attempted_at,
            ),
        )
        return int(cursor.lastrowid or 0)

    def attempts_for_lesson(self, lesson_id: str) -> list[AttemptRecord]:
        """Every attempt for one lesson, oldest first."""
        rows = self._db.query_all(
            "SELECT * FROM exercise_attempts WHERE lesson_id = ? ORDER BY id", (lesson_id,)
        )
        return [AttemptRecord.from_row(row) for row in rows]

    def attempts_for_track(self, track_id: str, *, limit: int = 200) -> list[AttemptRecord]:
        """The most recent attempts for a track."""
        rows = self._db.query_all(
            "SELECT * FROM exercise_attempts WHERE track_id = ? ORDER BY id DESC LIMIT ?",
            (track_id, limit),
        )
        return [AttemptRecord.from_row(row) for row in rows]

    def symbol_stats(self, track_id: str) -> dict[str, tuple[int, int]]:
        """Return ``{symbol_key: (correct, incorrect)}`` for a track."""
        rows = self._db.query_all(
            """
            SELECT symbol_key,
                   SUM(correct)                AS right_count,
                   SUM(1 - correct)            AS wrong_count
            FROM exercise_attempts
            WHERE track_id = ? AND symbol_key IS NOT NULL AND symbol_key <> ''
            GROUP BY symbol_key
            """,
            (track_id,),
        )
        return {row["symbol_key"]: (int(row["right_count"]), int(row["wrong_count"])) for row in rows}

    def total_time_ms(self, track_id: str) -> int:
        """Total time spent answering exercises in a track, in milliseconds."""
        return int(
            self._db.query_value(
                "SELECT COALESCE(SUM(elapsed_ms), 0) FROM exercise_attempts WHERE track_id = ?",
                (track_id,),
            )
            or 0
        )

    def clear(self) -> None:
        """Delete every attempt row."""
        self._db.execute("DELETE FROM exercise_attempts")

    def clear_track(self, track_id: str) -> None:
        """Delete only the attempts belonging to *track_id*."""
        self._db.execute("DELETE FROM exercise_attempts WHERE track_id = ?", (track_id,))


class ReviewRepository(Repository):
    """The spaced-review queue."""

    def add_or_update(
        self,
        *,
        track_id: str,
        symbol_key: str,
        symbol_text: str = "",
        prompt: str = "",
        answer: str = "",
        category: str = "",
        was_correct: bool,
        due_at: str | None = None,
    ) -> ReviewItemRecord:
        """Insert a new review item or apply a review outcome to an existing one."""
        now = now_iso()
        existing = self._db.query_one(
            "SELECT * FROM review_items WHERE track_id = ? AND symbol_key = ?", (track_id, symbol_key)
        )
        if existing is None:
            self._db.execute(
                """
                INSERT INTO review_items
                    (track_id, symbol_key, symbol_text, prompt, answer, category,
                     wrong_count, right_streak, box_index, due_at, added_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    track_id,
                    symbol_key,
                    _clip(symbol_text, 200),
                    _clip(prompt),
                    _clip(answer, 200),
                    category,
                    0 if was_correct else 1,
                    1 if was_correct else 0,
                    0,
                    due_at or now,
                    now,
                ),
            )
        else:
            wrong = int(existing["wrong_count"]) + (0 if was_correct else 1)
            streak = int(existing["right_streak"]) + 1 if was_correct else 0
            self._db.execute(
                """
                UPDATE review_items
                   SET symbol_text = COALESCE(NULLIF(?, ''), symbol_text),
                       prompt = COALESCE(NULLIF(?, ''), prompt),
                       answer = COALESCE(NULLIF(?, ''), answer),
                       category = COALESCE(NULLIF(?, ''), category),
                       wrong_count = ?, right_streak = ?, mastered = 0,
                       lapses = lapses + CASE WHEN ? = 0 THEN 1 ELSE 0 END,
                       due_at = ?, last_reviewed_at = ?
                 WHERE id = ?
                """,
                (
                    _clip(symbol_text, 200),
                    _clip(prompt),
                    _clip(answer, 200),
                    category,
                    wrong,
                    streak,
                    1 if was_correct else 0,
                    due_at or now,
                    now,
                    existing["id"],
                ),
            )
        item = self._db.query_one(
            "SELECT * FROM review_items WHERE track_id = ? AND symbol_key = ?", (track_id, symbol_key)
        )
        assert item is not None
        return ReviewItemRecord.from_row(item)

    def get(self, item_id: int) -> ReviewItemRecord | None:
        """Return one review item by id, or ``None``."""
        row = self._db.query_one("SELECT * FROM review_items WHERE id = ?", (item_id,))
        return ReviewItemRecord.from_row(row) if row is not None else None

    def set_box(self, item_id: int, box_index: int, due_at: str, mastered: bool) -> None:
        """Store the outcome of a review session for one item.

        The ``right_streak``/``wrong_count`` counters are owned by
        :meth:`add_or_update`; this method only moves the item between boxes so
        the streak is never counted twice for one answer.
        """
        self._db.execute(
            """
            UPDATE review_items
               SET box_index = ?, due_at = ?, mastered = ?, last_reviewed_at = ?
             WHERE id = ?
            """,
            (box_index, due_at, 1 if mastered else 0, now_iso(), item_id),
        )

    def due_items(self, track_id: str | None = None, *, limit: int = 50) -> list[ReviewItemRecord]:
        """Items ready to be reviewed, hardest first."""
        if track_id:
            rows = self._db.query_all(
                """
                SELECT * FROM review_items
                WHERE track_id = ? AND mastered = 0 AND datetime(due_at) <= datetime('now')
                ORDER BY wrong_count DESC, datetime(due_at) ASC
                LIMIT ?
                """,
                (track_id, limit),
            )
        else:
            rows = self._db.query_all(
                """
                SELECT * FROM review_items
                WHERE mastered = 0 AND datetime(due_at) <= datetime('now')
                ORDER BY wrong_count DESC, datetime(due_at) ASC
                LIMIT ?
                """,
                (limit,),
            )
        return [ReviewItemRecord.from_row(row) for row in rows]

    def all_items(self, track_id: str | None = None) -> list[ReviewItemRecord]:
        """Every review item, regardless of due date."""
        if track_id:
            rows = self._db.query_all(
                "SELECT * FROM review_items WHERE track_id = ? ORDER BY wrong_count DESC", (track_id,)
            )
        else:
            rows = self._db.query_all("SELECT * FROM review_items ORDER BY wrong_count DESC")
        return [ReviewItemRecord.from_row(row) for row in rows]

    def count_due(self, track_id: str | None = None) -> int:
        """How many items are due right now."""
        if track_id:
            return int(
                self._db.query_value(
                    """
                    SELECT COUNT(*) FROM review_items
                    WHERE track_id = ? AND mastered = 0 AND datetime(due_at) <= datetime('now')
                    """,
                    (track_id,),
                )
                or 0
            )
        return int(
            self._db.query_value(
                """
                SELECT COUNT(*) FROM review_items
                WHERE mastered = 0 AND datetime(due_at) <= datetime('now')
                """
            )
            or 0
        )

    def remove(self, item_id: int) -> None:
        """Delete one review item."""
        self._db.execute("DELETE FROM review_items WHERE id = ?", (item_id,))

    def clear(self) -> None:
        """Empty the whole review queue."""
        self._db.execute("DELETE FROM review_items")

    def clear_track(self, track_id: str) -> None:
        """Empty the review queue for *track_id* only."""
        self._db.execute("DELETE FROM review_items WHERE track_id = ?", (track_id,))

    def restore_item(
        self,
        *,
        track_id: str,
        symbol_key: str,
        symbol_text: str = "",
        wrong_count: int = 0,
        box_index: int = 0,
        due_at: str | None = None,
        mastered: bool = False,
    ) -> None:
        """Write absolute values for one review item, for restoring an export.

        Mirrors :meth:`add_or_update` in writing the row directly, because
        replaying a restored item through the review outcome path would count
        the wrong answers a second time.
        """
        now = now_iso()
        self._db.execute(
            """
            INSERT INTO review_items
                (track_id, symbol_key, symbol_text, wrong_count, box_index,
                 mastered, due_at, added_at, last_reviewed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(track_id, symbol_key) DO UPDATE SET
                symbol_text = CASE WHEN excluded.symbol_text <> '' THEN excluded.symbol_text
                                   ELSE review_items.symbol_text END,
                wrong_count = excluded.wrong_count,
                box_index = excluded.box_index,
                mastered = excluded.mastered,
                due_at = excluded.due_at,
                last_reviewed_at = excluded.last_reviewed_at
            """,
            (
                track_id,
                symbol_key,
                _clip(symbol_text, 200),
                max(0, wrong_count),
                max(0, box_index),
                1 if mastered else 0,
                due_at or now,
                now,
                now,
            ),
        )


class SettingsRepository(Repository):
    """Typed key/value settings storage."""

    def set(self, key: str, value: Any, kind: str = "string") -> None:
        """Store one setting, inferring ``kind`` from the Python type when omitted."""
        if kind == "string":
            kind = {bool: "bool", int: "int", float: "float"}.get(type(value), "string")
        encoded = json.dumps(value) if kind != "string" else str(value)
        self._db.execute(
            """
            INSERT INTO settings (key, value, kind, updated_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, kind = excluded.kind,
                                          updated_at = excluded.updated_at
            """,
            (key, encoded, kind, now_iso()),
        )

    def get(self, key: str, default: Any = None) -> Any:
        """Read one setting, returning *default* when absent or unreadable."""
        row = self._db.query_one("SELECT value, kind FROM settings WHERE key = ?", (key,))
        if row is None:
            return default
        raw, kind = row["value"], row["kind"]
        try:
            if kind == "bool":
                return raw == "true"
            if kind == "int":
                return int(raw)
            if kind == "float":
                return float(raw)
            if kind in ("json", "choice"):
                return json.loads(raw)
        except (ValueError, json.JSONDecodeError):
            if kind == "choice":
                # Older builds stored choices without JSON quoting.
                return raw
            _LOG.warning("Setting %s has an unreadable value; using the default", key)
            return default
        return raw

    def all(self) -> dict[str, Any]:
        """Every stored setting as a plain dictionary."""
        result: dict[str, Any] = {}
        for row in self._db.query_all("SELECT key, value, kind FROM settings"):
            result[row["key"]] = self.get(row["key"])
        return result

    def remove(self, key: str) -> None:
        """Delete one setting."""
        self._db.execute("DELETE FROM settings WHERE key = ?", (key,))

    def clear(self) -> None:
        """Delete every setting."""
        self._db.execute("DELETE FROM settings")

    # -------------------------------------------------------- internal storage
    # The progress tracker caches per-lesson bookkeeping (the taught-symbol
    # list) under keys derived from lesson ids, which are not user settings and
    # must not go through validation or change notification.  ``SettingsManager``
    # exposes the same three helpers for the same purpose, out of the same
    # reason; the repository offers them directly so that any consumer that
    # holds only the repository can still store and read those keys.

    def put_internal(self, key: str, value: Any, kind: str = "json") -> None:
        """Store a bookkeeping value under *key*, bypassing validation."""
        self.set(key, value, kind)

    def get_internal(self, key: str, default: Any = None) -> Any:
        """Read a value written by :meth:`put_internal`."""
        return self.get(key, default)

    def remove_internal(self, key: str) -> None:
        """Delete a value written by :meth:`put_internal`, if it is there."""
        self.remove(key)


class StandardsMetadataRepository(Repository):
    """Records which standards dataset was loaded and its verification state."""

    def upsert(
        self,
        *,
        standard_id: str,
        name: str,
        language: str,
        version: str,
        dataset_path: str,
        dataset_hash: str,
        entry_count: int,
        verified_count: int,
        pending_count: int,
        summary: dict[str, Any],
    ) -> None:
        """Insert or update the metadata row for one dataset."""
        self._db.execute(
            """
            INSERT INTO standards_metadata
                (standard_id, name, language, version, dataset_path, dataset_hash,
                 entry_count, verified_count, pending_count, summary_json, loaded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(standard_id) DO UPDATE SET
                name = excluded.name,
                language = excluded.language,
                version = excluded.version,
                dataset_path = excluded.dataset_path,
                dataset_hash = excluded.dataset_hash,
                entry_count = excluded.entry_count,
                verified_count = excluded.verified_count,
                pending_count = excluded.pending_count,
                summary_json = excluded.summary_json,
                loaded_at = excluded.loaded_at
            """,
            (
                standard_id,
                name,
                language,
                version,
                dataset_path,
                dataset_hash,
                entry_count,
                verified_count,
                pending_count,
                json.dumps(summary, ensure_ascii=False),
                now_iso(),
            ),
        )

    def all(self) -> list[dict[str, Any]]:
        """Every stored dataset record."""
        return [dict(row) for row in self._db.query_all("SELECT * FROM standards_metadata ORDER BY standard_id")]

    def get(self, standard_id: str) -> dict[str, Any] | None:
        """One dataset record."""
        row = self._db.query_one("SELECT * FROM standards_metadata WHERE standard_id = ?", (standard_id,))
        return dict(row) if row is not None else None


class EventRepository(Repository):
    """A coarse, non-identifying application event log."""

    def log(self, event: str, detail: str = "") -> None:
        """Record one event.  Details are truncated and never contain free text answers."""
        if not event:
            return
        self._db.execute(
            "INSERT INTO app_events (event, detail) VALUES (?, ?)", (event[:60], _clip(detail, 80))
        )

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        """The most recent events, newest first."""
        rows = self._db.query_all("SELECT * FROM app_events ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]

    def clear(self) -> None:
        """Delete the event log."""
        self._db.execute("DELETE FROM app_events")


def due_in(days: float) -> str:
    """ISO timestamp *days* from now, used by the review scheduler."""
    return _iso(datetime.now(timezone.utc) + timedelta(days=days))


def _clip(value: str | None, limit: int = 500) -> str | None:
    """Truncate a string so no free-text answer can grow without bound."""
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"
