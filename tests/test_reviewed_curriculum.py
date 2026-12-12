"""The new curriculum covers reviewed symbols and grades their actual cells."""
from pathlib import Path

from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry

ROOT = Path(__file__).resolve().parent.parent


def test_navigation_skips_unreviewed_lessons_to_reach_the_new_stage():
    engine = LessonEngine(ContentLibrary(ROOT / 'content'), StandardRegistry(ROOT / 'standards'))
    assert engine.next_lesson('ar', 'grade1', 'ar-g1-05').lesson_id == 'ar-g1-06'
    assert engine.previous_lesson('ar', 'grade1', 'ar-g1-08').lesson_id == 'ar-g1-07'
    assert engine.next_lesson('ar', 'grade1', 'ar-g1-08').lesson_id == 'ar-g1-09'
    assert engine.next_lesson('ar', 'grade1', 'ar-g1-11') is None


def test_arabic_diacritics_are_not_accepted_as_blank_or_wrong_cells():
    engine = LessonEngine(ContentLibrary(ROOT / 'content'), StandardRegistry(ROOT / 'standards'))
    for lesson_id in ('ar-g1-10', 'ar-g1-11'):
        for exercise in engine.session(lesson_id).assessment_exercises:
            assert exercise.solution_cells()
            assert exercise.check(exercise.expected_answer).correct
            assert not exercise.check('').correct
            assert not exercise.check('1-2-3-4-5-6').correct


def test_text_answers_distinguish_standalone_diacritics_in_practice():
    from app.braille.engine import BrailleEngine
    from app.exercises.types import IdentifyExercise, ReadExercise
    engine = BrailleEngine(StandardRegistry(ROOT / 'standards').standard_for('ar'))
    for exercise_type in (IdentifyExercise, ReadExercise):
        exercise = exercise_type({'symbol': 'َ', 'text': 'َ'}, engine)
        assert exercise.check('َ').correct
        assert not exercise.check('').correct
        assert not exercise.check('ِ').correct


def test_diacritic_writing_prompts_speak_the_name_without_revealing_dots():
    from app.braille.engine import BrailleEngine
    from app.exercises.types import WriteExercise
    engine = BrailleEngine(StandardRegistry(ROOT / 'standards').standard_for('ar'))
    exercise = WriteExercise({'text': 'َ'}, engine)
    assert exercise.question_args['text'] == 'فتحة'
    assert exercise.spoken_prompt() == 'فتحة'
    assert 'فتحة' in exercise.accessible_label()
    assert exercise.solution_cells() == ((2,),)


def test_all_reviewed_arabic_symbols_have_a_learning_exercise():
    library = ContentLibrary(ROOT / 'content')
    covered = set()
    for entry in library.lessons('ar', 'grade1'):
        for exercise in library.load(entry.lesson_id).exercises:
            if exercise['type'] == 'learn':
                covered.add(exercise.get('symbol'))
    registry = StandardRegistry(ROOT / 'standards')
    reviewed = {e.symbol for e in registry.standard_for('ar').table('letters').entries}
    assert reviewed <= covered


def test_verified_english_groups_declare_every_rendered_letter():
    library = ContentLibrary(ROOT / 'content')
    engine = LessonEngine(library, StandardRegistry(ROOT / 'standards'))
    covered = set()
    for n in range(2, 6):
        lesson = library.load(f'en-g1-{n:02d}')
        assert lesson.release_class == 'official'
        assert engine.safety_for(lesson.lesson_id).is_safe
        declared = {spec['symbol'] for spec in lesson.required_mappings}
        for text in engine._taught_symbols(lesson):
            assert set(text.replace(' ', '')) <= declared
        covered.update(lesson.symbols)
    assert covered == set('abcdefghijklmnopqrstuvwxyz')
