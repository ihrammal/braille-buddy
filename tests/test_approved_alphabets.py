"""Approved mappings reach lessons; unrelated placeholders remain blocked."""
import json
from pathlib import Path

from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.policy import DEVELOPMENT_POLICY, OFFICIAL_POLICY
from app.standards.registry import StandardRegistry
from app.standards.review_decisions import ReviewLog

ROOT = Path(__file__).resolve().parent.parent


def test_approved_english_alphabet_is_verified_and_has_saved_approvals():
    registry = StandardRegistry(ROOT / 'standards')
    letters = registry.standard_for('en').table('letters')
    log = ReviewLog.load(ROOT / 'source_material/review/review_records.json')
    for symbol in 'abcdefghijklmnopqrstuvwxyz':
        row = next(r for r in letters.entries if r.symbol == symbol)
        assert OFFICIAL_POLICY.allows(row)
        assert log.latest(row.entry_id).decision == 'APPROVE'


def test_reviewed_arabic_values_reach_lessons_without_promoting_other_tables():
    registry = StandardRegistry(ROOT / 'standards')
    standard = registry.standard_for('ar')
    letters = {r.symbol: r for r in standard.table('letters').entries}
    expected = {'أ': [3, 4], 'ؤ': [1, 2, 5, 6], 'ئ': [1, 2, 3, 4, 5, 6],
                'آ': [3, 4, 5], 'إ': [4, 6], 'ً': [2, 3], 'ٍ': [3, 5], 'ٌ': [2, 6]}
    assert len(letters) == 45
    for symbol, dots in expected.items():
        assert list(letters[symbol].cells[0]) == dots
    assert all(DEVELOPMENT_POLICY.allows(r) for r in letters.values())
    assert not any(OFFICIAL_POLICY.allows(r) for r in letters.values())
    engine = LessonEngine(ContentLibrary(ROOT / 'content'), registry)
    for lesson in ('ar-g1-01', 'ar-g1-02', 'ar-g1-03', 'ar-g1-04', 'ar-g1-05', 'ar-g1-08'):
        assert engine.safety_for(lesson).is_safe
    assert engine.safety_for('ar-math-01').is_safe
    for lesson in ('ar-g2-01', 'ar-g2-02'):
        assert engine.safety_for(lesson).is_safe
