"""Apply clear sequences from Iman's previously approved Word reference.

Check both document hash and original paragraph text before recording or teaching
anything. Ambiguous sequences and unsigned PDF candidates are not imported.
"""
import hashlib
import json
import re
import sys
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog, ReviewRecord
from scripts.inspect_approved_arabic_word import NS, parse_suffix

SOURCE_ID = 'arabic_approved_word_reference'
PREFIX = 'arabic-word-reference-'


def apply(root=ROOT):
    evidence = json.loads((root / 'source_material/review_archive/iman-2026-10-22/arabic-word-science-evidence-2026-10-16.json').read_text(encoding='utf-8'))
    source_path = root / Path(evidence['source_path'])
    if hashlib.sha256(source_path.read_bytes()).hexdigest() != evidence['sha256']:
        raise ValueError('Approved Word file changed; re-extract and compare before import.')
    with ZipFile(source_path) as archive:
        doc = ET.fromstring(archive.read('word/document.xml'))
    blocks = {i: ''.join(t.text or '' for t in node.findall('.//w:t', NS))
              for i, node in enumerate(doc.find('w:body', NS))}
    rows = []
    for item in evidence['source_records']:
        if item['section'] == 'science':
            raw_label = re.sub(r'^\s*\d+\s*:\s*', '', item['source_text'])
            label = re.split(r'[-–—]', raw_label)[0].strip()
            rows.append((f"{PREFIX}science-{item['source_row']:03}", label, item))
    for item in evidence['examples']:
        rows.append((f"{PREFIX}example-{item['source_block']}", item['name'], item))
    for entry_id, name, item in rows:
        if blocks[item['source_block']] != item['source_text'] or parse_suffix(item['source_text']) != item['cells']:
            raise ValueError(f'Stale or incorrect source transcription: {entry_id}')
    registry_path = root / 'sources/registry.json'
    registry = json.loads(registry_path.read_text(encoding='utf-8'))
    template = next(s for s in registry['sources'] if s['source_id'] == 'arabic_braille_2002_reference')
    source = dict(template, source_id=SOURCE_ID, title='نظام برايل العربي المطور (معدل) — نسخة Word المعتمدة',
                  edition='النسخة التي اعتمدتها إيمان في 16 أكتوبر 2026', technical_area='science',
                  local_path=source_path.relative_to(root).as_posix(), checksum=evidence['sha256'],
                  notes='User-approved supplied Word edition; distinct from PDF draft transcriptions. Publication year unresolved.')
    registry['sources'][:] = [s for s in registry['sources'] if s['source_id'] != SOURCE_ID] + [source]
    log = ReviewLog.load(root / 'source_material/review/review_records.json')
    table_path = root / 'standards/arabic_2002/science.json'
    table = json.loads(table_path.read_text(encoding='utf-8'))
    for entry_id, name, item in rows:
        location = f"نسخة Word المعتمدة؛ فقرة {item['source_block']}"
        notes = f"Explicit user approval of supplied Word source on 2026-10-16. SHA256 {evidence['sha256']}. Source text: {item['source_text']}. Exact reference sequence only; no generated formula translation."
        record = ReviewRecord(entry_id=entry_id, standard='arabic_2002', reviewed_value=json.dumps(item['cells']),
            source_id=SOURCE_ID, source_location=location, reviewer='iman', review_date='2026-10-16',
            review_method='USER_APPROVED_WORD_SOURCE_EXACT_TRANSCRIPTION', decision='APPROVE', notes=notes)
        latest = log.latest(entry_id)
        if latest is None or replace(latest, recorded_at='') != record:
            log.record(record)
        citation = dict(source_id=SOURCE_ID, source_title=source['title'], source_authority=source['authority'],
            source_version=source['edition'], source_year='', source_location=location, page_or_section=location,
            verification_status='provisional', verified_by='iman', verification_date='2026-10-16', notes=notes)
        symbol = name + ' (مرجع Word)'
        row = dict(id=entry_id, symbol=symbol, name=name, pronunciation=name, description=name,
            cells=item['cells'], dot_numbers=item['cells'][0] if len(item['cells']) == 1 else [],
            braille_unicode=item['braille'], verification='provisional', examples=[], notes=notes, sources=[citation])
        table['symbols'][:] = [r for r in table['symbols'] if r['id'] != entry_id] + [row]
    log.save()
    registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    table_path.write_text(json.dumps(table, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return len(rows)


if __name__ == '__main__':
    print(f'Applied {apply()} clear approved Word sequences.')
