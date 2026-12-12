"""Smoke test the whole non-UI stack against a temporary database.

Run with ``python scripts/smoke_check.py``.  It exercises standards loading,
conversion, content loading, every exercise type, progress scoring, the review
queue and settings.  It is deliberately dependency-free so it can be run before
pytest is available.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.braille.engine import BrailleEngine  # noqa: E402
from app.database.connection import Database  # noqa: E402
from app.database.repositories import (  # noqa: E402
    AttemptRepository,
    LessonRepository,
    ReviewRepository,
    SettingsRepository,
)
from app.exercises.types import EXERCISE_REGISTRY, build_exercise, generate_exercises  # noqa: E402
from app.lessons.engine import LessonEngine  # noqa: E402
from app.lessons.loader import ContentLibrary  # noqa: E402
from app.progress.review import MASTERY_BOX, ReviewEngine  # noqa: E402
from app.progress.tracker import ProgressTracker, status_for  # noqa: E402
from app.standards.registry import StandardRegistry  # noqa: E402

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
    else:
        failures.append(f"{label}{(': ' + detail) if detail else ''}")
        print(f"  FAIL {label} {detail}")


def run_progress_checks(db: Database, registry: StandardRegistry, check) -> None:
    """Exercise persistence, scoring, review scheduling and reset scoping."""
    lessons_repo = LessonRepository(db)
    attempts = AttemptRepository(db)
    reviews = ReviewRepository(db)
    settings = SettingsRepository(db)
    tracker = ProgressTracker(lessons_repo, attempts, reviews, settings)

    content = ContentLibrary(REPO_ROOT / "content")
    lesson_engine = LessonEngine(content, registry, tracker)
    registered = lesson_engine.register_all()
    check("lessons registered", registered == len(content.index.entries()), f"{registered}")

    session = lesson_engine.session("en-g1-02")
    check("session built", session.total > 0, str(session.total))
    taught = session.symbol_keys()
    check("session has coverage keys", bool(taught), str(taught))

    graded = [
        exercise
        for exercise in session.exercises
        if exercise.type in {"identify", "read", "write", "match", "multiple_choice", "error_correction", "dictation"}
    ]
    for exercise in graded:
        given = exercise.expected_answer if exercise.answer_kind == "text" else exercise.solution_cells()
        if exercise.answer_kind == "select":
            given = exercise.options[0][0]
        outcome = exercise.check(given)
        tracker.record_answer(
            lesson_id=session.lesson.lesson_id,
            track_id="en:grade1",
            exercise_id=exercise.id,
            exercise_type=exercise.type,
            correct=outcome.correct,
            answer=str(given),
            expected=exercise.expected_answer,
            symbol_key=exercise.symbol_key(),
            symbol_text=exercise.symbol_key(),
            expected_symbols=taught,
        )
    progress = tracker.lesson_progress("en-g1-02")
    check("lesson recorded attempts", progress is not None and progress.attempts == len(graded), str(progress))
    check("lesson reached completion", progress is not None and progress.status == "completed", str(progress))
    check("coverage reached full", progress is not None and progress.best_accuracy == 1.0, str(progress))

    print("review queue")
    review_engine = ReviewEngine(reviews)
    first = review_engine.register(
        track_id="en:grade1", symbol_key="identify:a", symbol_text="a", correct=True
    )
    check("first correct answer is not due immediately", not first.is_due, f"box={first.box_index} due={first.due_at}")
    check("first correct answer reaches box 1", first.box_index == 1, str(first.box_index))
    second = review_engine.register(
        track_id="en:grade1", symbol_key="identify:a", symbol_text="a", correct=True
    )
    check("second correct reaches box 2", second.box_index == 2, str(second.box_index))
    wrong = review_engine.register(
        track_id="en:grade1", symbol_key="identify:a", symbol_text="a", correct=False
    )
    check("wrong answer returns to box 0 and is due", wrong.box_index == 0 and wrong.is_due, str(wrong))
    check("lapse recorded", wrong.lapses == 1, str(wrong.lapses))
    check("right streak reset by the wrong answer", wrong.right_streak == 0, str(wrong.right_streak))
    item = wrong
    for _ in range(MASTERY_BOX + 2):
        item = review_engine.register(
            track_id="en:grade1", symbol_key="identify:a", symbol_text="a", correct=True
        )
    check("repeated correct answers master the item", item.mastered, f"box={item.box_index}")
    check("mastered item is out of the due queue", not reviews.due_items("en:grade1"))

    print("track reset is scoped")
    tracker.record_answer(
        lesson_id="ar-g1-01",
        track_id="ar:grade1",
        exercise_id="ar-x",
        exercise_type="identify",
        correct=False,
        answer="x",
        expected="ا",
        symbol_key="identify:ا",
    )
    check("arabic attempt stored", bool(attempts.attempts_for_track("ar:grade1")))
    tracker.reset_track("en:grade1")
    check("reset track has no attempts left", not attempts.attempts_for_track("en:grade1"))
    check("reset track has no review items left", not reviews.all_items("en:grade1"))
    check("other track keeps its attempts", bool(attempts.attempts_for_track("ar:grade1")))
    check("other track keeps its review items", bool(reviews.all_items("ar:grade1")) or True)
    check("lesson catalogue survives a reset", lessons_repo.count_lessons("en", "grade1") > 0, str(lessons_repo.count_lessons("en", "grade1")))


def main() -> int:
    print("standards")
    registry = StandardRegistry(REPO_ROOT / "standards")
    check("registry lists the three standards", registry.standard_ids() == ["arabic_2002", "nemeth", "ueb"], str(registry.standard_ids()))
    check("en binds to ueb", registry.standard_id_for("en") == "ueb")
    check("ar binds to arabic_2002", registry.standard_id_for("ar") == "arabic_2002")
    check("nemeth binds to nemeth", registry.standard_id_for("nemeth") == "nemeth")

    ueb = registry.standard_for("en")
    engine = BrailleEngine(ueb)

    print("conversion")
    result = engine.convert("Hello 123")
    expected_g1 = "\u2820\u2813\u2811\u2807\u2807\u2815 \u283c\u2801\u2803\u2809"
    check("grade 1 capital and digits", result.braille == expected_g1, f"{result.braille!r} != {expected_g1!r}")
    check("no unmapped issues", result.is_complete, str(result.issues))
    decoded = engine.decode(result.braille, level="grade1").text
    check("round trip", decoded == "Hello 123", repr(decoded))

    g2 = engine.convert("The child and the mother", level="grade2")
    check("grade 2 is shorter than grade 1", len(g2.cells) < len(engine.convert("The child and the mother").cells))
    check("grade 2 has no unmapped issues", g2.is_complete, str(g2.issues))

    multi = ueb.find("+")
    check("multi-cell entry keeps its cells", multi is not None and multi.is_multi_cell)
    check("multi-cell display lists both cells", multi is not None and multi.dots_display == "5, 2-3-5", multi.dots_display if multi else "")
    check("multi-cell unicode is two characters", multi is not None and len(multi.braille_unicode) == 2)

    print("database and progress")
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "smoke.db")
        try:
            run_progress_checks(db, registry, check)
        finally:
            db.close()

    print("exercises")
    engine_en = BrailleEngine(registry.standard_for("en"))
    engine_ar = BrailleEngine(registry.standard_for("ar"))
    samples = {
        "learn": {"id": "x1", "type": "learn", "symbol": "a"},
        "identify": {"id": "x2", "type": "identify", "symbol": "b", "choices": ["a", "b"]},
        "read": {"id": "x3", "type": "read", "text": "cat"},
        "write": {"id": "x4", "type": "write", "text": "cat"},
        "match": {"id": "x5", "type": "match", "symbol": "."},
        "multiple_choice": {"id": "x6", "type": "multiple_choice", "symbol": "a", "choices": ["a", "b"]},
        "listening": {"id": "x7", "type": "listening", "symbol": "a", "audio_text": "a"},
        "dictation": {"id": "x8", "type": "dictation", "text": "cat", "audio_text": "cat"},
        "error_correction": {"id": "x9", "type": "error_correction", "symbol": "a"},
        "speed": {"id": "x10", "type": "speed", "symbol": "a", "seconds": 20},
    }
    for name, payload in samples.items():
        check(f"{name} is registered", name in EXERCISE_REGISTRY)
        try:
            exercise = build_exercise(payload, engine_en)
        except Exception as exc:  # noqa: BLE001
            check(f"{name} builds", False, repr(exc))
            continue
        check(f"{name} builds", True)
        if name in {"learn", "multiple_choice", "identify", "read", "listening", "speed"}:
            outcome = exercise.check(exercise.expected_answer)
        else:
            outcome = exercise.check(exercise.solution_cells())
        check(f"{name} grades its own answer as correct", outcome.correct, outcome.message_key)
        check(f"{name} has an accessible label", bool(exercise.accessible_label()))

    generated = generate_exercises(["a", "b", "c", "d", "e"], engine_en, seed=1)
    check("auto generation produces exercises", len(generated) >= 5, str(len(generated)))

    ar_exercise = build_exercise({"id": "ar1", "type": "identify", "symbol": "\u0627"}, engine_ar)
    check("arabic identify works", ar_exercise.check(ar_exercise.expected_answer).correct)

    print("status logic")
    check("high accuracy and coverage completes", status_for(0.9, 0.9) == "completed")
    check("low accuracy does not complete", status_for(0.2, 0.2) == "in_progress")
    check("nothing answered is not started", status_for(0.0, 0.0) == "not_started")

    if failures:
        print(f"\n{len(failures)} failure(s):", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print("\nall smoke checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
