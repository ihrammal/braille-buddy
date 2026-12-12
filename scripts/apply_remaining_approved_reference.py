"""Apply signed October 18–19 cells as provisional reference entries.

No contextual translation rules or unsigned rows are enabled by this step.
Read sheets afresh, and require matching individual decisions in the log.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.import_iman_remaining_review import SIGNED_FILES, parse_sheet
from app.standards.review_decisions import ReviewLog


def apply(root=ROOT, filenames=SIGNED_FILES):
    def read(path):
        return json.loads((root / path).read_text(encoding="utf-8"))

    def save(path, value):
        (root / path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    log = ReviewLog.load(root / "source_material/review/review_records.json")
    tables = {name: read(f"standards/arabic_2002/{name}.json") for name in ("grade2", "science", "math")}
    counts = {"grade2": 0, "science": 0, "math": 0}
    # Validate the entire batch before writing any production file.
    for filename in filenames:
        if "rules" in filename:
            continue
        sheet = parse_sheet(root / "source_material/review_archive/iman-2026-10-22" / filename)
        if not sheet["file_approval"].startswith("موافق"):
            raise ValueError(f"Missing file approval: {filename}")
        category = "math" if "math" in filename else "science" if "chemical" in filename else "grade2"
        for item in sheet["items"]:
            if item["decision"] != "approve":
                continue
            cells = item["cells"]
            if not cells or item["review_id"] == "arabic-math-review-002-063":
                continue
            records = [r for r in log.entries.get(item["review_id"], []) if r.standard == "arabic_2002"]
            if not cells or not records or records[-1].decision != "APPROVE" or json.loads(records[-1].reviewed_value) != cells:
                raise ValueError(f"Missing matching cell approval: {item['review_id']}")
            record = records[-1]
            # Full chemical labels avoid collisions with unit symbols such as N.
            symbol = item["title"]
            note = "Human-reviewed cells for reference. Contextual translation and formula rules are not enabled by this entry."
            citation = dict(source_id=record.source_id, source_title="نظام برايل العربي المطور",
                source_authority="مؤتمر تطوير وتوحيد خط برايل العربي، الرياض",
                source_version="نظام أقر في أكتوبر 2002؛ تاريخ طباعة النسخة غير مثبت", source_year="",
                source_location=record.source_location, page_or_section=record.source_location,
                verification_status="provisional", verified_by=record.reviewer,
                verification_date=record.review_date, notes=record.notes)
            row = dict(id=item["review_id"], symbol=symbol, name=symbol, pronunciation=symbol,
                description=symbol, cells=cells, dot_numbers=cells[0] if len(cells) == 1 else [],
                braille_unicode=item["braille"], examples=[], verification="provisional",
                notes=note, sources=[citation])
            if category == "grade2":
                row.update(contraction_type="", condition="standalone_word")
            rows = tables[category]["symbols"]
            rows[:] = [r for r in rows if r["id"] != row["id"]]
            rows.append(row)
            counts[category] += 1
    for name, table in tables.items():
        save(f"standards/arabic_2002/{name}.json", table)
    return counts


if __name__ == "__main__":
    print(apply())
