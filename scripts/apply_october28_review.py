"""Apply the signed October 28 sheets, preserving exact answers and evidence.

The two typing ambiguities and release defaults were confirmed in chat.
No generic contraction or formula rules are inferred from these examples.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog, ReviewRecord


def sequence(text):
    result = []
    for cell in text.split():
        if cell == '_':
            result.append([])
            continue
        if not re.fullmatch('[1-6]+', cell) or len(set(cell)) != len(cell):
            raise ValueError('Invalid or ambiguous cell: ' + cell)
        result.append(sorted(map(int, cell)))
    return result


def apply(root=ROOT):
    def read(path):
        return json.loads((root/path).read_text(encoding='utf-8'))
    def save(path, data):
        (root/path).write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    pending = read('source_material/review/pending-release-review-2026-10-22.json')
    sheets = {}
    evidence = []
    archive = root/'source_material/review_archive/iman-2026-10-28'
    archive.mkdir(exist_ok=True)
    for path in sorted((root/'review_for_iman').glob('0[1-6]-*.txt')):
        raw = path.read_bytes()
        destination = archive/path.name
        if destination.exists() and destination.read_bytes() != raw:
            raise ValueError('Archived signed sheet differs: '+path.name)
        destination.write_bytes(raw)
        evidence.append(dict(file=path.name, sha256=hashlib.sha256(raw).hexdigest()))
        text = raw.decode('utf-8-sig')
        if '28/10/2026' not in text or 'إيمان رمال' not in text:
            raise ValueError('Missing reviewer/date: '+path.name)
        for block in re.split(r'(?m)(?=^البند\s+\d+)', text)[1:]:
            match = re.search(r'^معرّف المراجعة:\s*(.+)$', block, re.M)
            if match:
                sheets[match[1].strip()] = block
    log = ReviewLog.load(root/'source_material/review/review_records.json')
    tables = {(standard, category): read(f'standards/{standard}/{category}.json')
              for standard, category in [('arabic_2002','grade2'), ('arabic_2002','science'),
                                         ('arabic_2002','punctuation'), ('arabic_2002','math'), ('ueb','math')]}
    applied = []
    def record(entry_id, standard, cells, source, location, notes, decision='APPROVE'):
        latest = log.latest(entry_id)
        value = json.dumps(cells)
        if latest and latest.review_date == '2026-10-28' and latest.reviewed_value == value and latest.decision == decision:
            return
        log.record(ReviewRecord(entry_id=entry_id, standard=standard, reviewed_value=value,
            source_id=source, source_location=location, reviewer='إيمان رمال', review_date='2026-10-28',
            review_method='SIGNED_INSTRUCTOR_REVIEW', decision=decision, notes=notes,
            previous_value=latest.reviewed_value if latest else ''))
    def row(standard, category, rid, label, cells, review_id):
        block = sheets[review_id]
        decision = re.search(r'^القرار:[ \t]*(.*)$', block, re.M)[1].strip()
        if decision not in ('موافق','تصحيح','l,htr'):
            raise ValueError('Unapproved item: '+review_id)
        source = 'ueb_rules_2024' if standard == 'ueb' else 'arabic_braille_2002_reference'
        notes = 'Signed October 28 review; exact sequence only, no generated translation rule. '+block
        record(rid, standard, cells, source, review_id, notes)
        citation = dict(source_id=source, source_title='Instructor-reviewed course example',
            source_authority='Iman Rammal', source_version='2026-10-28 review', source_year='',
            source_location=review_id, page_or_section=review_id, verification_status='provisional',
            verified_by='إيمان رمال', verification_date='2026-10-28', notes=notes)
        result = dict(id=rid, symbol=label, name=label, pronunciation=label, description=label,
            cells=cells, dot_numbers=cells[0] if len(cells)==1 else [],
            braille_unicode=''.join(chr(0x2800+sum(1 << (d-1) for d in c)) for c in cells),
            verification='provisional', examples=[], sources=[citation], notes=notes)
        if category == 'grade2':
            result.update(contraction_type='', condition='standalone_word')
        target = tables[standard,category]['symbols']
        target[:] = [r for r in target if r['id'] != rid]+[result]
        applied.append(review_id)
        return result
    def exercise(r):
        english = r['id'].startswith('reviewed-context-release-context-20261022-0') and int(r['id'].rsplit('-',1)[1]) >= 7
        return dict(id=r['id']+'-write', type='write', symbol=r['symbol'], solution=r['cells'],
            reference_entry_id=r['id'], question=('Write the complete sequence: ' if english else 'اكتب التسلسل الكامل: ')+r['name'],
            audio_text=r['name'], explanation=('Exact instructor-reviewed answer; preserve blank cells.' if english else 'إجابة معتمدة؛ احتفظ بجميع المؤشرات والخلايا الفارغة.'))
    def append(path, rows):
        lesson = read(path)
        ids = {r['id']+'-write' for r in rows}
        lesson['exercises'] = [e for e in lesson['exercises'] if e['id'] not in ids]+[exercise(r) for r in rows]
        save(path, lesson)
    # Newly approved isolated contraction; legacy reference groups retain their IDs.
    contraction = row('arabic_2002','grade2','arabic-contractions-review-005-012','غير',sequence('5 126'), 'release-review-20261022-غير')
    append('content/ar/grade2/42_approved_context.json',[contraction])
    # Double quotation marks only; single quote variants are not inferred.
    for r in tables['arabic_2002','punctuation']['symbols'][:]:
        if r['symbol'] in ('"','«','»','“','”'):
            row('arabic_2002','punctuation',r['id'],r['symbol'],sequence('2356'),'release-review-20261022-quotation')
    science = []
    for block, label, dots in [(1255,'Ca(OH)2','6 14 1 236 6 135 6 125 356 3456 12'),
        (1270,'Na (2,8,1)','5 1345 1 _ 126 3456 12 3456 125 3456 1 345'),
        (1288,'رمز الصلب S','126 124 234 345'),(1289,'رمز المحلول aq','126 1 12345 345'),
        (1323,'ثابت أفوجادرو','126 _ 1456 1 345')]:
        science.append(row('arabic_2002','science',f'reviewed-context-word-{block}',label,
            sequence(dots),f'release-review-20261022-word-{block}'))
    append('content/ar/science/37_approved_context.json',science)
    math = {'ar':[], 'en':[]}
    corrections = {4:'3456 12 34 3456 15',5:'3456 14 346 23',6:'146 3456 12 15'}
    for n,item in enumerate(pending['proposed_exercises'],1):
        language = 'ar' if n<=6 else 'en'
        cells = sequence(corrections[n]) if n in corrections else item['cells']
        label = item['title'].split(': ',1)[1]
        math[language].append(row('arabic_2002' if language=='ar' else 'ueb','math',
            'reviewed-context-'+item['id'],label,cells,item['id']))
    append('content/ar/math/29_approved_context.json',math['ar'])
    append('content/en/math/03_fractions.json',math['en'])
    sentences=[]
    for item in pending['proposed_contraction_sentences']:
        sentences.append(row('arabic_2002','grade2','reviewed-context-'+item['id'],item['title'],item['cells'],item['id']))
    # Rebuild in place so progress and prerequisites keep the original lesson IDs.
    for number, rows, title in [(1,[contraction], 'مقدمة الاختصارات المعتمدة'),(2,sentences,'اختصارات في جمل معتمدة')]:
        path = next((root/'content/ar/grade2').glob(f'{number:02}_*.json'))
        lesson = json.loads(path.read_text(encoding='utf-8'))
        lesson.update(title=title, objective='كتابة الإجابات المعتمدة كاملة.',
            introduction='أمثلة محددة راجعتها إيمان؛ لا تعمم هذه الإجابات على جمل جديدة.',
            symbols=[], examples=[], required_mappings=[], review={},
            curriculum_class='draft_mapping_dependent',release_class='development',
            sections=[dict(kind='explanation',title='القواعد المعتمدة',body='يدل اختصار الكلمة على كلمة كاملة. راجع درس قواعد استعمال الاختصارات المعتمدة. يمكن كتابة قليل كاملة أو بالاختصار 5 ثم 12345، ويمكن اختصار ال بالنقاط 12. في التمارين التالية اكتب الكلمات كما يحدد السؤال: ثم وفي وبعد وكل مختصرة، وبقية حروف الجملة كاملة.')],
            exercises=[exercise(value) for value in rows])
        if number == 1:
            approved = read('content/ar/grade2/42_approved_context.json')
            lesson['sections'] = approved['sections']
            lesson['exercises'] = [dict(e, id=f'ar-g2-01-write-{i}') for i,e in enumerate(approved['exercises'],1)]
        save(path.relative_to(root),lesson)
    for item in pending['unresolved_greek_symbols']:
        if 'استبعاد الرمز من الدروس' not in sheets[item['id']]:
            raise ValueError('Missing exclusion')
        applied.append(item['id'])
    for (standard,category),data in tables.items():
        save(f'standards/{standard}/{category}.json',data)
    log.save()
    save('source_material/review/october28-applied.json',dict(applied=sorted(set(applied)),
        evidence=evidence, reviewer='إيمان رمال',review_date='2026-10-28',
        chat_clarifications=['3563456 means 356 then 3456','l,htr means موافق',
            'Keep 1.0.1 and BrailleBuddy publisher; disable updates; omit support contact'],
        notes='Sentence alternatives remain explanatory; exact original candidate answers retained.'))
    return sorted(set(applied))


if __name__ == '__main__':
    print(apply())
