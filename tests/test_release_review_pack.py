import json
from pathlib import Path

from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from scripts.apply_approved_word_math import BLOCKS, parse_sequence
from scripts.import_iman_remaining_review import parse_sheet

ROOT=Path(__file__).resolve().parent.parent


def test_new_math_answers_include_blanks_and_reject_missing_cells():
    library=ContentLibrary(ROOT/'content')
    engine=LessonEngine(library,StandardRegistry(ROOT/'standards'))
    targets={f'arabic-word-reference-math-{b}' for b in BLOCKS}|{'arabic-word-reference-math-841'}
    seen=set()
    had_blank=False
    for path in (ROOT/'content/ar/math').glob('*_reviewed_symbols_*.json'):
        raw=json.loads(path.read_text(encoding='utf-8'))
        if not any(e['reference_entry_id'] in targets for e in raw['exercises']):continue
        assert engine.safety_for(raw['id']).is_safe
        for exercise,payload in zip(engine.session(raw['id']).assessment_exercises,raw['exercises']):
            if payload['reference_entry_id'] not in targets:continue
            seen.add(payload['reference_entry_id'])
            assert exercise.check(exercise.expected_answer).correct
            assert not exercise.check(exercise.solution_cells()[:-1]).correct
            if () in exercise.solution_cells():
                had_blank=True
                assert not exercise.check(tuple(c for c in exercise.solution_cells() if c)).correct
    assert seen==targets
    assert had_blank
    assert parse_sequence('3456- 125- فراغ- 56-235')==[[3,4,5,6],[1,2,5],[],[5,6],[2,3,5]]
    assert not StandardRegistry(ROOT/'standards').validate('arabic_2002').invalid


def test_context_lessons_only_use_exact_approved_answers():
    from app.standards.review_decisions import ReviewLog
    log=ReviewLog.load(ROOT/'source_material/review/review_records.json')
    library=ContentLibrary(ROOT/'content')
    engine=LessonEngine(library,StandardRegistry(ROOT/'standards'))
    for lesson_id in ('ar-g2-42','ar-math-29','ar-sci-37'):
        lesson=library.load(lesson_id)
        assert engine.safety_for(lesson_id).is_safe
        assert lesson.sections
        for exercise in lesson.exercises:
            record=log.latest(exercise['reference_entry_id'])
            assert record.decision=='APPROVE'
            assert json.loads(record.reviewed_value)==exercise['solution']


def test_applied_review_sheets_are_archived_with_every_decision():
    # Sheets 01-06 were applied on 28 October and now live only in the archive;
    # the active folder holds just the start page and still-open drafts.
    archive=ROOT/'source_material/review_archive/iman-2026-10-28'
    assert len(list(archive.glob('0[1-6]-*.txt')))==6
    assert not list((ROOT/'review_for_iman').glob('0[1-8]-*.txt'))
    for path in archive.glob('0[1234]-*.txt'):
        sheet=parse_sheet(path)
        assert sheet['items']
        assert all(i['decision']!='undecided' for i in sheet['items'])
    data=json.loads((ROOT/'source_material/review/pending-release-review-2026-10-22.json').read_text(encoding='utf-8'))
    assert data['applied'] is False
    assert len(data['clarifications'])==7
    assert len(data['proposed_exercises'])==10
    assert len(data['proposed_contraction_sentences'])==4
    assert len(data['unresolved_greek_symbols'])==2


def test_ui_preserves_internal_blank_cells(qapp):
    from app.config.i18n import get_translator
    from app.ui.widgets.exercise_view import ExerciseView, spoken_cells
    library=ContentLibrary(ROOT/'content')
    engine=LessonEngine(library,StandardRegistry(ROOT/'standards'))
    exercise=engine.session('ar-math-25').assessment_exercises[0]
    view=ExerciseView(get_translator())
    view.show_exercise(exercise)
    cells=[list(c) for c in exercise.solution_cells()]
    view._input.set_cells(cells+[[]])
    assert view.current_answer()==cells
    assert exercise.check(view.current_answer()).correct
    assert 'blank' in spoken_cells(exercise.solution_cells())
    view.close()
