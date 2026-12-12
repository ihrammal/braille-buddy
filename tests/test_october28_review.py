import json
from pathlib import Path

from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from app.standards.review_decisions import ReviewLog
from scripts.apply_october28_review import sequence

ROOT = Path(__file__).resolve().parents[1]


def test_reviewed_answers_reach_assessments_and_preserve_blank_cells():
    engine = LessonEngine(ContentLibrary(ROOT/'content'),StandardRegistry(ROOT/'standards'))
    log = ReviewLog.load(ROOT/'source_material/review/review_records.json')
    seen=set()
    for lesson_id in ('ar-g2-01','ar-g2-02','ar-g2-42','ar-math-29','ar-sci-37','en-math-03'):
        assert engine.safety_for(lesson_id).is_safe
        session=engine.session(lesson_id)
        for question in session.assessment_exercises:
            rid=question.payload.get('reference_entry_id','')
            if not rid.startswith('reviewed-context-'):
                continue
            seen.add(rid)
            cells=json.loads(log.latest(rid).reviewed_value)
            assert question.check(cells).correct
            assert not question.check(cells[:-1]).correct
            if [] in cells:
                assert not question.check([c for c in cells if c]).correct
    assert len(seen)==19
    record=log.latest('reviewed-context-word-1255')
    assert json.loads(record.reviewed_value)==sequence('6 14 1 236 6 135 6 125 356 3456 12')


def test_update_check_disabled_without_network(monkeypatch):
    import app.updates as updates
    def unexpected(*args,**kwargs):
        raise AssertionError('Disabled updater made a network request')
    monkeypatch.setattr(updates,'urlopen',unexpected)
    # Updates now point at the public repository; a blank address still means no request at all.
    assert updates.API_URL.startswith('https://api.github.com/repos/ihrammal/braille-buddy/')
    monkeypatch.setattr(updates,'API_URL','')
    updates.UpdateCheck('1.0.1').run()
