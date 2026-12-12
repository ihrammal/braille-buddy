"""Build the next curriculum stage from the individually approved mappings."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry


def load(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def save(path, payload):
    (ROOT / path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    english = {r['symbol']: r for r in load('standards/ueb/letters.json')['symbols']}
    for path in sorted((ROOT / 'content/en/grade1').glob('0[2-5]*.json')):
        lesson = json.loads(path.read_text(encoding='utf-8'))
        used = set(lesson['symbols'])
        for exercise in lesson['exercises']:
            used.update(c for c in exercise.get('text', '') + exercise.get('symbol', '') if c.isalpha())
        for example in lesson['examples']:
            used.update(c for c in example['print'] if c.isalpha())
        assert used <= set('abcdefghijklmnopqrstuvwxyz')
        assert all(english[s]['verification'] == 'verified' for s in used)
        lesson.update(curriculum_class='official', release_class='official',
                      required_mappings=[{'standard': 'ueb', 'entry_id': english[s]['id'], 'symbol': s} for s in sorted(used)])
        if lesson['id'] == 'en-g1-03':
            lesson['objective'] = 'Read and write the six letters g, h, i, j, k and l.'
            lesson['introduction'] = 'Compare these six patterns. Letters g, h and j include dot 5; k and l introduce dot 3.'
            lesson['sections'][1]['body'] = 'Dot 5 is the middle dot of the right column. Letters g, h and j use dot 5; compare their remaining raised dots.'
        elif lesson['id'] == 'en-g1-05':
            lesson['introduction'] = 'Complete the alphabet with eight letters, s to z. The letters u to z include dot 6.'
        lesson['sections'].append({'kind': 'note', 'title': 'Reviewed mappings',
            'body': 'These lowercase letter mappings were approved by Iman against UEB Rules 2024, section 4.1, printed page 45. This lesson uses the verified mappings it declares.'}) if not any(s['title'] == 'Reviewed mappings' for s in lesson['sections']) else None
        save(path.relative_to(ROOT), lesson)

    arabic = {r['symbol']: r for r in load('standards/arabic_2002/letters.json')['symbols']}
    for path in (ROOT / 'content/ar/grade1').glob('0[2-5]*.json'):
        lesson = json.loads(path.read_text(encoding='utf-8'))
        learned = {e.get('symbol') for e in lesson['exercises'] if e['type'] == 'learn'}
        for n, symbol in enumerate(lesson['symbols'], 1):
            if symbol not in learned:
                lesson['exercises'].insert(0, {'id': f"{lesson['id']}-reviewed-learn-{n}", 'type': 'learn', 'symbol': symbol})
        save(path.relative_to(ROOT), lesson)
    groups = [
        ('ar-g1-09', '09_additional_letters.json', 'أشكال الحروف والهمزات', ['لا', 'ى', 'أ', 'ة', 'ء', 'ؤ', 'ئ', 'آ', 'إ'], ['ar-g1-05'], 'تعرف إلى أشكال الحروف والهمزات التي راجعتها إيمان. لام ألف هنا رمز من خلية واحدة؛ ولا يعني ذلك اعتماد اختصارات الدرجة الثانية.'),
        ('ar-g1-10', '10_short_vowels.json', 'الفتحة والكسرة والضمة', ['َ', 'ِ', 'ُ'], ['ar-g1-09'], 'نتعلم خلية كل حركة على حدة. قارن النقاط البارزة ثم اكتب الخلية المقابلة. هذه التدريبات على الرموز المنفردة.'),
        ('ar-g1-11', '11_tanwin_shadda_sukun.json', 'التنوين والشدة والسكون', ['ً', 'ٍ', 'ٌ', 'ّ', 'ْ'], ['ar-g1-10'], 'نتعلم رموز التنوين والشدة والسكون منفردة. ميّز بين النقاط البارزة لكل علامة ولا تستبدل علامة بأخرى.')
    ]
    for lesson_id, filename, title, symbols, prerequisites, intro in groups:
        assert all(arabic[s]['verification'] == 'provisional' for s in symbols)
        exercises = []
        for n, symbol in enumerate(symbols, 1):
            exercises.extend([
                {'id': f'{lesson_id}-learn-{n}', 'type': 'learn', 'symbol': symbol},
                {'id': f'{lesson_id}-write-{n}', 'type': 'write', 'text': symbol,
                 'explanation': f"اكتب خلية {arabic[symbol]['name']}."}])
        lesson = dict(id=lesson_id, language='ar', category='grade1', level='grade1',
            order=int(lesson_id.rsplit('-', 1)[1]), standard='arabic_2002', title=title,
            objective='تمييز الرموز المذكورة وكتابة خلية كل رمز بالنقاط الصحيحة.',
            introduction=intro, difficulty=3, estimated_minutes=15,
            curriculum_class='draft_mapping_dependent', release_class='development',
            prerequisites=prerequisites, symbols=symbols,
            sections=[{'kind': 'explanation', 'title': 'الرموز ونقاطها', 'body': ' '.join(
                f"{arabic[s]['name']}: النقاط البارزة {'، '.join(str(d) for d in arabic[s]['dot_numbers'])}." for s in symbols)},
                {'kind': 'writing', 'title': 'التدريب', 'body': 'تعرف إلى الرمز أولًا، ثم اكتب نقاط خليته باستعمال لوحة المفاتيح الست أو أرقام النقاط.'}],
            examples=[{'print': s, 'note': arabic[s]['name']} for s in symbols],
            exercises=exercises, review={'reinforce': symbols},
            teacher_guidance='راجعت إيمان هذه الرموز وصححتها. تقييم الكتابة يقارن نقاط الخلية؛ لا يتجاهل الفرق بين علامات التشكيل.')
        save(f'content/ar/grade1/{filename}', lesson)

    for language, name in [('ar', 'blueprint_arabic_2002.json'), ('en', 'blueprint_ueb_2024.json')]:
        path = f'docs/curriculum/{name}'
        blueprint = load(path)
        blueprint['updated'] = '2026-10-13'
        blueprint['summary'] = ('45 Arabic letters and diacritics reviewed by Iman; nine Grade 1 development lessons are available. Unreviewed tables remain gated.' if language == 'ar' else 'All 26 lowercase UEB letters are verified; the four alphabet groups and the letter-a lesson use official mappings. Other topics retain their current review states.')
        blueprint['documented_sources'][('arabic_braille_2002_reference' if language == 'ar' else 'ueb_rules_2024')] = ('Supplied scan inspected visually; adoption conference identified. Alphabet and diacritics individually approved/corrected by Iman; printing year remains unresolved.' if language == 'ar' else 'UEB Rules 2024 approved by Iman. Alphabet section 4.1, printed p.45/PDF p.73, supports 26 individually approved mappings. Source document stays local.')
        blueprint['evidence_gaps'] = ['Manual NVDA, JAWS and refreshable Braille-display validation remains outstanding.', 'Unreviewed numbers, punctuation and technical mappings require their own evidence and decisions.']
        if language == 'ar':
            blueprint['evidence_gaps'].append('Printing year of the supplied Arabic scan remains unconfirmed; reviewed mappings are provisional development material.')
        blueprint['shipped_reviewed_lessons'] = ([f'ar-g1-{i:02d}' for i in [1,2,3,4,5,8,9,10,11]] if language == 'ar' else [f'en-g1-{i:02d}' for i in [2,3,4,5,10]])
        for stage in blueprint['progression']:
            if stage.get('order') == 2:
                stage['note'] = 'The planned individual lessons remain a roadmap. Current grouped lessons cover the approved alphabet mappings; see shipped_reviewed_lessons.'
        save(path, blueprint)

    engine = LessonEngine(ContentLibrary(ROOT / 'content'), StandardRegistry(ROOT / 'standards'))
    for lesson_id in [g[0] for g in groups] + [f'en-g1-{i:02d}' for i in range(2, 6)]:
        report = engine.safety_for(lesson_id)
        assert report.is_safe, report.reason
        session = engine.session(lesson_id)
        for exercise in session.assessment_exercises:
            assert exercise.check(exercise.expected_answer).correct
    print('Added three Arabic lessons and enabled four verified English alphabet lessons; session checks passed.')


if __name__ == '__main__':
    main()
