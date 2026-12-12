"""Signed technical cells reach the dataset without enabling context rules."""
import json
from pathlib import Path

from app.braille.engine import BrailleEngine
from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from app.standards.review_decisions import ReviewLog

ROOT = Path(__file__).resolve().parent.parent


def test_technical_approvals_preserve_cells_and_citations():
    batch = json.loads((ROOT / "source_material/review/arabic_technical_candidates_001.json").read_text(encoding="utf-8"))
    standard = StandardRegistry(ROOT / "standards").standard_for("ar")
    log = ReviewLog.load(ROOT / "source_material/review/review_records.json")
    assert len(batch["records"]) == 39
    for item in batch["records"]:
        entry = next(e for e in standard.iter_entries() if e.entry_id == item["entry_id"])
        assert [list(c) for c in entry.cells] == item["approved_cells"]
        assert entry.symbol == item["approved_symbol"]
        assert entry.verification == "provisional"
        # The log is keyed by entry_id alone and some ids collide with the UEB
        # dataset, so filter to this standard's records before reading the
        # decision. Trusting latest(id) would return the wrong standard's row.
        records = [
            r for r in log.entries.get(entry.entry_id, [])
            if r.standard == "arabic_2002"
        ]
        assert records, f"{item['entry_id']} has no Arabic review record"
        decision = records[-1]
        assert decision.decision == "APPROVE"
        assert decision.review_date == "2026-10-15"
        assert f'PDF p.{item["source_pdf_page"]}' in decision.source_location
        assert json.loads(decision.reviewed_value) == item["approved_cells"]
    assert standard.find("ملم³", table="science").cells[-1] == (2, 5)
    assert standard.find("برمج", table="grade2").cells == ((4,), (1, 2))
    assert standard.find("بموجب", table="grade2") is None


def test_contraction_cells_do_not_enable_unreviewed_translation():
    standard = StandardRegistry(ROOT / "standards").standard_for("ar")
    engine = BrailleEngine(standard)
    lessons = LessonEngine(ContentLibrary(ROOT / "content"), StandardRegistry(ROOT / "standards"))
    assert not lessons.track_availability("ar", "grade2").available
    for entry in standard.table("grade2"):
        if entry.verification == "provisional":
            assert not entry.is_contraction
            assert engine.convert(entry.symbol, level="grade2").braille == engine.convert(entry.symbol, level="grade1").braille


def test_approved_operations_lesson_grades_complete_signs():
    engine = LessonEngine(ContentLibrary(ROOT / "content"), StandardRegistry(ROOT / "standards"))
    assert engine.safety_for("ar-math-01").is_safe
    exercises = engine.session("ar-math-01").assessment_exercises
    assert len(exercises) == 4
    for exercise in exercises:
        assert len(exercise.solution_cells()) == 2
        assert exercise.check(exercise.expected_answer).correct
        assert not exercise.check("").correct
        assert not exercise.check([exercise.solution_cells()[-1]]).correct
