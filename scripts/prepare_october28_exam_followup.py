"""Write only changed exam scopes, without replacing signed approvals."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.prepare_exam_review import plans, write_question_bank


def prepare(root=ROOT):
    rows=plans(root)
    policy=json.loads((root/'assets/exam_policy.json').read_text(encoding='utf-8'))
    changed=[r for r in rows if policy['approved_courses'].get(f"{r['language']}/{r['category']}") != r.get('fingerprint')]
    path=root/'review_for_iman/08-نطاق-الاختبارات-بعد-التصحيح.txt'
    lines=['نطاق الاختبارات بعد تطبيق مراجعة 28 أكتوبر 2026',
        'الموافقات السابقة محفوظة. نطلب مراجعة التغييرات فقط؛ لا تعيدي اعتماد الخلايا أو التصميم.',
        'أضيفت الإجابات التي اعتمدتها وأعيد بناء درسي الدرجة الثانية. تغيرت بصمات المسارات أدناه.',
        'تفاصيل الأسئلة الحالية: artifacts/exam-question-bank-review.txt',
        'اسم المراجعة: ', 'تاريخ المراجعة: ', '']
    for r in changed:
        lines += [f"المعرف: {r['id']}",f"البصمة: {r.get('fingerprint','')}",
            f"المسار: {r['language']}/{r['category']}",
            f"عدد الأسئلة: {r.get('total_questions')}؛ بنك الأسئلة: {r.get('pool_questions')}",
            'الدروس: '+', '.join(r.get('lessons',[])), 'القرار: ', 'الملاحظات: ', '']
    if path.exists() and path.read_text(encoding='utf-8')!='\n'.join(lines)+'\n':
        raise ValueError('Preserving existing review edits')
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    (root/'source_material/review/exam-blueprints-2026-10-28.json').write_text(
        json.dumps(dict(approved=False,plans=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    write_question_bank(rows,root)
    return [r['id'] for r in changed]


if __name__=='__main__':
    print(prepare())
