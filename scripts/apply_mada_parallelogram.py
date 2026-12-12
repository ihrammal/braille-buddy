"""Add the user-authorized Mada supplement as an isolated reference target.

This is a fallback for a missing geometry symbol, not a claim about the 2002
standard. Keep the erroneous signed 2002 candidate and its history intact.
"""
import json
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog, ReviewRecord

ENTRY_ID = "mada-reference-parallelogram"
SOURCE_ID = "mada_arabic_braille_mathematics"
URL = "https://braille.mada.org.qa/مرجع-الرياضيات/"
CELLS = [[1, 2, 4, 5, 6], [1, 2, 4, 5]]


def apply(root=ROOT):
    notes = (
        "Mada new Arabic Braille supplement, explicitly authorized by Iman in chat on "
        "2026-10-20 when no parallelogram symbol was established in the supplied 2002 "
        "geometry table. Not a 2002 mapping. The old candidate 002-063 actually "
        "mislabels cuboid and miscopies its middle cell; it remains withheld. "
        "Standalone reference practice only; no automatic translation."
    )
    record = ReviewRecord(
        entry_id=ENTRY_ID, standard="arabic_2002",
        reviewed_value=json.dumps(CELLS), source_id=SOURCE_ID,
        source_location=URL + " — الأشكال الهندسية؛ متوازي الأضلاع / PARALLELOGRAM / ▱",
        reviewer="iman", review_date="2026-10-20",
        review_method="USER_CHAT_AUTHORIZED_PUBLISHED_SOURCE_FALLBACK",
        decision="APPROVE", notes=notes,
    )
    log = ReviewLog.load(root / "source_material/review/review_records.json")
    latest = log.latest(ENTRY_ID)
    if latest is None or replace(latest, recorded_at="") != record:
        log.record(record)
        log.save()

    path = root / "sources/registry.json"
    registry = json.loads(path.read_text(encoding="utf-8"))
    sources = registry["sources"]
    template = next(s for s in sources if s['source_id'] == 'arabic_braille_2002_reference')
    source = dict(template, source_id=SOURCE_ID, authority="مركز مدى، قطر",
        title="بوابة برايل العربي الموحد — مرجع الرياضيات",
        edition="برايل العربي الجديد؛ نسخة الموقع المتاحة في 20 أكتوبر 2026",
        publication_year=None, source_type="reference_work", scope="Mada parallelogram fallback only; not the 2002 standard.",
        technical_area="mathematics", url=URL, local_path=None, checksum=None,
        retrieval_date="2026-10-20", notes=notes)
    sources[:] = [s for s in sources if s['source_id'] != SOURCE_ID] + [source]
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    path = root / 'standards/arabic_2002/math.json'
    table = json.loads(path.read_text(encoding='utf-8'))
    name = "متوازي الأضلاع (رمز مدى)"
    citation = dict(source_id=SOURCE_ID, source_title=source['title'],
        source_authority=source['authority'], source_version=source['edition'],
        source_year="", source_location=record.source_location,
        page_or_section="الأشكال الهندسية — متوازي الأضلاع",
        verification_status="provisional", verified_by="iman",
        verification_date="2026-10-20", notes=notes)
    row = dict(id=ENTRY_ID, symbol=name, name=name, pronunciation=name,
        description="رمز تكميلي من مرجع مدى، وليس من جدول نظام 2002.",
        cells=CELLS, dot_numbers=[], braille_unicode="⠻⠛", examples=[],
        verification="provisional", notes=notes, sources=[citation])
    table['symbols'][:] = [r for r in table['symbols'] if r['id'] != ENTRY_ID] + [row]
    path.write_text(json.dumps(table, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    apply()
