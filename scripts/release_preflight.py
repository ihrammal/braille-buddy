"""Read-only release inventory. Pending human acceptance never counts as passed."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.lessons.engine import LessonEngine
from app.lessons.loader import ContentLibrary
from app.standards.registry import StandardRegistry
from scripts.prepare_exam_review import plans


def inspect(root=ROOT):
    library = ContentLibrary(root / "content")
    engine = LessonEngine(library, StandardRegistry(root / "standards"))
    courses = []
    for language in library.index.languages():
        for category in library.categories(language):
            entries = library.lessons(language, category)
            blocked = []
            for entry in entries:
                safety = engine.safety_for(entry.lesson_id)
                if not safety.is_safe:
                    blocked.append(dict(id=entry.lesson_id, reason=safety.reason))
            courses.append(dict(language=language, category=category,
                lessons=len(entries), usable=len(entries) - len(blocked), blocked=blocked))
    policy = json.loads((root / "assets/exam_policy.json").read_text(encoding="utf-8"))
    current_plans = json.loads(json.dumps(plans(root), ensure_ascii=False))
    snapshot_path = root / "source_material/review/exam-blueprints-2026-10-23.json"
    if (root / "source_material/review/exam-blueprints-2026-10-28.json").exists():
        snapshot_path = root / "source_material/review/exam-blueprints-2026-10-28.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8")) if snapshot_path.exists() else {}
    prior = {row["id"]: row for row in snapshot.get("plans", [])}
    exams = []
    for plan in current_plans:
        course = f"{plan['language']}/{plan['category']}"
        available = "unavailable" not in plan
        exams.append(dict(course=course, available=available,
            reason=plan.get("unavailable", ""),
            scope_approved=bool(available and policy.get("approved_courses", {}).get(course) == plan["fingerprint"]),
            review_blueprint_current=bool(prior.get(plan["id"]) == plan)))
    review_files = [dict(file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                    for path in sorted((root / "review_for_iman").glob("*.txt"))]
    bundles = [dict(file=str(path.relative_to(root)), bytes=path.stat().st_size,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest())
               for path in sorted((root / "dist").glob("*.exe"))]
    blockers = []
    if any(course["blocked"] for course in courses):
        blockers.append("Blocked lessons require content approval or an explicitly approved release scope.")
    if any(not exam["scope_approved"] for exam in exams):
        blockers.append("Examination scopes are not all approved and available.")
    if not policy.get("signature_review_approved"):
        blockers.append("Certificate design/signature approval is pending.")
    if any(not exam["review_blueprint_current"] for exam in exams):
        blockers.append("The exam review blueprint differs from the current curriculum.")
    applied_path = root/'source_material/review/october28-applied.json'
    applied = json.loads(applied_path.read_text(encoding='utf-8')) if applied_path.exists() else {}
    recorded = {e['file']:e['sha256'] for e in applied.get('evidence',[])}
    decisions_current = len(applied.get('applied',[])) == 23 and all(
        recorded.get(row['file']) == row['sha256'] for row in review_files
        if row['file'].startswith(('01-','02-','03-','04-')))
    if not decisions_current:
        blockers.append("Review sheets 01–04 require application of instructor decisions.")
    blockers.extend([
        "Actual NVDA/Braille Emotion acceptance results have not been signed off.",
        "Clean-machine installation, upgrade and learner-data preservation require acceptance.",
        "Arabic reference publication metadata remains incomplete; reviewed entries remain provisional.",
        "Publication remains on hold until explicit authorization.",
    ])
    return dict(publish_ready=False, courses=courses, exams=exams,
        review_files=review_files, installer_files=bundles, blockers=blockers,
        note="Inventory only. Installer hashes do not prove runtime, device or installation acceptance.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true", help="Exit 2 while release blockers remain")
    args = parser.parse_args()
    report = inspect()
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 2 if args.check and not report["publish_ready"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
