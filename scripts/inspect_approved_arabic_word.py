"""Extract the user-approved accessible Word reference without editing it.

No standards, lesson, engine, signed review sheet or production approval records
are changed. Exact paragraphs, block locators and the source hash are retained.
"""
from pathlib import Path
from zipfile import ZipFile
import hashlib
import json
import re
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}


def parse_suffix(text):
    # Ignore the exponent in a printed unit label; keep source_text unaltered.
    work = re.sub(r'أس\s*[23]', 'أس', text)
    found = re.search(r'(?<![\w])([1-6]+(?:\s*[-–—]\s*[1-6]+)*)\s*$', work)
    if not found:
        raise ValueError(f'No unambiguous numeric suffix: {text}')
    result = [[int(d) for d in token] for token in re.split(r'\s*[-–—]\s*', found[1])]
    if not all(cell == sorted(set(cell)) for cell in result):
        raise ValueError(f'Invalid dot cell in source: {text}')
    return result


def braille(cells):
    return ''.join(chr(0x2800 + sum(1 << (d-1) for d in cell)) for cell in cells)


def main():
    source = ROOT / 'source_material/review_archive/iman-2026-10-22/نظام برايل العربي المطور (معدل).docx'
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with ZipFile(source) as archive:
        doc = ET.fromstring(archive.read('word/document.xml'))
    body = doc.find('w:body', NS)
    paragraphs = {i: ''.join(t.text or '' for t in node.findall('.//w:t', NS))
                  for i, node in enumerate(body)}
    sections = [('science', 999, 1114, ':', 91), ('elements', 1123, 1226, '-', 103)]
    records = []
    for section, first, last, delimiter, expected in sections:
        for block, raw in paragraphs.items():
            if not first <= block <= last:
                continue
            found = re.match(rf'^\s*(\d+)\s*{re.escape(delimiter)}\s*(.*)', raw)
            if not found:
                continue
            n = int(found[1])
            cc = parse_suffix(raw)
            records.append(dict(section=section, source_row=n, source_block=block,
                                source_text=raw, cells=cc, braille=braille(cc),
                                approval_basis='User explicitly approved supplied Word reference in chat on 2026-10-16',
                                status='USER_APPROVED_SOURCE_TRANSCRIPTION'))
        assert sorted(r['source_row'] for r in records if r['section'] == section) == list(range(1,expected+1))

    previous = json.loads((ROOT/'source_material/review_archive/iman-2026-10-22/remaining-review-candidates-2026-10-16.json').read_text(encoding='utf-8'))
    old = {int(r['source_locator'].split()[-1]):r for r in previous['records']
           if r['review_id'].startswith('arabic-science-review-002-')}
    differences=[]
    for row in records:
        if row['section']=='science' and row['source_row'] in old:
            prior=old[row['source_row']]
            if row['cells']!=prior['candidate_cells']:
                differences.append(dict(source_row=row['source_row'], name=prior['name'],
                    previous_review_id=prior['review_id'], previous_cells=prior['candidate_cells'],
                    word_cells=row['cells'], word_block=row['source_block'], word_source_text=row['source_text']))

    examples=[]
    for block,name in [(1231,'أكسيد النيتروجين'),(1234,'أكسيد النحاس'),(1237,'حمض الهيدروكلوريك'),
                       (1240,'كلوريد الصوديوم'),(1248,'خمس جزيئات من أكسيد النحاس'),
                       (1251,'جزيء الأكسجين'),(1253,'جزيء الماء'),(1259,'أيون الهيدروجين'),
                       (1261,'الكبريتات'),(1264,'الأمونيوم'),(1274,'الأكسجين: الكتلة والعدد الذري'),
                       (1279,'سهم التفاعل العكسي'),(1282,'سهم النواتج'),
                       (1297,'الإيثان'),(1301,'الإيثيلين'),(1305,'الأسيتيلين'),
                       (1309,'وحدة الكتلة الذرية'),(1333,'عامل H2 فوق السهم')]:
        raw=paragraphs[block]
        cc=parse_suffix(raw)
        examples.append(dict(name=name,source_block=block,source_text=raw,cells=cc,braille=braille(cc)))

    ambiguous=[]
    for block in [1255,1270,1288,1289,1323]:
        raw=paragraphs[block]
        ambiguous.append(dict(source_block=block,source_text=raw,
            issue='Arabic letter ف or ا occurs in the cell sequence; preserve literally and clarify interpretation before normalization.'))

    out=ROOT/'source_material/review_archive/iman-2026-10-22'
    target=out/'arabic-word-approved-science-reference-2026-10-16.txt'
    if target.exists():
        raise FileExistsError('Preserve existing annotated reference output')
    lines=['مرجع العلوم من ملف Word المعتمد من إيمان — 16 أكتوبر 2026','',
           'المصدر: نظام برايل العربي المطور (معدل).docx في هذا المجلد.',
           'الملف معتمد منك وفق رسالتك في المحادثة. هذه نسخة استخراج موثق، ولا تطلب إعادة الموافقة على البنود الواضحة.',
           'هذا الاعتماد يخص النسخة المرسلة. لا يحوّل كل اقتراح سابق من قراءة صور PDF إلى قيمة معتمدة.',
           'حفظنا النص الأصلي، وترتيب الخلايا من اليسار إلى اليمين، وموضع الفقرة في بنية الملف.',
           'BLOCK هو رقم العنصر المباشر في متن Word بدءًا من صفر؛ ليس رقم الصفحة. أرقام صفحات Word قد تتغير بحسب العرض.',
           'لم يعدّل ملف Word الأصلي، أو التطبيق، أو ملفات المراجعة السابقة.',
           'بصمة SHA256: '+digest, '',
           'أولًا: الفروق بين مرجع Word المعتمد ومسودة مراجعة العلوم السابقة','']
    for diff in differences:
        fmt=lambda cc:' ثم '.join('-'.join(map(str,c)) for c in cc)
        lines += [f'صف المصدر {diff["source_row"]}: {diff["name"]}',
                  f'معرّف المسودة السابقة: {diff["previous_review_id"]}',
                  'المسودة السابقة: '+fmt(diff['previous_cells']),
                  'القيمة في Word المعتمد: '+fmt(diff['word_cells']),
                  f'الموضع: BLOCK {diff["word_block"]}', 'النص الأصلي: '+diff['word_source_text'],'']
    for section,title in [('science','ثانيًا: رموز العلوم ووحداتها — 91 صفًا'),('elements','ثالثًا: العناصر الكيميائية — 103 صفوف')]:
        lines += [title,'']
        for row in records:
            if row['section']!=section: continue
            lines += [f'الصف {row["source_row"]}؛ BLOCK {row["source_block"]}',
                      'النص الأصلي: '+row['source_text'],
                      'الخلايا: '+' ثم '.join('-'.join(map(str,c)) for c in row['cells']),
                      'برايل: '+row['braille'],'']
    lines+=['رابعًا: أمثلة ورموز مركبة صارت مقروءة من Word','',
            'هذه خلايا المثال كما وردت في النسخة المعتمدة؛ تفسيرها برمجيًا واختبار سياقها عمل لاحق.','']
    for row in examples:
        lines += [row['name']+f'؛ BLOCK {row["source_block"]}', 'النص الأصلي: '+row['source_text'],
                  'الخلايا: '+' ثم '.join('-'.join(map(str,c)) for c in row['cells']),
                  'برايل: '+row['braille'],'']
    lines += ['خامسًا: مواضع لا نغير حروفها إلى أرقام بالتخمين','']
    for row in ambiguous:
        lines += [f'BLOCK {row["source_block"]}: '+row['source_text'],'التوضيح: ','']
    lines += ['سادسًا: ما لا يثبته هذا المرجع تلقائيًا','',
              'الحرفان اليونانيان α وβ لم يجدا في نص الفصل المستخرج؛ لا توضع لهما خلايا عربية بالقياس على UEB.',
              'تفسير المفاتيح اللاتينية كوحدات قياس يحتاج سياقًا؛ N للنيتروجين يختلف عن وحدة نيوتن، وV للفانديوم يختلف عن الفولت.',
              'توثيق سنة نشر المسح القديم لا يحسمه اعتماد ملف Word الجديد.',
              'تبقى بيانات التشغيل كما هي إلى أن تنفذ المطابقة والتحديث والاختبارات.','']
    target.write_text('\n'.join(lines),encoding='utf-8-sig')
    full=out/'arabic-word-source-text-2026-10-16.txt'
    full.write_text('\n'.join(f'BLOCK {i}: {text}' for i,text in paragraphs.items() if text)+'\n',encoding='utf-8-sig')
    data=dict(source_path=str(source.relative_to(ROOT)),sha256=digest,
              approval_basis='Explicit user approval of supplied Word reference, chat 2026-10-16',
              production_changed=False,source_records=records,differences=differences,
              examples=examples,ambiguous_sequences=ambiguous,
              science_section_text=[dict(block=i,text=t) for i,t in paragraphs.items() if 962<=i<=1336 and t])
    (out/'arabic-word-science-evidence-2026-10-16.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    assert hashlib.sha256(source.read_bytes()).hexdigest()==digest
    print(json.dumps(dict(rows=len(records),differences=differences,examples=len(examples),ambiguities=len(ambiguous),output=str(target)),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
