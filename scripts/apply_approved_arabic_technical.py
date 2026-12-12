"""Apply Iman's signed first technical batch, preserving review evidence.

Contraction cells are available for reference only: their context rules have
not been reviewed, so these rows must not participate in translation.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog, ReviewRecord


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def write(path, data):
    (ROOT / path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    path = "source_material/review/arabic_technical_candidates_001.json"
    batch = read(path)
    tables = {name: read(f"standards/arabic_2002/{name}.json")
              for name in ("math", "science", "grade2", "indicators")}
    sheets = {}
    for category in ("math", "science", "contractions"):
        sheet = (ROOT / f"source_material/review_archive/iman-2026-10-22/arabic-{category}-review-001.txt").read_text(encoding="utf-8-sig")
        if "الموافقة العامة إن وجدت: موافق" not in sheet or "15/10/2026" not in sheet:
            raise ValueError(f"Missing signed approval: {category}")
        sheets[category] = sheet
    log = ReviewLog.load(ROOT / "source_material/review/review_records.json")
    for item in batch["records"]:
        category, number = item["category"], item["item"]
        block = sheets[category].split(f"البند {number}:", 1)[1].split("البند ", 1)[0]
        decision = block.split("القرار:", 1)[1].splitlines()[0].strip()
        comment = block.split("التصحيح أو التعليق:", 1)[1].splitlines()[0].strip()
        name = "indicators" if category == "math" and number == 1 else "grade2" if category == "contractions" else category
        symbol, label = item["symbol"], item["name"]
        cells = item["candidate_cells"]
        if category == "science" and number == 2:
            assert "2-5" in comment
            cells = [[1, 3, 4], [1, 2, 3], [1, 3, 4], [2, 5]]
        if category == "contractions" and number == 3:
            assert "برمج" in comment
            symbol = label = "برمج"
        row = next((r for r in tables[name]["symbols"] if r["symbol"] == symbol), None)
        if row is None:
            row = dict(id=f"{name}-technical-001-{number:03d}", symbol=symbol, examples=[])
            tables[name]["symbols"].append(row)
        location = (f'PDF p.{item["source_pdf_page"]}; printed p.{item["source_printed_page"]}; '
                    f'table row {item["source_table_row"]}; {item["review_id"]}')
        note = ("Signed review sheet dated 2026-10-15; application confirmed in chat on 2026-10-16. "
                "Cell approval only; context rules are not approved. Publication metadata remains incomplete. "
                f"Sheet decision: {decision or '(covered by signed general approval)'}. Comment: {comment}")
        if category == "contractions":
            note += " Reference cells only; automatic contraction translation disabled pending context review."
        if category == "contractions" and number == 3:
            note += " Corrected spelling برمج explicitly confirmed in chat on 2026-10-16."
        latest = log.latest(row["id"])
        if not (latest and latest.notes == note and latest.reviewed_value == json.dumps(cells)):
            log.record(ReviewRecord(entry_id=row["id"], standard="arabic_2002", reviewed_value=json.dumps(cells),
                source_id=batch["source_id"], source_location=location, reviewer="iman", review_date="2026-10-15",
                review_method="USER_EDITED_REVIEW_SHEET_AND_CHAT_CONFIRMATION", decision="APPROVE", notes=note,
                previous_verification=row.get("verification", ""), previous_value=json.dumps(row.get("cells", row.get("dot_numbers", [])))))
        citation = dict(source_id=batch["source_id"], source_title="نظام برايل العربي المطور",
            source_authority="مؤتمر تطوير وتوحيد خط برايل العربي، الرياض", source_version="نظام أقر في أكتوبر 2002؛ تاريخ طباعة النسخة غير مثبت",
            source_year="", source_location=location, page_or_section=location, verification_status="provisional",
            verified_by="iman", verification_date="2026-10-15", notes=note)
        row.update(cells=cells, dot_numbers=cells[0] if len(cells) == 1 else [],
            braille_unicode="".join(chr(0x2800 + sum(1 << (d - 1) for d in c)) for c in cells),
            name=label, pronunciation=label, description=label, verification="provisional", notes=note, sources=[citation])
        if category == "contractions":
            row.update(contraction_type="", condition="standalone_word")
        item.update(entry_id=row["id"], approved_symbol=symbol, approved_cells=cells, decision="APPROVE",
                    sheet_decision=decision, review_comment=comment, reviewer="iman", review_date="2026-10-15", production_changed=True)
    log.save()
    for name, table in tables.items():
        table.update(verification="provisional", notes="Contains human-reviewed development mappings and unreviewed rows. Check each entry; the complete table is not approved.")
        write(f"standards/arabic_2002/{name}.json", table)
    batch["production_changed"] = True
    write(path, batch)
    # Teach the four approved signs in isolation; expression spacing and signed
    # numbers require their own source/context review.
    lesson_path = "content/ar/math/01_operations.json"
    lesson = read(lesson_path)
    lesson.update(curriculum_class="draft_mapping_dependent", release_class="development",
        introduction="نتعلم خلايا علامات العمليات الأربع التي اعتمدها إيمان. هذا الدرس للرموز المنفردة؛ قواعد كتابة المعادلات تحتاج مراجعة مستقلة.",
        examples=[])
    rows = {r["symbol"]: r for r in tables["math"]["symbols"]}
    lesson["sections"] = [dict(kind="explanation", title="العلامات المعتمدة", body=" ".join(
        rows[s]["name"] + ": " + " ثم ".join("-".join(map(str, c)) for c in rows[s]["cells"]) + "." for s in lesson["symbols"]))]
    lesson["exercises"] = [dict(id=f"ar-math-01-reviewed-{n}", type="write", symbol=s,
        explanation="اكتب " + rows[s]["name"] + ".") for n, s in enumerate(lesson["symbols"], 1)]
    write(lesson_path, lesson)
    print("Applied 39 reviewed technical items; contraction translation remains disabled; updated isolated operations lesson.")


if __name__ == "__main__":
    main()
