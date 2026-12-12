"""Isolated practice uses complete reviewed cells without enabling translation."""
import json
import shutil
from pathlib import Path

import pytest

from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from app.utils.errors import ContentError

ROOT = Path(__file__).resolve().parent.parent
LESSONS = sorted((ROOT / "content/ar").glob("*/*_reviewed_symbols_*.json"))


def engine(content=ROOT / "content"):
    return LessonEngine(ContentLibrary(content), StandardRegistry(ROOT / "standards"))


@pytest.mark.parametrize("path", LESSONS, ids=lambda p: p.stem)
def test_complete_cells_and_rejected_partial_answers(path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    lesson_engine = engine()
    assert lesson_engine.safety_for(payload["id"]).is_safe
    exercises = lesson_engine.session(payload["id"]).assessment_exercises
    assert 1 <= len(exercises) <= 8
    assert len(exercises) == len(payload["symbols"])
    for exercise, raw in zip(exercises, payload["exercises"]):
        assert exercise.solution_cells() == tuple(tuple(c) for c in raw["solution"])
        assert exercise.check(exercise.expected_answer).correct
        assert not exercise.check("").correct
        assert not exercise.check([*exercise.solution_cells(), (1,)]).correct
        if len(exercise.solution_cells()) > 1:
            assert not exercise.check(exercise.solution_cells()[1:]).correct
            if exercise.solution_cells()[::-1] != exercise.solution_cells():
                assert not exercise.check(exercise.solution_cells()[::-1]).correct
        assert exercise.symbol in exercise.spoken_prompt()


@pytest.mark.parametrize("change", ["cells", "symbol", "missing", "type"])
def test_stale_or_invalid_reference_exercises_are_blocked(tmp_path, change):
    target = tmp_path / "content"
    shutil.copytree(ROOT / "content", target)
    path = target / "ar/grade2/10_reviewed_symbols_01.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    exercise = payload["exercises"][0]
    if change == "cells":
        exercise["solution"] = [[6]]
    elif change == "symbol":
        exercise["symbol"] = "ا"
    elif change == "missing":
        exercise["reference_entry_id"] = "no-such-entry"
    else:
        exercise["type"] = "identify"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    if change == "type":
        with pytest.raises(ContentError):
            engine(target).session(payload["id"])
    else:
        assert not engine(target).safety_for(payload["id"]).is_safe


def test_reference_curriculum_does_not_enable_automatic_contractions():
    lesson_engine = engine()
    assert len(LESSONS) == 78
    assert lesson_engine.next_lesson("ar", "grade2").lesson_id == "ar-g2-01"
    assert not lesson_engine.track_availability("ar", "grade2").available
    assert lesson_engine.safety_for("ar-g2-01").is_safe
    assert lesson_engine.safety_for("ar-g2-02").is_safe
    assert not any(e.entry_id.startswith("arabic-chemical-elements-review-")
                   for e in lesson_engine.engine_for("ar").entry_pool(level="science"))


def test_home_lists_isolated_contractions_when_generated_practice_is_blocked(
        qapp, settings_manager, lesson_engine, tracker, review_engine, registry):
    from app.config.i18n import get_translator
    from app.ui.screens.base import ScreenContext
    from app.ui.screens.home import HomeScreen

    settings_manager.set("learning_language", "ar")
    settings_manager.set("learning_category", "grade2")
    context = ScreenContext(translator=get_translator(), settings=settings_manager,
        lesson_engine=lesson_engine, tracker=tracker, review_engine=review_engine,
        registry=registry, speech=None, config=None)
    home = HomeScreen(context)
    home.became_active()
    assert home._list.count() == 35
    assert home._continue.isEnabled()
    assert home._lessons[0].lesson_id == "ar-g2-01"
    assert {"ar-g2-01", "ar-g2-02"} <= {e.lesson_id for e in home._lessons}
    home.close()


def test_october_19_approvals_have_complete_new_lesson_coverage():
    from app.standards.review_decisions import ReviewLog
    from scripts.import_iman_remaining_review import parse_sheet

    log = ReviewLog.load(ROOT / "source_material/review/review_records.json")
    expected = {}
    for batch in ("008", "009"):
        for item in parse_sheet(ROOT / f"source_material/review_archive/iman-2026-10-22/arabic-contractions-review-{batch}.txt")["items"]:
            assert item["decision"] == "approve"
            expected[item["review_id"]] = item["cells"]
            record = log.entries[item["review_id"]][-1]
            assert record.review_date == ("2026-10-20" if batch == "009" else "2026-10-19")
            assert record.decision == "APPROVE"
    actual = {}
    library = ContentLibrary(ROOT / "content")
    for number in range(27, 33):
        lesson = library.load(f"ar-g2-{number:02}")
        assert lesson.prerequisites == (f"ar-g2-{number - 1:02}",)
        for exercise in lesson.exercises:
            assert exercise["reference_entry_id"] not in actual
            actual[exercise["reference_entry_id"]] = exercise["solution"]
    assert len(expected) == 44
    assert actual == expected
    # The previously completed final group keeps its three original targets.
    assert len(library.load("ar-g2-26").exercises) == 3


def test_lesson_rebuild_preserves_existing_files(tmp_path):
    from scripts.build_approved_reference_lessons import build

    for directory in ("content", "standards", "source_material/review"):
        shutil.copytree(ROOT / directory, tmp_path / directory)
    before = {path.relative_to(tmp_path): path.read_bytes()
              for path in (tmp_path / "content/ar").glob("*/*_reviewed_symbols_*.json")}
    assert len(build(tmp_path)) == 78
    assert all((tmp_path / path).read_bytes() == data for path, data in before.items())
