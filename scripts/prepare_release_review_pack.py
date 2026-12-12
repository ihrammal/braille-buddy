"""Prepare only unresolved readings and new contextual exercise candidates.

Never overwrite edits. Preparing these files records no approval and enables no
new translation rule. Approved sources and signed sheets live in the archive.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.import_iman_remaining_review import parse_sheet
from app.braille.engine import BrailleEngine
from app.standards.registry import StandardRegistry
from app.standards.policy import DEVELOPMENT_POLICY

ARCHIVE = ROOT / 'source_material/review_archive/iman-2026-10-22'
ACTIVE = ROOT / 'review_for_iman'


def fmt(cells):
    return ' ثم '.join('-'.join(map(str, cell)) if cell else 'فراغ' for cell in cells)


def save(name, title, items):
    path = ACTIVE / name
    if path.exists():
        raise FileExistsError(f'Preserving reviewer edits: {path}')
    lines = [title, '', 'تاريخ إعداد الحزمة: 22 أكتوبر 2026.',
        'اكتب القرار لكل بند: موافق، أو تصحيح، أو يحتاج مراجعة.',
        'عند التصحيح اكتب تسلسل الخلايا كاملًا، من اليسار إلى اليمين. افصل الخلايا بكلمة ثم، واكتب فراغ للخلية الفارغة.',
        'لا يلزم إعادة اعتماد المصادر أو الرموز المعتمدة سابقًا. هذه البنود وحدها لم تُحسم أو لم تعتمد كتمارين سياقية.', '']
    for n, item in enumerate(items, 1):
        lines += [f"البند {n}: {item['title']}", f"معرّف المراجعة: {item['id']}", f"المصدر: {item['source']}",
                  f"النص أو ملاحظة المراجعة: {item['body']}"]
        if item.get('cells'):
            lines += ['الخلايا المرشحة بالترتيب: '+fmt(item['cells'])]
        else:
            lines += ['الخلايا: لا يوجد تسلسل كامل محسوم؛ يرجى كتابته عند التصحيح.']
        lines += ['القرار: ', 'التصحيح أو التعليق: ', '']
    lines += [f'نهاية الملف: {len(items)} بنود.', 'اسم المراجع وتاريخ المراجعة: ', '']
    path.write_text('\n'.join(lines), encoding='utf-8-sig')


def main():
    ACTIVE.mkdir(exist_ok=True)
    evidence = json.loads((ARCHIVE/'arabic-word-science-evidence-2026-10-16.json').read_text(encoding='utf-8'))
    old = parse_sheet(ARCHIVE/'arabic-contractions-review-005.txt')['items'][11]
    clarifications = [dict(id='release-review-20261022-غير', title='اختصار غير',
        source='الملف السابق arabic-contractions-review-005.txt، البند 12؛ '+old['source'],
        cells=old['cells'], body='القرار السابق هو الحرف ر؛ لم نفترض أنه موافق. يرجى تأكيد الاختصار وخلاياه أو تصحيحه.'),
        dict(id='release-review-20261022-quotation', title='علامة التنصيص وكتابة 2245',
        source='تعليقك في arabic-foundation-context-review-001.txt، البند 2 والبند 12.',
        body='كتبت للمزدوجين النقاط 2245؛ تكرار النقطة 2 لا يحدد خلية مختلفة. ما النقاط المقصودة؟ يرجى تحديد خلية الفتح والإغلاق، وهل تنطبق على " و« » و“ ” و‘ ’ جميعًا أم على أشكال محددة فقط. لن نغيّر الخلايا من التخمين.')]
    for r in evidence['ambiguous_sequences']:
        clarifications.append(dict(id=f"release-review-20261022-word-{r['source_block']}",
            title=f"قراءة فقرة Word رقم {r['source_block']}",
            source=f"نظام برايل العربي المطور (معدل)، فقرة {r['source_block']}؛ النسخة المعتمدة محفوظة في الأرشيف.",
            body=r['source_text']+' — يظهر حرف ا أو ف ضمن الخلايا. يرجى كتابة التسلسل الكامل المقصود، مع الفراغات، وتحديد معنى الحرف بدل تحويله تلقائيًا إلى نقطة 1 أو نقطة 6.'))
    registry = StandardRegistry(ROOT/'standards')
    proposals = []
    for language, text, level in (
        ('ar', '7 + 2 = 9', 'math'), ('ar', '9 − 4 = 5', 'math'),
        ('ar', '12 ÷ 3 = 4', 'math'), ('ar', '2/5', 'math'),
        ('ar', '3^2', 'math'), ('ar', '√25', 'math'),
        ('en', '7 + 2 = 9', 'math'), ('en', '2/5', 'math'),
        ('en', '3^2', 'math'), ('en', '√25', 'math'),
    ):
        result = BrailleEngine(registry.standard_for(language), policy=DEVELOPMENT_POLICY).convert(text, level=level)
        complete = not result.issues
        proposals.append(dict(id=f'release-context-20261022-{len(proposals)+1:03}',
            title=('تمرين عربي' if language=='ar' else 'English exercise')+': '+text,
            source=('التمارين الجديدة مبنية على خلايا الرموز المعتمدة وقواعد الرياضيات؛ الأمثلة الجديدة نفسها ليست منقولة حرفيًا من المصدر.' if language=='ar' else
                    'UEB Rules 2024 and existing math mappings; this new complete exercise is a generated draft, not a quoted source example.'),
            body='المطلوب من المتعلم: اكتب التعبير كاملًا ببرايل. راجع جميع المؤشرات، والفراغات، وترتيب الخلايا، وحدود الكسر والأس والجذر. '
                +('التسلسل أدناه خرج آلي مرشح؛ لم يُعتمد ولم يُضف إلى الدروس.' if complete else 'لم ينتج المحرك جوابًا كاملًا؛ يرجى تحديد الجواب بدل اعتماد نتيجة جزئية.'),
            cells=[list(c) for c in result.cells] if complete else None,
            language=language, expression=text, candidate_issues=list(result.issues)))
    sentence_items=[]
    table=json.loads((ROOT/'standards/arabic_2002/grade2.json').read_text(encoding='utf-8'))['symbols']
    engine=BrailleEngine(registry.standard_for('ar'),policy=DEVELOPMENT_POLICY)
    for first,last in (('ثم','ذهب'),('كل','يوم'),('بعد','قليل'),('في','البيت')):
        row=next(r for r in table if r['symbol']==first and r.get('verification')=='provisional')
        result=engine.convert(last,level='grade1')
        if result.issues:raise ValueError('Incomplete sentence candidate')
        sentence_items.append(dict(id=f'release-grade2-20261022-{len(sentence_items)+1:03}',
            title=first+' '+last,source=f"خلية الاختصار المعتمدة {row['id']} وقواعد الاختصارات المعتمدة، صفحة 32؛ الجملة جديدة وليست نقلًا حرفيًا.",
            body=f'المقترح: كتابة {first} كاختصار منفرد، ثم فراغ، ثم {last} بالحروف. راجعي قاعدة استعمال الاختصار والخلايا كاملة قبل إدخال التمرين.',
            cells=row['cells']+[[]]+[list(c) for c in result.cells]))
    # Check all target paths before writing any of the review pack.
    greek_items=[dict(id=f'release-greek-20261022-{n:03}', title=name+' '+symbol,
        source='الصفوف القديمة لجدول العلوم؛ لا يظهر الرمزان في نص فصل العلوم من نسخة Word المعتمدة.',
        body='يرجى تحديد المرجع العربي والسياق وخلايا الرمز، أو كتابة استبعاد من هذه النسخة. لا توجد خلايا مرشحة مخمّنة.')
        for n,(name,symbol) in enumerate((('ألفا','α'),('بيتا','β')),1)]
    names=('00-ابدأ-هنا.txt','01-قراءات-تحتاج-توضيح.txt','02-تمارين-سياقية-جديدة.txt','03-اختصارات-في-جمل-جديدة.txt','04-رموز-يونانية-غير-موثقة.txt')
    if any((ACTIVE/n).exists() for n in names):
        raise FileExistsError('Review pack already exists; preserve reviewer edits.')
    save(names[1], 'قراءات محددة تحتاج توضيح إيمان — 7 بنود', clarifications)
    save(names[2], 'مراجعة التمارين السياقية الجديدة — 10 تمارين', proposals)
    save(names[3], 'مراجعة أربعة تمارين جمل بالاختصارات', sentence_items)
    save(names[4], 'رمزان يونانيان يحتاجان مصدرًا أو قرار استبعاد', greek_items)
    (ACTIVE/names[0]).write_text('''حزمة المراجعة المتبقية — 22 أكتوبر 2026

ابدئي بالملف 01: سبع قراءات تحتاج توضيحًا؛ غير، علامة التنصيص، وخمس قراءات غير واضحة في Word.
ثم الملف 02: عشرة تمارين سياقية جديدة، ستة عربية وأربعة إنجليزية. الخلايا المرشحة آلية وغير معتمدة؛ راجعي الجواب كاملًا وصححيه قبل الموافقة.
ثم الملف 03: أربعة تمارين جمل جديدة بالاختصارات؛ راجعي قاعدة استعمال الاختصار والخلايا كاملة. المجموع سبعة توضيحات وأربعة عشر تمرينًا جديدًا.
الملف 04: ألفا وبيتا؛ حددي مصدرًا عربيًا وخلايا كاملة أو اختاري استبعادهما من هذه النسخة. إجمالي الحزمة تسعة بنود توضيح أو تحديد نطاق، وأربعة عشر تمرينًا جديدًا.

اكتبي أمام كل بند: موافق، أو تصحيح، أو يحتاج مراجعة. اكتبي التصحيح بالنقاط وبترتيب جميع الخلايا، بما فيها الفراغات. أضيفي اسمك وتاريخ المراجعة، ثم أخبريني بأن الملفات انتهت.

لا تعيدي مراجعة الرموز أو الصفحات المعتمدة. الملفات القديمة والمراجع محفوظة خارج هذا المجلد في source_material/review_archive/iman-2026-10-22، مع سجل القرارات وبصمات الملفات. نقلناها للحفظ ولم نحذف تاريخ الموافقات.
قائمة الـ83 رمز علوم القديمة استبدلت في التدريس بالقيم الواضحة في Word المعتمد؛ لا تحتاج موافقة ثانية. لا نطلب اعتماد ملف القواعد القديم كاملًا من جديد؛ تُنقل القواعد المؤيدة بنص Word، وتُحصر القراءات المبهمة في الملف 01.

بعد تطبيق التصحيحات والموافقات، سنجهز نسخة الاختبار. فحصك الفعلي باستخدام NVDA وBraille Emotion سيكون بعدها؛ قائمة الاختبار محفوظة في docs/release/NVDA_BRAILLE_EMOTION_TEST.md وليست مطلوبًا الآن.
''', encoding='utf-8-sig')
    (ROOT/'source_material/review/pending-release-review-2026-10-22.json').write_text(
        json.dumps(dict(clarifications=clarifications, proposed_exercises=proposals, proposed_contraction_sentences=sentence_items, unresolved_greek_symbols=greek_items, applied=False), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print('Prepared 7 clarification items and 14 new exercise candidates; no decisions recorded.')


if __name__ == '__main__':
    main()
