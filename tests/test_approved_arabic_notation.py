"""Approved notation reaches development lessons with complete cell sequences."""
import json
from pathlib import Path

from app.braille.engine import BrailleEngine
from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from app.standards.review_decisions import ReviewLog

ROOT = Path(__file__).resolve().parent.parent


def test_approved_values_and_decisions_agree():
    review = json.loads((ROOT / 'source_material/review/arabic_numbers_punctuation_candidates_2026-10-14.json').read_text(encoding='utf-8'))
    standard = StandardRegistry(ROOT / 'standards').standard_for('ar')
    log = ReviewLog.load(ROOT / 'source_material/review/review_records.json')
    engine = BrailleEngine(standard)
    for item in review['records']:
        entry = standard.find(item['symbol'])
        expected = item['candidate_cells'][1:] if item['item'] <= 10 else item['candidate_cells']
        assert [list(c) for c in entry.cells] == expected
        assert entry.verification == 'provisional'
        assert log.latest(entry.entry_id).decision == 'APPROVE'
        if item['item'] <= 10:
            assert engine.convert(item['symbol']).braille == item['candidate_braille']
    assert engine.convert('42').braille == '⠼⠙⠃'
    assert engine.convert('2026').braille == '⠼⠃⠚⠃⠋'
    assert engine.convert('…').braille == '⠄⠄⠄'


def test_notation_lessons_are_safe_and_answers_are_graded():
    engine = LessonEngine(ContentLibrary(ROOT / 'content'), StandardRegistry(ROOT / 'standards'))
    for lesson_id in ['ar-g1-06', 'ar-g1-07']:
        report = engine.safety_for(lesson_id)
        assert report.is_safe, report.reason
        for exercise in engine.session(lesson_id).assessment_exercises:
            assert exercise.check(exercise.expected_answer).correct
            assert not exercise.check('').correct
