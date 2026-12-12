"""Record Iman's signed review sheets from ``source_material/review_archive/iman-2026-10-22`` in the decision log.

This script does two things and nothing else:

* It appends one :class:`ReviewRecord` per decided item of the review sheets
  Iman signed on 2026-10-18 and 2026-10-19 to ``source_material/review/review_records.json``
  (the permanent, append-only decision log read by the promotion gates).
* It writes a human-readable status record,
  ``source_material/review_archive/iman-2026-10-22/03-approved-files-and-symbols-2026-10-19.txt`` plus a JSON
  twin, listing which review files are approved, which are still open, and the
  approved symbols per file.

Recording a decision is not promotion.  Nothing in ``standards/`` or
``content/`` is touched; teaching datasets change only through
``scripts/promote_verified.py``.

An item whose decision line is not legible (a stray keystroke instead of
«موافق») is recorded as NEEDS_REVIEW, never as an approval, and is named in the
status record so the reviewer can confirm it.

Usage::

    python scripts/import_iman_remaining_review.py           # record + write status
    python scripts/import_iman_remaining_review.py --check   # parse only, write nothing
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.review_decisions import ReviewLog, ReviewRecord  # noqa: E402

REVIEW_DIR = REPO_ROOT / "source_material/review_archive/iman-2026-10-22"
RECORDS_PATH = REPO_ROOT / "source_material" / "review" / "review_records.json"
STATUS_TXT = REVIEW_DIR / "03-approved-files-and-symbols-2026-10-19.txt"
STATUS_JSON = REVIEW_DIR / "approved-files-and-symbols-2026-10-19.json"

REVIEWER = "iman"
REVIEW_DATE = "2026-10-18"
STATUS_DATE = "2026-10-19"
REVIEW_METHOD = "USER_EDITED_REVIEW_SHEET_AND_CHAT_CONFIRMATION"
SOURCE_ID = "arabic_braille_2002_reference"
STANDARD = "arabic_2002"

#: Signed October 18–19 sheets, in review order.
SIGNED_FILES: tuple[str, ...] = (
    "arabic-contraction-rules-review-001.txt",
    "arabic-contractions-review-002.txt",
    "arabic-contractions-review-003.txt",
    "arabic-contractions-review-004.txt",
    "arabic-contractions-review-005.txt",
    "arabic-contractions-review-006.txt",
    "arabic-contractions-review-007.txt",
    "arabic-contractions-review-008.txt",
    "arabic-contractions-review-009.txt",
    "arabic-chemical-elements-review-001.txt",
)

ITEM_START = re.compile(r"^البند\s+(\d+)[.:]?\s*(.*)$")
DECISION = re.compile(r"^القرار(?: بشأن القاعدة)?:[ \t]*(.*)$", re.M)
COMMENT = re.compile(r"^(?:التصحيح أو التعليق|التعليق):[ \t]*(.*)$", re.M)
CELLS = re.compile(r"^الخلايا المرشحة بالترتيب:[ \t]*(.*)$", re.M)
CELLS_ALT = re.compile(r"^الخلايا:[ \t]*(.*)$", re.M)
BRAILLE = re.compile(r"^برايل:[ \t]*(.*)$", re.M)
SOURCE = re.compile(r"^المصدر:[ \t]*(.*)$", re.M)
REVIEW_ID = re.compile(r"^معرّف المراجعة:[ \t]*(.*)$", re.M)
FILE_APPROVAL = re.compile(r"^الموافقة العامة إن وجدت:[ \t]*(.*)$", re.M)
REVIEWER_LINE = re.compile(r"^اسم المراجع وتاريخ المراجعة:[ \t]*(.*)$", re.M)
FOOTER = re.compile(r"^(نهاية الملف|الموافقة العامة|اسم المراجع)")


def parse_cells(text: str | None) -> list[list[int]] | None:
    """``"5 ثم 1-4"`` -> ``[[5], [1, 4]]``; ``None`` when not readable cells."""
    if not text:
        return None
    text = text.strip()
    if "لا توجد" in text or not text:
        return None
    cells: list[list[int]] = []
    for part in re.split(r"\s+ثم\s+", text):
        part = part.strip()
        if not re.fullmatch(r"\d(?:-\d)*", part):
            return None
        dots = sorted({int(d) for d in part.split("-")})
        if not all(1 <= d <= 6 for d in dots):
            return None
        cells.append(dots)
    return cells or None


def braille_of(cells: list[list[int]] | None) -> str:
    if not cells:
        return ""
    return "".join(chr(0x2800 + sum(1 << (d - 1) for d in cell)) for cell in cells)


def classify_decision(raw: str | None) -> str:
    decision = (raw or "").strip()
    if not decision:
        return "undecided"
    if decision.startswith(("موافق", "موافقة")):
        return "approve"
    if decision.startswith("يحتاج"):
        return "needs_review"
    return "ambiguous"


def parse_sheet(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    first_item = next(
        (i for i, line in enumerate(lines) if ITEM_START.match(line)), len(lines)
    )
    body = lines[first_item:]
    while body and FOOTER.match(body[-1]):
        body.pop()

    items: list[dict[str, Any]] = []
    current: list[str] | None = None
    for line in body:
        if ITEM_START.match(line):
            if current is not None:
                items.append(_parse_item(current))
            current = [line]
        elif current is not None:
            current.append(line)
    if current is not None:
        items.append(_parse_item(current))

    # Explicit label corrections written by Iman on the October 20 sheets.
    corrected_labels = {
        "arabic-contractions-review-010-005": "حاسب",
        "arabic-contractions-review-010-013": "لل",
        "arabic-contractions-review-010-014": "ست",
        "arabic-contractions-review-010-020": "اللائي",
        "arabic-contractions-review-011-002": "اللاتي",
        "arabic-math-review-002-021": "لو",
        "arabic-math-review-002-071": "نصف القطر (نق)",
    }
    for item in items:
        if item["review_id"] in corrected_labels and item["comment"]:
            item["title"] = corrected_labels[item["review_id"]]

    approval = FILE_APPROVAL.search(text)
    reviewer = REVIEWER_LINE.search(text)
    return {
        "file": path.name,
        "file_approval": approval.group(1).strip() if approval else "",
        "reviewer_line": reviewer.group(1).strip() if reviewer else "",
        "items": items,
    }


def _parse_item(lines: list[str]) -> dict[str, Any]:
    text = "\n".join(lines)
    header = ITEM_START.match(lines[0])
    assert header is not None
    decision = DECISION.search(text)
    comment = COMMENT.search(text)
    cells_text = CELLS.search(text) or CELLS_ALT.search(text)
    cells = parse_cells(cells_text.group(1) if cells_text else None)
    return {
        "number": int(header.group(1)),
        "title": header.group(2).strip(),
        "review_id": (REVIEW_ID.search(text) or _Empty()).group(1).strip()
        if REVIEW_ID.search(text)
        else "",
        "cells": cells,
        "braille": braille_of(cells),
        "source": (SOURCE.search(text).group(1).strip() if SOURCE.search(text) else ""),
        "decision_raw": decision.group(1).strip() if decision else "",
        "decision": classify_decision(decision.group(1) if decision else ""),
        "comment": comment.group(1).strip() if comment else "",
    }


class _Empty:
    def group(self, _n: int) -> str:
        return ""


def decision_to_record(sheet: dict[str, Any], item: dict[str, Any]) -> ReviewRecord:
    """One signed item -> one log entry, with NEEDS_REVIEW when illegible."""
    signed_date = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", sheet["reviewer_line"])
    # The October 18 rules sheet uses an Arabic comma in its written date.
    review_date = (f"{signed_date[3]}-{int(signed_date[2]):02}-{int(signed_date[1]):02}"
                   if signed_date else REVIEW_DATE)
    if item["cells"]:
        reviewed_value = json.dumps(item["cells"], ensure_ascii=False)
    elif sheet["file"].startswith("arabic-contraction-rules"):
        reviewed_value = f"قاعدة: {item['title']} (لا خلايا مرشحة في البند)"
    else:
        reviewed_value = item["title"]

    decision = "APPROVE" if item["decision"] == "approve" else "NEEDS_REVIEW"
    note_parts = [f"{item['title']}." if item["title"] else ""]
    note_parts.append(f"Signed sheet {sheet['file']} dated {review_date}.")
    if item["decision"] == "approve":
        note_parts.append(f"Sheet decision: {item['decision_raw']}.")
    else:
        note_parts.append(
            "Sheet decision line is not legible "
            f"({item['decision_raw']!r}); recorded as NEEDS_REVIEW, not as approval."
        )
    if item["comment"]:
        note_parts.append(f"Comment: {item['comment']}")
    if sheet["file"].startswith("arabic-contractions"):
        note_parts.append("Cell approval only; word list and context rules reviewed separately.")
    if sheet["file"].startswith("arabic-contraction-rules"):
        note_parts.append("Rule text approval only; long equation examples need separate review.")
    if sheet["file"].startswith("arabic-chemical"):
        note_parts.append(
            "Reference note: نظام برايل العربي المطور is the sole authority for these cells."
        )
    notes = " ".join(part for part in note_parts if part)

    return ReviewRecord(
        entry_id=item["review_id"],
        standard=STANDARD,
        reviewed_value=reviewed_value,
        source_id=SOURCE_ID,
        source_location=item["source"],
        reviewer=REVIEWER,
        review_date=review_date,
        review_method=REVIEW_METHOD,
        decision=decision,
        notes=notes,
        previous_verification="",
        previous_value="Not compared with datasets in this step.",
    )


REMAINING_FILES: tuple[tuple[str, str], ...] = (
    ("arabic-foundation-context-review-001.txt", "قواعد التشكيل والترقيم وسياقات المؤشرات"),
    ("arabic-contractions-review-010.txt", "صفوف الاختصارات 188–209"),
    ("arabic-contractions-review-011.txt", "صفوف الاختصارات 210–231"),
    ("arabic-contractions-review-012.txt", "صفوف الاختصارات 232–252"),
    ("arabic-math-review-002.txt", "بقية رموز الرياضيات والوحدات، صفحات 39–59"),
    ("arabic-math-rules-review-001.txt", "ضوابط الرياضيات وسياقات استعمالها"),
    ("arabic-science-review-002.txt", "صفوف العلوم 9–91، صفحات 62–66"),
    ("arabic-science-rules-review-001.txt", "ضوابط العلوم والصيغ والأيونات"),
)

PREVIOUSLY_APPROVED: tuple[dict[str, str], ...] = (
    {
        "file": "ueb-alphabet-review.txt",
        "items": "26",
        "status": "معتمد بالكامل، سُجّل في 13/10/2026 (letters-*).",
    },
    {
        "file": "arabic-2002-alphabet-review.txt",
        "items": "45",
        "status": "معتمد بالكامل، سُجّل في 13/10/2026 عبر scripts/import_iman_arabic_review.py.",
    },
    {
        "file": "arabic-numbers-punctuation-review.txt",
        "items": "30",
        "status": "معتمد بالكامل («تمت الموافقة على جميع البنود من 1 إلى 30»)، سُجّل في 14/10/2026.",
    },
    {
        "file": "ueb-core-notation-review.txt",
        "items": "128",
        "status": (
            "معتمد على مستوى الملف («Approved» بتاريخ 15/10/2026). كل المعرّفات الـ128 "
            "موجودة في سجل القرارات من دفعات المراجعة السابقة؛ المتبقّي تحديث سجل المرشحات الآلي."
        ),
    },
    {
        "file": "arabic-contractions-review-001.txt",
        "items": "11",
        "status": "معتمد في 15/10/2026 (grade2-technical-001)، بما فيه تصحيح «برمج».",
    },
    {
        "file": "arabic-math-review-001.txt",
        "items": "20",
        "status": (
            "معتمد في 15/10/2026؛ البند 1 والبنود 7–20 مسجّلة (indicators-001-number، "
            "math-technical-001)؛ بنود 2–6 غير مسجّلة — انظر الملاحظات."
        ),
    },
    {
        "file": "arabic-science-review-001.txt",
        "items": "8",
        "status": "معتمد في 15/10/2026 (science-technical-001)، بما فيه تصحيح المليمتر المكعب.",
    },
    {
        "file": "arabic-word-approved-science-reference-2026-10-16.txt",
        "items": "91 + 103 + 18",
        "status": (
            "مرجع Word المعتمد صراحة؛ استخراج موثّق مع بصمة الملف. القيم منه معتمدة "
            "لا حاجة لإعادة اعتمادها؛ المطابقة مع مسح الرياضيات والاختصارات عمل مستقل."
        ),
    },
)


def build_status(sheets: list[dict[str, Any]]) -> dict[str, Any]:
    newly_recorded = []
    approved_symbols: dict[str, list[dict[str, Any]]] = {}
    for sheet in sheets:
        counts: dict[str, int] = {}
        for item in sheet["items"]:
            counts[item["decision"]] = counts.get(item["decision"], 0) + 1
        corrections = [
            {"id": item["review_id"], "title": item["title"], "comment": item["comment"]}
            for item in sheet["items"]
            if item["comment"]
        ]
        newly_recorded.append(
            {
                "file": sheet["file"],
                "reviewer_line": sheet["reviewer_line"],
                "file_approval": sheet["file_approval"],
                "items": len(sheet["items"]),
                "approve": counts.get("approve", 0),
                "needs_review": counts.get("needs_review", 0),
                "ambiguous": counts.get("ambiguous", 0),
                "undecided": counts.get("undecided", 0),
                "corrections": corrections,
                "recorded_in_log": all(bool(i["review_id"]) for i in sheet["items"]),
            }
        )
        approved_symbols[sheet["file"]] = [
            {
                "id": item["review_id"],
                "title": item["title"],
                "cells": item["cells"],
                "braille": item["braille"],
                "source": item["source"],
                "decision": item["decision"],
            }
            for item in sheet["items"]
        ]

    remaining = []
    for name, description in REMAINING_FILES:
        path = REVIEW_DIR / name
        if not path.is_file():
            continue
        sheet = parse_sheet(path)
        undecided = sum(1 for i in sheet["items"] if i["decision"] == "undecided")
        remaining.append(
            {
                "file": name,
                "items": len(sheet["items"]),
                "undecided": undecided,
                "description": description,
            }
        )

    flags = [
        "arabic-contractions-review-005.txt بند 12 «غير»: نص القرار حرفة واحدة «ر»؛ "
        "سُجّل NEEDS_REVIEW لا موافقة؛ يلزم تأكيد صريح.",
        "arabic-math-review-001.txt بند 8 «يساوي تقريبًا»: نص القرار «v» في الملف، "
        "لكنه سُجّل APPROVE بخلايا صحيحة في 15/10؛ يلزم تأكيد عند مراجعة الملف كاملًا.",
        "arabic-math-review-001.txt بند 20: قراره فارغ في الملف لكنه مسجّل APPROVE في 15/10.",
        "arabic-math-review-001.txt البنود 2–6 (الجمع، الطرح، الضرب، القسمة، يساوي) "
        "معتمدة في الملف لكنها غير موجودة في سجل القرارات؛ يلزم تسجيلها عند الترقية.",
        "تأكيدات إملائية داخل الاختصارات: 002-002 «ثقاف» ليست «ثالث»، 002-003 «أثناء»، "
        "002-012 «أحيان»، 005-021 «قطع» (واسم المراجع في 006 يشير تصحيح «قطع»).",
        "01-source-and-mapping-decisions.txt: المفاتيح اللاتينية للوحدات وα وβ وأحرف "
        "c/g/k/v مقبولة كما هي مكتوبة؛ سنة النشر مؤقتة 2002؛ الماء والأمثلة الطويلة "
        "تُعتمد من نص Word (انظر 02-approved-word-reference-status.txt).",
        "ueb-core-notation-review.txt معتمد على مستوى الملف؛ تحديث سجل المرشحات الآلي "
        "عمل متابعة منفصل لم يُنفَّذ بعد.",
        "صفوف grade1 القديمة المكررة للمحروف المعتمدة تحتاج مصالحة برمجية مع سجل الحروف؛ "
        "لا تحتاج موافقة جديدة.",
        "الترقية إلى بيانات التدريس لم تتم: لا يزال كل ما سبق قرارات فقط في review_records.json.",
    ]

    return {
        "generated_by": "scripts/import_iman_remaining_review.py",
        "generated_at": STATUS_DATE,
        "note": (
            "Status record only. It reflects decisions Iman wrote in the review sheets; "
            "it changes no teaching data. Promotion remains a separate act through "
            "scripts/promote_verified.py."
        ),
        "newly_recorded": newly_recorded,
        "previously_approved": list(PREVIOUSLY_APPROVED),
        "remaining": remaining,
        "flags": flags,
        "approved_symbols": approved_symbols,
    }


def write_status_txt(status: dict[str, Any]) -> None:
    lines: list[str] = []
    add = lines.append
    add("سجل حالة مراجعة إيمان — 19 أكتوبر 2026")
    add("أُنشئ آليًا من ملفات source_material/review_archive/iman-2026-10-22 ومن سجل source_material/review/review_records.json.")
    add("هذا سجل حالة فقط: لا يغيّر بيانات التطبيق ولا يعتمد الدروس؛ الترقية عمل مستقل.")
    add("")
    add("أولًا — ملفات اعتمدها إيمان في هذه الجولة (سُجّلت قراراتها في review_records.json)")
    for entry in status["newly_recorded"]:
        add(f"* {entry['file']}")
        add(f"  عدد البنود: {entry['items']}؛ موافق: {entry['approve']}؛ "
            f"يحتاج مراجعة: {entry['needs_review']}؛ غير مقروء: {entry['ambiguous']}؛ "
            f"بلا قرار: {entry['undecided']}.")
        add(f"  الموافقة العامة: {entry['file_approval'] or '—'}")
        add(f"  المراجع: {entry['reviewer_line'] or '—'}")
        for correction in entry["corrections"]:
            add(f"  تعليق على {correction['id']} ({correction['title']}): {correction['comment']}")
    add("")
    add("ثانيًا — ملفات معتمدة سابقًا ومسجّلة")
    for entry in status["previously_approved"]:
        add(f"* {entry['file']} — عدد البنود: {entry['items']}")
        add(f"  {entry['status']}")
    add("")
    add("ثالثًا — ملفات ما زالت قيد المراجعة (لم تُكتب قراراتها بعد)")
    total = 0
    for entry in status["remaining"]:
        total += entry["items"]
        add(f"* {entry['file']} — {entry['items']} بندًا؛ بلا قرار: {entry['undecided']}. {entry['description']}")
    add(f"* المجموع المتبقّي: {total} بندًا.")
    add("")
    add("رابعًا — ملاحظات ونقاط تحتاج تأكيد")
    for flag in status["flags"]:
        add(f"* {flag}")
    add("")
    add("خامسًا — الرموز المعتمدة بندًا بندًا")
    add("الصيغة: معرّف المراجعة | الاسم | الخلايا | برايل | المصدر.")
    for name, symbols in status["approved_symbols"].items():
        add("")
        add(f"الملف {name}:")
        for symbol in symbols:
            cells_text = " ثم ".join("-".join(str(d) for d in cell) for cell in (symbol["cells"] or []))
            mark = "" if symbol["decision"] == "approve" else " [غير معتمد: يحتاج مراجعة]"
            add(f"{symbol['id']} | {symbol['title']} | {cells_text or '—'} | {symbol['braille'] or '—'} | {symbol['source']}{mark}")
    STATUS_TXT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="parse and report only")
    args = parser.parse_args()

    sheets = [parse_sheet(REVIEW_DIR / name) for name in SIGNED_FILES]
    for sheet in sheets:
        missing = [i["number"] for i in sheet["items"] if not i["review_id"]]
        if missing:
            raise SystemExit(f"{sheet['file']}: items without review id: {missing}")
        undecided = [i["number"] for i in sheet["items"] if i["decision"] == "undecided"]
        if undecided:
            raise SystemExit(f"{sheet['file']}: items without a decision: {undecided}")

    log = ReviewLog.load(RECORDS_PATH)
    added = 0
    for sheet in sheets:
        for item in sheet["items"]:
            record = decision_to_record(sheet, item)
            latest = log.latest(record.entry_id)
            if latest is not None and (
                latest.reviewed_value,
                latest.decision,
                latest.review_date,
                latest.notes,
            ) == (record.reviewed_value, record.decision, record.review_date, record.notes):
                continue
            log.record(record)
            added += 1

    status = build_status(sheets)
    if args.check:
        print(f"parsed {len(sheets)} sheets; {added} new decisions would be recorded")
        for entry in status["newly_recorded"]:
            print(f"  {entry['file']}: {entry['approve']} approve, "
                  f"{entry['needs_review']} needs review, {entry['ambiguous']} ambiguous")
        return 0

    log.save()
    write_status_txt(status)
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Recorded {added} decisions in {RECORDS_PATH.relative_to(REPO_ROOT)}")
    print(f"Status record: {STATUS_TXT.relative_to(REPO_ROOT)}")
    print(f"JSON twin:     {STATUS_JSON.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
