"""Import the October 20 sheets and rebuild reviewed standalone lessons.

Keep signed dates verbatim, preserve the append-only log, and retain source
wording and comments in lesson sections without inventing equation examples.
"""
import json
import re
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog
from scripts.import_iman_remaining_review import parse_sheet, decision_to_record
from scripts.apply_remaining_approved_reference import apply
from scripts.build_approved_reference_lessons import build
from scripts.apply_mada_parallelogram import apply as apply_mada

FILES = (
    "arabic-contractions-review-009.txt",
    "arabic-contractions-review-010.txt",
    "arabic-contractions-review-011.txt",
    "arabic-contractions-review-012.txt",
    "arabic-foundation-context-review-001.txt",
    "arabic-math-review-002.txt",
    "arabic-math-rules-review-001.txt",
)


def run(root=ROOT):
    log = ReviewLog.load(root / "source_material/review/review_records.json")
    sheets = [parse_sheet(root / "source_material/review_archive/iman-2026-10-22" / name) for name in FILES]
    added = 0
    for sheet in sheets:
        if not sheet["file_approval"].startswith("موافق"):
            raise ValueError(sheet["file"])
        for item in sheet["items"]:
            if not item["review_id"] or item["decision"] != "approve":
                raise ValueError(f"Incomplete approval: {sheet['file']} {item['number']}")
            record = decision_to_record(sheet, item)
            if item["review_id"] == "arabic-math-review-002-063":
                record = replace(record, decision="NEEDS_REVIEW", notes=record.notes + " File footer requests another check of parallelogram cells; withheld from lessons.")
            latest = log.latest(record.entry_id)
            if latest is None or replace(latest, recorded_at="") != record:
                log.record(record)
                added += 1
    log.save()
    counts = apply(root, tuple(n for n in FILES if 'contractions-review' in n or n == 'arabic-math-review-002.txt'))
    apply_mada(root)
    lessons = build(root)
    # Attach approved rule wording to relevant existing lessons. Retain comments
    # as comments, especially the ambiguous 2245 quote notation; do not infer cells.
    for filename, target in (
        ("arabic-foundation-context-review-001.txt", "content/ar/grade1/07_punctuation.json"),
        ("arabic-math-rules-review-001.txt", "content/ar/math/01_operations.json"),
        ("arabic-math-review-002.txt", "content/ar/math/02_relations.json"),
    ):
        path = root / target
        lesson = json.loads(path.read_text(encoding="utf-8"))
        marker = "مراجعة إيمان ٢٠ أكتوبر"
        lesson['sections'] = [s for s in lesson.get('sections', []) if marker not in s.get('body', '')]
        text = (root / "source_material/review_archive/iman-2026-10-22" / filename).read_text(encoding="utf-8-sig")
        for block in re.split(r"(?m)(?=^البند\s+\d+)", text)[1:]:
            item = parse_sheet(root / "source_material/review_archive/iman-2026-10-22" / filename)['items'][int(re.match(r"البند\s+(\d+)", block)[1])-1]
            match = re.search(r"(?m)^النص أو ملاحظة المراجعة:[ \t]*(.*)$", block)
            if not match or (filename == 'arabic-math-review-002.txt' and item['cells']):
                continue
            body = match[1] + (f" تعليق المراجع: {item['comment']}" if item['comment'] else '')
            for english, arabic in (("UEB", "برايل الإنجليزي الموحد"), ("capital", "الحرف الكبير"), ("group", "المجموعة")):
                body = body.replace(english, arabic)
            body += f" المصدر: {item['source'].replace('PDF', 'الملف')}. {marker}؛ البند {item['number']}"
            lesson['sections'].append(dict(kind="explanation", title=item['title'], body=body))
        path.write_text(json.dumps(lesson, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    report = dict(date="2026-10-20", new_decisions=added, applied=counts,
                  reviewed_lessons=len(lessons), files=FILES,
                  pending=["arabic-math-review-002-063", "quote comment 2245 needs clarification before mapping"],
                  supplement="Mada parallelogram ⠻⠛ explicitly authorized in chat; separate source from 2002.",
                  date_note="Foundation sheet signed 20/9/2026; preserved as written.")
    (root / "source_material/review_archive/iman-2026-10-22/applied-2026-10-20.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    print(run())
