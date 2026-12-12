"""Organize already approved rules and exact reference answers into lessons."""
import hashlib
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.inspect_approved_arabic_word import NS
from scripts.import_iman_remaining_review import parse_sheet
from app.standards.review_decisions import ReviewLog


def build(root=ROOT):
    archive=root/'source_material/review_archive/iman-2026-10-22'
    evidence=json.loads((archive/'arabic-word-science-evidence-2026-10-16.json').read_text(encoding='utf-8'))
    path=root/evidence['source_path']
    if hashlib.sha256(path.read_bytes()).hexdigest()!=evidence['sha256']:
        raise ValueError('Approved source changed')
    with ZipFile(path) as z:
        doc=ET.fromstring(z.read('word/document.xml'))
    blocks={i:''.join(t.text or '' for t in n.findall('.//w:t',NS)) for i,n in enumerate(doc.find('w:body',NS))}
    log=ReviewLog.load(root/'source_material/review/review_records.json')
    def sections(indices):
        return [dict(kind='explanation', title=f'من المرجع المعتمد — فقرة {i}',
                     body=blocks[i]+f' المصدر: نسخة Word المعتمدة، فقرة {i}.') for i in indices if blocks[i].strip()]
    rules=parse_sheet(archive/'arabic-contraction-rules-review-001.txt')
    rule_sections=[]
    raw=(archive/rules['file']).read_text(encoding='utf-8-sig')
    for item, block in zip(rules['items'], re.split(r'(?m)(?=^البند\s+\d+)',raw)[1:]):
        if item['decision']!='approve' or log.latest(item['review_id']).decision!='APPROVE':
            raise ValueError('Rule approval missing')
        text=re.search(r'(?m)^النص أو ملاحظة المراجعة:[ \t]*(.*)$',block)[1]
        rule_sections.append(dict(kind='explanation',title=item['title'],body=text+' المصدر: '+item['source'].replace('PDF','الملف')))
    table_data={t:json.loads((root/f'standards/arabic_2002/{t}.json').read_text(encoding='utf-8')) for t in ('grade2','math','science')}
    all_rows={r['id']:r for t in table_data.values() for r in t['symbols']}
    created=[]
    for category, lesson_id, filename, title, intro, explanations, ids, prerequisite in (
        ('grade2','ar-g2-42','42_approved_context.json','قواعد استعمال الاختصارات المعتمدة',
         'نقرأ القواعد التسع التي راجعتها إيمان ونتدرب على خلايا اختصارات منفردة. تطبيقها في جمل جديدة يخضع لمراجعة الجواب الكامل.',
         rule_sections, [f'arabic-contractions-review-002-{n:03}' for n in range(1,7)], 'ar-g2-10'),
        ('math','ar-math-29','29_approved_context.json','الكسور والأسس والجذور — أمثلة المرجع',
         'نقرأ ضوابط المرجع ونكتب إجابات أمثلته كاملة. تشمل بعض الصيغ مؤشرات أو خلايا فارغة يجب الاحتفاظ بها.',
         sections([583,622,636,637,642]), [f'arabic-word-reference-math-{n}' for n in (582,585,589,624,626,632,639,644)], 'ar-math-01'),
        ('science','ar-sci-37','37_approved_context.json','قواعد العلوم وصيغ المركبات — أمثلة المرجع',
         'نقرأ نص القواعد من المرجع المعتمد ونتدرب على صيغ منقولة كاملة منه. لا نولد صيغًا جديدة من هذه الأمثلة.',
         sections([i for i in range(975,999) if blocks[i].strip() and not re.search(r'[1-6]+\s*[-–]\s*[1-6]+',blocks[i])]+
                  [i for i in range(1227,1337) if blocks[i].strip() and ('ملاحظة' in blocks[i] or (len(blocks[i])>55 and not re.search(r'[1-6]+\s*[-–]\s*[1-6]+',blocks[i]) and i not in (1255,1270,1288,1289,1323)))]),
         [f'arabic-word-reference-example-{n}' for n in (1231,1234,1237,1240,1253,1259,1261,1264)], 'ar-sci-23'),
    ):
        exercises=[]
        for n,entry_id in enumerate(ids,1):
            row=all_rows[entry_id]
            record=log.latest(entry_id)
            if record.decision!='APPROVE' or json.loads(record.reviewed_value)!=row['cells']:
                raise ValueError('Answer does not match approval')
            exercises.append(dict(id=f'{lesson_id}-write-{n}', type='write',symbol=row['symbol'],solution=row['cells'],
                reference_entry_id=entry_id,question=f"اكتب التسلسل المعتمد كاملًا: {row['name']}.",
                audio_text=f"اكتب التسلسل المعتمد كاملًا: {row['name']}.",
                explanation='راجع جميع الخلايا والمؤشرات والفراغات، بحسب المثال المعتمد.'))
        lesson=dict(id=lesson_id,language='ar',category=category,level=category,order=int(lesson_id.split('-')[-1]),
            standard='arabic_2002',title=title,objective='فهم القواعد وكتابة تسلسلات الأمثلة المعتمدة كاملة.',introduction=intro,
            curriculum_class='draft_mapping_dependent',release_class='development',difficulty=4,estimated_minutes=20,
            prerequisites=[prerequisite],symbols=[all_rows[i]['symbol'] for i in ids],sections=explanations,examples=[],exercises=exercises)
        (root/f'content/ar/{category}/{filename}').write_text(json.dumps(lesson,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        created.append(lesson_id)
    return created


if __name__=='__main__':
    print(build())
