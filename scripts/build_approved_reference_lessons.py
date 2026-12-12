"""Build isolated writing lessons from individually reviewed reference cells."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.review_decisions import ReviewLog


def build(root=ROOT):
    log = ReviewLog.load(root / "source_material/review/review_records.json")
    written = []
    for table, prefix, start, title, intro in (
        ("math", "ar-math", 10, "رموز الرياضيات المنفردة",
         "نتعلم الرمز منفردًا بخلاياه المعتمدة؛ أمثلة المعادلات الكاملة تراجع مستقلة."),
        ("grade2", "ar-g2", 10, "اختصارات منفردة",
         "نتعلم خلايا الاختصار المعروض منفردًا. لا نطبّق في هذا الدرس قواعد الاختصار داخل الكلمات أو الجمل."),
        ("science", "ar-sci", 10, "رموز العناصر الكيميائية",
         "نتعلم رمز كل عنصر منفردًا، بما فيه خلية التمييز في بدايته. الصيغ الكيميائية والأيونات تحتاج دروسًا مستقلة."),
    ):
        data = json.loads((root / f"standards/arabic_2002/{table}.json").read_text(encoding="utf-8"))
        rows = []
        for row in data["symbols"]:
            if not row["id"].startswith(("arabic-contractions-review-", "arabic-chemical-elements-review-", "arabic-math-review-002-", "mada-reference-", "arabic-word-reference-")):
                continue
            decisions = [r for r in log.entries.get(row["id"], []) if r.standard == "arabic_2002"]
            if not decisions or decisions[-1].decision != "APPROVE" or json.loads(decisions[-1].reviewed_value) != row["cells"]:
                raise ValueError(f"Missing matching approval: {row['id']}")
            rows.append(row)
        # Retain established groups so additional approvals do not move targets
        # between lessons or change their progress keys.
        by_id = {row["id"]: row for row in rows}
        groups, assigned = [], set()
        for path in sorted((root / f"content/ar/{table}").glob("*_reviewed_symbols_*.json")):
            old = json.loads(path.read_text(encoding="utf-8"))
            ids = [e["reference_entry_id"] for e in old["exercises"]]
            if any(entry_id not in by_id or entry_id in assigned for entry_id in ids):
                raise ValueError(f"Existing lesson has missing or duplicate mappings: {path}")
            groups.append([by_id[entry_id] for entry_id in ids])
            assigned.update(ids)
        # Context lessons may already teach newly approved rows. Keep their IDs.
        for path in (root / f"content/ar/{table}").glob('*.json'):
            if '_reviewed_symbols_' not in path.name:
                other = json.loads(path.read_text(encoding='utf-8'))
                assigned.update(e.get('reference_entry_id') for e in other.get('exercises', []))
        remaining = [row for row in rows if row["id"] not in assigned]
        groups.extend(remaining[offset:offset + 8] for offset in range(0, len(remaining), 8))
        previous = None
        for number, group in enumerate(groups, 1):
            lesson_id = f"{prefix}-{start + number - 1:02}"
            sections, exercises = [], []
            for n, row in enumerate(group, 1):
                dots = " ثم ".join("-".join(map(str, c)) if c else "خلية فارغة" for c in row["cells"])
                sections.append(dict(kind="explanation", title=row["name"],
                    body=f"{row['name']}: {dots}. اقرأ الخلايا من اليسار إلى اليمين. "
                         f"المصدر: {row['sources'][0]['source_location'].replace('PDF', 'الملف')}"))
                if row['id'].startswith('mada-reference-'):
                    sections[-1]['body'] = (
                        f"{row['name']}: {dots}. اقرأ الخليتين من اليسار إلى اليمين. "
                        "المصدر: مركز مدى، بوابة برايل العربي الموحد، مرجع الرياضيات، الأشكال الهندسية. "
                        "هذا رمز تكميلي من نظام مدى؛ لم نعثر على رمز مستقل لمتوازي الأضلاع في جدول الأشكال الهندسية بمرجع 2002. "
                        "لا تخلط بينه وبين متوازي المستطيلات."
                    )
                exercises.append(dict(id=f"{lesson_id}-write-{n}", type="write",
                    symbol=row["symbol"], solution=row["cells"],
                    reference_entry_id=row["id"],
                    question=f"اكتب خلايا الرمز المنفرد: {row['name']}.",
                    audio_text=f"اكتب خلايا الرمز المنفرد: {row['name']}.",
                    explanation=f"{row['name']}: {dots}."))
            lesson = dict(id=lesson_id, language="ar", category=table, level=table,
                order=start + number - 1, standard="arabic_2002", title=f"{title} — {number}",
                objective="التعرف على الرموز المعروضة وكتابة جميع خلاياها بالترتيب الصحيح.",
                introduction=intro, difficulty=3, estimated_minutes=12,
                curriculum_class="draft_mapping_dependent", release_class="development",
                prerequisites=[previous] if previous else ["ar-g1-05"],
                symbols=[r["symbol"] for r in group], sections=sections,
                examples=[], exercises=exercises)
            if any(r['id'].startswith('arabic-word-reference-') for r in group):
                subject = 'الرياضيات' if table == 'math' else 'العلوم'
                lesson['title'] = f"رموز {subject} وأمثلتها من المرجع المعتمد — {number}"
                lesson['introduction'] = "نتدرب على تسلسلات الخلايا كما وردت في نسخة المرجع المعتمدة. أمثلة الصيغ هنا منقولة كاملة من المصدر؛ لا نولد صيغًا جديدة."
            path = root / f"content/ar/{table}/{start + number - 1:02}_reviewed_symbols_{number:02}.json"
            path.write_text(json.dumps(lesson, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            written.append(lesson_id)
            previous = lesson_id
    return written


if __name__ == "__main__":
    print(f"Built {len(build())} isolated-symbol lessons.")
