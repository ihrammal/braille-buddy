import json
from pathlib import Path

from scripts.import_iman_remaining_review import parse_sheet
from scripts.apply_iman_october20_review import FILES
from app.standards.review_decisions import ReviewLog

ROOT = Path(__file__).resolve().parent.parent


def test_new_approvals_have_exact_lesson_coverage_and_parallelogram_is_pending():
    exercises = {}
    for path in (ROOT / 'content/ar').glob('*/*_reviewed_symbols_*.json'):
        for exercise in json.loads(path.read_text(encoding='utf-8'))['exercises']:
            exercises[exercise['reference_entry_id']] = exercise
    log = ReviewLog.load(ROOT / 'source_material/review/review_records.json')
    for name in FILES:
        for item in parse_sheet(ROOT / 'source_material/review_archive/iman-2026-10-22' / name)['items']:
            record = log.latest(item['review_id'])
            if item['review_id'] == 'arabic-math-review-002-063':
                assert record.decision == 'NEEDS_REVIEW'
                assert item['review_id'] not in exercises
            elif ('contractions-review' in name or name == 'arabic-math-review-002.txt') and item['cells']:
                assert record.decision == 'APPROVE'
                assert exercises[item['review_id']]['solution'] == item['cells']
                assert exercises[item['review_id']]['symbol'] == item['title']
    assert exercises['arabic-contractions-review-009-001']['symbol'] == 'مؤسس'


def test_mada_supplement_keeps_source_and_complete_cells_separate_from_2002():
    from app.lessons.engine import LessonEngine
    from app.lessons.loader import ContentLibrary
    from app.standards.registry import StandardRegistry
    from scripts.apply_mada_parallelogram import ENTRY_ID, SOURCE_ID, CELLS, URL

    log = ReviewLog.load(ROOT / 'source_material/review/review_records.json')
    assert log.latest(ENTRY_ID).source_id == SOURCE_ID
    assert log.latest(ENTRY_ID).decision == 'APPROVE'
    library = ContentLibrary(ROOT / 'content')
    lesson = library.load('ar-math-24')
    exercise = lesson.exercises[0]
    assert exercise['reference_entry_id'] == ENTRY_ID
    assert exercise['solution'] == CELLS
    assert 'مدى' in lesson.sections[0].body
    assert '2002' in lesson.sections[0].body
    registry = StandardRegistry(ROOT / 'standards')
    entry = next(e for e in registry.standard_for('ar').iter_entries() if e.entry_id == ENTRY_ID)
    raw = json.loads((ROOT / 'standards/arabic_2002/math.json').read_text(encoding='utf-8'))
    row = next(r for r in raw['symbols'] if r['id'] == ENTRY_ID)
    assert row['sources'][0]['source_id'] == SOURCE_ID
    assert URL in row['sources'][0]['source_location']
    engine = LessonEngine(library, registry)
    assert engine.safety_for('ar-math-24').is_safe
    assert entry not in engine.policy_for('ar').usable_entries(registry.standard_for('ar'))
