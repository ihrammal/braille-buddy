"""Apply explicit alphabet approvals; preserve gates for unreviewed mappings."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.models import SymbolEntry
from app.standards.promotion import PromotionRequest, evaluate_promotion, apply_promotion
from app.standards.review_decisions import ReviewLog, ReviewRecord
from app.standards.sources import SourceRegistry


def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def write(path, data):
    (ROOT / path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    log = ReviewLog.load(ROOT / 'source_material/review/review_records.json')
    registry = SourceRegistry.load(ROOT / 'sources/registry.json')
    english = read('standards/ueb/letters.json')
    text = (ROOT / 'source_material/review_archive/iman-2026-10-22/ueb-alphabet-review.txt').read_text(encoding='utf-8-sig')
    blocks = re.findall(r'^Item (\d+)\. Lowercase letter ([a-z])\. Raised dots: ([\d, ]+)\.(.*?)(?=^Item |\Z)', text, re.M | re.S)
    assert len(blocks) == 26
    assert [b[1] for b in blocks] == list('abcdefghijklmnopqrstuvwxyz')
    for number, symbol, value, body in blocks:
        assert re.search(r'^approve\s*$', body, re.M | re.I)
        dots = [int(d.strip()) for d in value.split(',')]
        row = next(r for r in english['symbols'] if r['symbol'] == symbol)
        entry = SymbolEntry.from_json(row, defaults=english)
        assert list(entry.cells[0]) == dots
        record = ReviewRecord(entry_id=row['id'], standard='ueb',
            reviewed_value=f'dots {dots} {entry.braille_unicode}', source_id='ueb_rules_2024',
            source_location='4.1 English alphabet; printed p.45; PDF p.73',
            reviewer='iman', review_date='2026-10-13',
            review_method='USER_EDITED_REVIEW_SHEET_AND_CHAT_CONFIRMATION', decision='APPROVE',
            notes=f'Item {number} explicitly approved unchanged in source_material/review_archive/iman-2026-10-22/ueb-alphabet-review.txt. Date is the confirmation date.',
            previous_verification=entry.verification, previous_value=f'dots {dots} {entry.braille_unicode}')
        latest = log.latest(row['id'])
        if latest is None or (latest.review_date, latest.notes) != (record.review_date, record.notes):
            log.record(record)
        request = PromotionRequest(entry_id=row['id'], source_id='ueb_rules_2024',
            source_location=record.source_location, verified_by='iman', verification_date='2026-10-13',
            standard_id='ueb', review_status='REVIEWED', notes=record.notes)
        outcome = evaluate_promotion(request, registry, entry, log)
        assert outcome.approved, outcome.describe()
        english['symbols'][english['symbols'].index(row)] = apply_promotion(entry, outcome).to_json()
    log.save()
    write('standards/ueb/letters.json', english)

    arabic = read('standards/arabic_2002/letters.json')
    review = read('source_material/review_archive/iman-2026-10-22/arabic-2002-alphabet-review.json')
    assert len(review['items']) == 45 and all(i['decision'] == 'APPROVE' for i in review['items'])
    note = 'Human-reviewed transcription approved and corrected by iman on confirmation date 2026-10-13. Available in development lessons. Publication metadata remains incomplete; this is not an official verification claim.'
    for item in review['items']:
        symbol, dots = item['symbol'], item['dots']
        row = next((r for r in arabic['symbols'] if r['symbol'] == symbol), None)
        if row is None:
            row = {'symbol': symbol, 'id': item['entry_id'], 'examples': []}
            arabic['symbols'].append(row)
        row.update(cells=[dots], dot_numbers=dots, braille_unicode=chr(0x2800 + sum(1 << (d - 1) for d in dots)),
                   name=item['name'], pronunciation=item['name'], verification='provisional',
                   description=f"{item['name']}: خلية برايل واحدة.", notes=note,
                   sources=[dict(source_id='arabic_braille_2002_reference',
                       source_title='نظام برايل العربي المطور',
                       source_authority='مؤتمر تطوير وتوحيد خط برايل العربي، الرياض',
                       source_version='نظام أقر في 7–10 أكتوبر 2002؛ تاريخ طباعة النسخة غير مثبت',
                       source_year='', source_location=review['source'],
                       page_or_section=f"PDF p.{item['pdf_page']}; printed p.{item['printed_page']}; item {item['item']}",
                       verification_status='provisional', verified_by='iman', verification_date='2026-10-13', notes=note)])
        assert log.latest(row['id']).decision == 'APPROVE'
    arabic.update(verification='provisional', notes=note)
    write('standards/arabic_2002/letters.json', arabic)
    meta = read('standards/arabic_2002/metadata.json')
    meta.update(is_sample=False, verification='provisional', dataset_version='2.1.0',
                authority='مؤتمر تطوير وتوحيد خط برايل العربي، الرياض',
                edition='نظام برايل العربي المطور، نظام أقر في أكتوبر 2002',
                notes=note + ' Only the 45 reviewed letters and diacritics have been replaced; other tables retain their original states.')
    write('standards/arabic_2002/metadata.json', meta)
    standard = read('standards/arabic_2002/standard.json')
    standard.update(version='Arabic Braille 2002 — 45 human-reviewed letters and diacritics', notes=meta['notes'])
    write('standards/arabic_2002/standard.json', standard)
    cell = read('content/ar/grade1/01_the_cell.json')
    cell['sections'][0]['body'] = 'النقاط 1 و2 و3 تشكل العمود الأيسر، والنقاط 4 و5 و6 تشكل العمود الأيمن، من الأعلى إلى الأسفل. النقطة البارزة هي التي يمكن لمسها.'
    cell['sections'][2]['body'] = 'تستخدم دروس الحروف القيم التي راجعها إيمان وصححها. يمكن الاطلاع على حالة كل رمز في شاشة المرجع.'
    for example in cell['examples']:
        if example['print'] == 'ج':
            example['note'] = 'ثلاث نقاط بارزة'
    write('content/ar/grade1/01_the_cell.json', cell)
    for path in (ROOT / 'content/ar/grade2').glob('*.json'):
        lesson = json.loads(path.read_text(encoding='utf-8'))
        lesson['required_mappings'] = [{'standard': 'arabic_2002', 'entry_id': 'grade2-000-لا', 'symbol': 'لا'}]
        path.write_text(json.dumps(lesson, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    names = {i['symbol']: i for i in review['items']}
    for path in sorted((ROOT / 'content/ar/grade1').glob('0[2-5]*.json')):
        lesson = json.loads(path.read_text(encoding='utf-8'))
        lesson['sections'][0]['body'] = ' '.join(
            f"{names[s]['name']}: النقاط البارزة {'، '.join(str(d) for d in names[s]['dots'])}."
            for s in lesson['symbols'])
        if lesson['id'] == 'ar-g1-02':
            lesson['title'] = 'الحروف من ا إلى خ'
            lesson['introduction'] = 'نتعلم الحروف ا ب ت ث ج ح خ. كل حرف منها في خلية واحدة.'
            lesson['sections'][1]['body'] = 'ترقيم الخلية ثابت: العمود الأيسر 1 و2 و3 من الأعلى إلى الأسفل، والعمود الأيمن 4 و5 و6. قارن النقاط البارزة لكل حرف.'
        elif lesson['id'] == 'ar-g1-03':
            lesson['introduction'] = 'نتعلم الحروف د ذ ر ز س، ونقارن النقاط البارزة في كل خلية.'
        elif lesson['id'] == 'ar-g1-04':
            lesson['introduction'] = 'نتعلم الحروف ش ص ض ط ظ ع غ ف ق. انتبه إلى التمييز بين العين والغين وبين الفاء والقاف.'
            lesson['sections'][1]['body'] = 'العين نقاطها 1 و2 و3 و5 و6، والغين نقاطها 1 و2 و6. قارن شكل الخليتين باللمس.'
        elif lesson['id'] == 'ar-g1-05':
            lesson['sections'][1]['title'] = 'التمييز بين النون والياء'
            lesson['sections'][1]['body'] = 'النون نقاطها 1 و3 و4 و5، والياء نقاطها 2 و4. قارن الخليتين باللمس وتعرف إلى مواضع النقاط.'
            lesson['sections'][3]['body'] = 'راجع إيمان الحروف وصحح القيم في ملف المراجعة. تستخدم هذه الدروس القيم المعتمدة في المراجعة البشرية.'
        path.write_text(json.dumps(lesson, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Applied 26 verified English letters and 45 human-reviewed Arabic letters/diacritics; corrected four Arabic lesson explanations.')


if __name__ == '__main__':
    main()

