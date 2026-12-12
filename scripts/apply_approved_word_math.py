"""Teach exact, unambiguous math examples from the approved Word edition."""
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
from scripts.inspect_approved_arabic_word import NS, braille, parse_suffix
from app.standards.review_decisions import ReviewLog, ReviewRecord

BLOCKS = (471, 475, 490, 494, 498, 582, 585, 587, 589, 593, 624, 626, 628, 630, 632, 634, 639, 641, 644)
SOURCE_ID = 'arabic_approved_word_math_reference'


def parse_sequence(text):
    parts = re.split(r'\s*[-–—]\s*', text.strip())
    cells = []
    for part in parts:
        if part == 'فراغ':
            cells.append([])
        elif re.fullmatch('[1-6]+', part) and list(part) == sorted(set(part)):
            cells.append([int(d) for d in part])
        else:
            raise ValueError(f'Unclear complete sequence: {text}')
    return cells


def apply(root=ROOT):
    evidence = json.loads((root / 'source_material/review_archive/iman-2026-10-22/arabic-word-science-evidence-2026-10-16.json').read_text(encoding='utf-8'))
    path = root / evidence['source_path']
    if hashlib.sha256(path.read_bytes()).hexdigest() != evidence['sha256']:
        raise ValueError('Approved Word file hash changed')
    with ZipFile(path) as archive:
        doc = ET.fromstring(archive.read('word/document.xml'))
    blocks = {i: ''.join(t.text or '' for t in n.findall('.//w:t', NS))
              for i, n in enumerate(doc.find('w:body', NS))}
    rows = [(n, blocks[n-1].strip(), parse_sequence(blocks[n])) for n in BLOCKS]
    # Unlike the old PDF workpaper, the approved Word row identifies cuboid
    # correctly and supplies its complete cells without ambiguity.
    if 'متوازي المستطيلات' not in blocks[841]:
        raise ValueError('Expected approved cuboid row is missing')
    rows.append((841, 'متوازي المستطيلات', parse_suffix(blocks[841])))
    registry_path = root / 'sources/registry.json'
    registry = json.loads(registry_path.read_text(encoding='utf-8'))
    source = dict(next(s for s in registry['sources'] if s['source_id'] == 'arabic_approved_word_reference'),
                  source_id=SOURCE_ID, technical_area='mathematics', scope='Exact examples in the user-approved Word edition.')
    registry['sources'][:] = [s for s in registry['sources'] if s['source_id'] != SOURCE_ID] + [source]
    table_path = root / 'standards/arabic_2002/math.json'
    table = json.loads(table_path.read_text(encoding='utf-8'))
    log = ReviewLog.load(root / 'source_material/review/review_records.json')
    for block, label, cells in rows:
        entry_id = f'arabic-word-reference-math-{block}'
        location = (f'نسخة Word المعتمدة؛ فقرة {block}' if block == 841 else
                    f'نسخة Word المعتمدة؛ فقرة {block-1} والجواب الكامل في فقرة {block}')
        notes = f'User-approved Word edition 2026-10-16; SHA256 {evidence["sha256"]}; exact text: {blocks[block]}. No reconstructed answers or generated equation rules.'
        record = ReviewRecord(entry_id=entry_id, standard='arabic_2002', reviewed_value=json.dumps(cells),
            source_id=SOURCE_ID, source_location=location, reviewer='iman', review_date='2026-10-16',
            review_method='USER_APPROVED_WORD_SOURCE_EXACT_TRANSCRIPTION', decision='APPROVE', notes=notes)
        latest = log.latest(entry_id)
        if latest is None or replace(latest, recorded_at='') != record:
            log.record(record)
        citation = dict(source_id=SOURCE_ID, source_title=source['title'], source_authority=source['authority'],
            source_version=source['edition'], source_year='', source_location=location, page_or_section=location,
            verification_status='provisional', verified_by='iman', verification_date='2026-10-16', notes=notes)
        row = dict(id=entry_id, symbol=label+' (مرجع Word)', name=label, pronunciation=label,
            description='تسلسل المثال الكامل المنقول من المرجع، بما فيه الخلايا الفارغة.',
            cells=cells, dot_numbers=[], braille_unicode=braille(cells), verification='provisional',
            examples=[], notes=notes, sources=[citation])
        table['symbols'][:] = [r for r in table['symbols'] if r['id'] != entry_id] + [row]
    log.save()
    table_path.write_text(json.dumps(table, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return len(rows)


if __name__ == '__main__':
    print(f'Applied {apply()} complete approved math examples.')
