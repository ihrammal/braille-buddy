import hashlib
import json
from pathlib import Path

from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from scripts.apply_approved_word_science import PREFIX, SOURCE_ID

ROOT = Path(__file__).resolve().parent.parent


def test_word_sequences_have_exact_coverage_and_do_not_enable_generated_formulas():
    evidence = json.loads((ROOT / 'source_material/review_archive/iman-2026-10-22/arabic-word-science-evidence-2026-10-16.json').read_text(encoding='utf-8'))
    assert hashlib.sha256((ROOT / evidence['source_path']).read_bytes()).hexdigest() == evidence['sha256']
    expected = {f"{PREFIX}science-{r['source_row']:03}": r['cells'] for r in evidence['source_records'] if r['section'] == 'science'}
    expected.update({f"{PREFIX}example-{r['source_block']}": r['cells'] for r in evidence['examples']})
    registry = StandardRegistry(ROOT / 'standards')
    engine = LessonEngine(ContentLibrary(ROOT / 'content'), registry)
    actual = {}
    for path in (ROOT / 'content/ar/science').glob('*_reviewed_symbols_*.json'):
        lesson = json.loads(path.read_text(encoding='utf-8'))
        for exercise in lesson['exercises']:
            if exercise['reference_entry_id'].startswith(PREFIX):
                assert engine.safety_for(lesson['id']).is_safe
                actual[exercise['reference_entry_id']] = exercise['solution']
    assert actual == expected
    assert len(actual) == 109
    assert actual[f'{PREFIX}example-1253'] == [[6], [1, 2, 5], [2, 3], [1, 3, 5]]
    raw = json.loads((ROOT / 'standards/arabic_2002/science.json').read_text(encoding='utf-8'))
    assert all(r['sources'][0]['source_id'] == SOURCE_ID for r in raw['symbols'] if r['id'] in expected)
    assert not any(e.entry_id in expected for e in engine.policy_for('ar').usable_entries(registry.standard_for('ar')))
    entries = {e.entry_id: e for e in registry.standard_for('ar').iter_entries()}
    assert all(entries[key].source_records[0].source_id == SOURCE_ID for key in expected)
