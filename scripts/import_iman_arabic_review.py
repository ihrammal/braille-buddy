"""Import Iman's explicit item decisions without promoting teaching mappings."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog, ReviewRecord


def main():
    path = ROOT / 'source_material/review_archive/iman-2026-10-22/arabic-2002-alphabet-review.json'
    payload = json.loads(path.read_text(encoding='utf-8'))
    text = (path.with_suffix('.txt')).read_text(encoding='utf-8-sig')
    words = {'واحد': 1, 'اثنان': 2, 'ثلاثة': 3, 'أربعة': 4, 'خمسة': 5, 'ستة': 6}
    blocks = re.findall(r'^البند (\d+)\. (.*?)\. الرمز: (.*?)\.\s*\n(.*?)(?=^البند |\Z)', text, re.M | re.S)
    assert [int(b[0]) for b in blocks] == list(range(1, 46))
    rows = {}
    for table in (ROOT / 'standards/arabic_2002').glob('*.json'):
        for row in json.loads(table.read_text(encoding='utf-8')).get('symbols', []):
            if table.stem == 'letters':
                rows[row['symbol']] = row
    log = ReviewLog.load(ROOT / 'source_material/review/review_records.json')
    pending = []
    for item, block in zip(payload['items'], blocks):
        number, name, symbol, body = block
        assert item['item'] == int(number)
        dot_text = re.search(r'النقاط البارزة: (.*?)\.', body).group(1)
        dots = [words[w.strip()] for w in dot_text.split('،')]
        assert dots == sorted(set(dots)) and all(1 <= d <= 6 for d in dots)
        annotation = body.split('قرارك:', 1)[1].split('\n', 1)[1].strip()
        assert annotation.startswith(('موافقة', 'تم التعديل'))
        previous = {k: item[k] for k in ('symbol', 'name', 'dots')}
        item.update(symbol=symbol, name=name, dots=dots, decision='APPROVE',
                    reviewer='iman', review_date='2026-10-13',
                    review_annotation=annotation, origin='human_reviewed_corrected_transcription')
        item.setdefault('previous_transcription', previous)
        row = rows.get(symbol)
        entry_id = row['id'] if row else f'arabic-2002-review-item-{int(number):03d}'
        item['entry_id'] = entry_id
        braille = chr(0x2800 + sum(1 << (d - 1) for d in dots))
        record = ReviewRecord(entry_id=entry_id, standard='arabic_2002',
            reviewed_value=f'dots {dots} {braille}', source_id='arabic_braille_2002_reference',
            source_location=f"PDF p.{item['pdf_page']}; printed p.{item['printed_page']}; item {number}; {symbol}",
            reviewer='iman', review_date='2026-10-13',
            review_method='USER_EDITED_REVIEW_SHEET_AND_CHAT_CONFIRMATION', decision='APPROVE',
            notes=f'{name}: {annotation}. Evidence: source_material/review_archive/iman-2026-10-22/arabic-2002-alphabet-review.txt. Review date is the date confirmation was received. Source authority sign-off remains pending.',
            previous_verification=row.get('verification', '') if row else '',
            previous_value=f"dots {row.get('dot_numbers', [])}" if row else 'No corresponding letters dataset row')
        pending.append(record)
    for record in pending:
        latest = log.latest(record.entry_id)
        if latest is None or (latest.reviewed_value, latest.review_date, latest.notes) != (record.reviewed_value, record.review_date, record.notes):
            log.record(record)
    log.save()
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Imported {len(pending)} approved decisions; teaching datasets were not promoted.')


if __name__ == '__main__':
    main()
