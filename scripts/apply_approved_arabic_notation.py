"""Import Iman's explicit approval of the 30 Arabic notation candidates."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog, ReviewRecord


def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def write(path, data):
    (ROOT / path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    sheet = (ROOT / 'source_material/review_archive/iman-2026-10-22/arabic-numbers-punctuation-review.txt').read_text(encoding='utf-8-sig')
    assert 'تمت الموافقة على جميع البنود من 1 إلى 30' in sheet
    path = 'source_material/review/arabic_numbers_punctuation_candidates_2026-10-14.json'
    review = read(path)
    assert [r['item'] for r in review['records']] == list(range(1, 31))
    tables = {name: read(f'standards/arabic_2002/{name}.json') for name in ('numbers', 'punctuation', 'indicators')}
    log = ReviewLog.load(ROOT / 'source_material/review/review_records.json')
    note = 'All 30 items individually reviewed and approved unchanged by iman in the review sheet and chat on 2026-10-14. Publication metadata remains incomplete; development use only.'
    for item in review['records']:
        symbol = item['symbol']
        name = 'numbers' if item['item'] <= 10 else 'indicators' if symbol in {'underline', 'poetry', 'language_change', 'letter'} else 'punctuation'
        table = tables[name]
        # The duplicate semicolon in the legacy table is the colon defect.
        if symbol == ':':
            row = next(r for r in table['symbols'] if r['id'] == 'punctuation-003-؛')
            row['symbol'] = ':'
        else:
            row = next((r for r in table['symbols'] if r['symbol'] == symbol), None)
        if row is None:
            row = dict(id=f'{name}-reviewed-{item["item"]:03d}', symbol=symbol, examples=[])
            table['symbols'].append(row)
        cells = item['candidate_cells'][1:] if name == 'numbers' else item['candidate_cells']
        previous = json.dumps(row.get('cells', row.get('dot_numbers', [])))
        location = f'PDF p.{item["source_pdf_page"]}; printed p.{item["source_printed_page"]}; table row {item["source_table_row"]}; review item {item["item"]}'
        if not (log.latest(row['id']) and log.latest(row['id']).notes == note):
            log.record(ReviewRecord(entry_id=row['id'], standard='arabic_2002', reviewed_value=json.dumps(cells), source_id=review['source_id'], source_location=location, reviewer='iman', review_date='2026-10-14', review_method='USER_EDITED_REVIEW_SHEET_AND_CHAT_CONFIRMATION', decision='APPROVE', notes=note, previous_verification=row.get('verification', ''), previous_value=previous))
        citation = dict(source_id=review['source_id'], source_title='نظام برايل العربي المطور', source_authority='مؤتمر تطوير وتوحيد خط برايل العربي، الرياض', source_version='نظام أقر في أكتوبر 2002؛ تاريخ طباعة النسخة غير مثبت', source_year='', source_location=location, page_or_section=location, verification_status='provisional', verified_by='iman', verification_date='2026-10-14', notes=note)
        row.update(cells=cells, dot_numbers=cells[0] if len(cells) == 1 else [], braille_unicode=''.join(chr(0x2800 + sum(1 << (d-1) for d in c)) for c in cells), name=item['name'], pronunciation=item['name'], description=item['name'], verification='provisional', notes=note, sources=[citation])
        item.update(entry_id=row['id'], decision='APPROVE', reviewer='iman', review_date='2026-10-14')
    # Each reviewed full digit example includes this same numeric indicator.
    indicator = next(r for r in tables['indicators']['symbols'] if r['symbol'] == 'number')
    assert all(r['candidate_cells'][0] == [3, 4, 5, 6] for r in review['records'][:10])
    location = 'PDF p.18; printed p.5; numeric indicator in all ten approved digit examples'
    if not (log.latest(indicator['id']) and log.latest(indicator['id']).notes == note):
        log.record(ReviewRecord(entry_id=indicator['id'], standard='arabic_2002', reviewed_value='[3, 4, 5, 6]', source_id=review['source_id'], source_location=location, reviewer='iman', review_date='2026-10-14', review_method='USER_EDITED_REVIEW_SHEET_AND_CHAT_CONFIRMATION', decision='APPROVE', notes=note, previous_verification=indicator['verification'], previous_value=indicator['braille_unicode']))
    citation = dict(citation, source_location=location, page_or_section=location)
    indicator.update(cells=[[3, 4, 5, 6]], dot_numbers=[3, 4, 5, 6], braille_unicode='⠼', verification='provisional', sources=[citation], notes=note, name='إشارة الأرقام')
    log.save()
    for name, table in tables.items():
        table.update(verification='provisional', notes=note)
        write(f'standards/arabic_2002/{name}.json', table)
    review['production_changed'] = True
    write(path, review)
    for filename, symbols in [('06_numbers.json', list('1234567890')), ('07_punctuation.json', [r['symbol'] for r in review['records'][10:] if r['symbol'] not in {'underline', 'poetry', 'language_change', 'letter'}])]:
        path = f'content/ar/grade1/{filename}'
        lesson = read(path)
        rows = {r['symbol']: r for table in tables.values() for r in table['symbols']}
        lesson.update(curriculum_class='draft_mapping_dependent', release_class='development', symbols=symbols)
        lesson.pop('required_mappings', None)
        if filename.startswith('06'):
            lesson['introduction'] = 'نتعلم الأرقام من جدول المرجع الذي راجعه إيمان. يسبق العدد مؤشر الأرقام بنقاط 3 و4 و5 و6.'
            lesson['sections'] = [dict(kind='explanation', title='إشارة الأرقام', body='تسبق إشارة الأرقام العدد كاملًا؛ مثل 42: إشارة الأرقام ثم خلية 4 ثم خلية 2. خلية الرقم وحدها تختلف عن كتابة العدد الكامل.')]
        else:
            lesson['introduction'] = 'نتعلم علامات الترقيم المعتمدة في المراجعة. بعض العلامات تتكون من عدة خلايا؛ ترتيب الخلايا من اليسار إلى اليمين.'
            lesson['sections'] = []
        lesson['sections'].append(dict(kind='explanation', title='الرموز ونقاطها', body=' '.join(rows[s]['name'] + ': ' + ' ثم '.join('، '.join(map(str,c)) for c in rows[s]['cells']) + '.' for s in symbols)))
        lesson['exercises'] = [e for e in lesson['exercises'] if e['type'] not in {'learn', 'match'} and '-approved-' not in e['id']]
        for n,s in enumerate(symbols):
            lesson['exercises'].append(dict(id=f'{lesson["id"]}-approved-learn-{n}', type='learn', symbol=s))
            lesson['exercises'].append(dict(id=f'{lesson["id"]}-approved-write-{n}', type='write', text=s, explanation='اكتب ' + rows[s]['name'] + '.'))
        lesson['review'] = dict(reinforce=symbols)
        write(path, lesson)
    print('Applied 30 approved Arabic items and their numeric indicator; updated two lessons.')


if __name__ == '__main__':
    main()
