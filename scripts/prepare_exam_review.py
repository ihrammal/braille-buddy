"""Prepare unsigned instructor review material from the actual assessment pools."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from app.progress.exams import ExamService, ExamUnavailable


def plans(root=ROOT):
    engine = LessonEngine(ContentLibrary(root/'content'), StandardRegistry(root/'standards'))
    service = ExamService(None, engine, None, root/'assets/exam_policy.json')
    result = []
    for language in ('ar', 'en'):
        for category in ('foundational', 'grade1', 'grade2', 'math', 'science'):
            row = dict(id=f'exam-course-{language}-{category}', language=language, category=category)
            try:
                plan = service.plan(language, category)
                row.update(fingerprint=plan.fingerprint, lessons=plan.lesson_ids,
                    total_questions=plan.question_count, pool_questions=sum(map(len,plan.pools)),
                    questions=[dict(lesson_id=lesson_id, exercises=[dict(id=q.id,
                        payload=q.payload, expected=q.expected_answer, solution=q.solution_cells()) for q in pool])
                        for lesson_id,pool in zip(plan.lesson_ids,plan.pools)])
            except ExamUnavailable as exc:
                row['unavailable'] = exc.reason
            result.append(row)
    return result


def write_question_bank(rows, root=ROOT):
    policy=json.loads((root/'assets/exam_policy.json').read_text(encoding='utf-8'))
    lines=['بنك أسئلة الاختبارات — مرجع للمدربة؛ تظهر حالة اعتماد كل نطاق أدناه',
        'تظهر الإجابات هنا للمراجعة؛ لا تظهر للمتعلم أثناء الاختبار.', '']
    for row in rows:
        lines += [f"المسار: {row['language']}/{row['category']}"]
        if 'unavailable' in row:
            lines += ['غير جاهز: '+row['unavailable'], '']
            continue
        course=f"{row['language']}/{row['category']}"
        approved=policy.get('approved_courses',{}).get(course)==row.get('fingerprint')
        lines += ['حالة النطاق: '+('معتمد' if approved else 'بانتظار المراجعة'), '']
        for lesson in row['questions']:
            lines += ['الدرس: '+lesson['lesson_id']]
            for question in lesson['exercises']:
                payload=question['payload']
                lines += ['السؤال: '+question['id']]
                for key in ('type','question','symbol','text','word','choices','pairs'):
                    if key in payload:
                        value=payload[key]
                        lines += [key+': '+(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False))]
                lines += ['الإجابة: '+str(question['expected'])]
                if question['solution']:
                    lines += ['الخلايا من اليسار إلى اليمين: '+' | '.join(
                        '-'.join(map(str,cell)) if cell else '[فراغ]' for cell in question['solution'])]
                lines += ['']
    target=root/'artifacts/exam-question-bank-review.txt'
    target.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return target


def main():
    target = ROOT/'review_for_iman/05-الشهادة-والاختبارات.txt'
    if target.exists():
        raise SystemExit('Review sheet already exists; preserve instructor edits.')
    rows = plans()
    write_question_bank(rows)
    digest = hashlib.sha256((ROOT/'assets/signature-iman.png').read_bytes()).hexdigest()
    lines = ['مراجعة تصميم الشهادة ونطاق الاختبارات',
        'الاسم: Iman Rammal | إيمان رمال. الصفة: Braille Specialist.',
        'الشروط التي حددتها: إتمام جميع دروس المستوى و80% للنجاح؛ 90% فأعلى ممتاز.',
        'الاختبارات تغطي الدروس المتاحة في التطبيق، وليست اعتماداً مهنياً خارجياً.',
        'اكتبي موافق أو تعديل أو مرفوض في قرار كل بند، مع ملاحظاتك.',
        'اسم المراجعة: ', 'تاريخ المراجعة: ', '',
        'المعرف: certificate-design-20261023', f'البصمة: {digest}',
        'التصميم: artifacts/Iman-Rammal-Braille-Specialist-signature.png',
        'نماذج الشهادة: artifacts/certificate-previews (عربي وإنجليزي، ناجح وممتاز).',
        'هذه النماذج للمعاينة فقط؛ لم تصدر شهادة لأي متعلم.', 'القرار: ', 'الملاحظات: ', '']
    for row in rows:
        if 'unavailable' in row:
            lines += [f"غير جاهز للموافقة: {row['language']}/{row['category']} ({row['unavailable']}).", '']
            continue
        lines += [f"المعرف: {row['id']}", f"البصمة: {row['fingerprint']}",
            f"المسار: {row['language']}/{row['category']}",
            f"عدد أسئلة الاختبار: {row['total_questions']}؛ حجم بنك الأسئلة: {row['pool_questions']}.",
            'يشمل سؤالاً على الأقل من كل درس، مع اختيار عشوائي دون تكرار.',
            'الدروس: '+', '.join(row['lessons']), 'القرار: ', 'الملاحظات: ', '']
    lines += ['جميع الأسئلة وإجاباتها للمراجعة التفصيلية:',
        'artifacts/exam-question-bank-review.txt (نص قابل للقراءة بقارئ الشاشة)',
        'source_material/review/exam-blueprints-2026-10-23.json',
        'لا تُفعّل الشهادات للمسار قبل اعتماد نطاقه وتصميم التوقيع.']
    target.write_text('\n'.join(lines)+'\n', encoding='utf-8')
    (ROOT/'source_material/review/exam-blueprints-2026-10-23.json').write_text(
        json.dumps(dict(approved=False, plans=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(target)


if __name__ == '__main__':
    main()
