"""Before/after check for installing or upgrading BrailleBuddy.

Run it once before the upgrade and once after; the second run compares and
says, in plain English and Arabic, whether settings, lesson progress, exam
results, issued certificates and the licence/trial record survived.

    py -3.14 scripts/install_check.py snapshot before.json
    (install the new version, open it once, close it)
    py -3.14 scripts/install_check.py compare before.json after.json

``snapshot`` reads the learner data folder (``%LOCALAPPDATA%\\BrailleBuddy``
for the installed program, or ``--data-dir``) without changing anything: the
database is opened read-only.  The snapshot holds row counts, settings and the
certificate and exam rows, plus a SHA256 of every file, and no learner name is
printed to the screen.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

DATABASE_NAME = "braillebuddy.sqlite3"
#: Rows that must come through an upgrade unchanged.
KEEP_EXACTLY = ("course_certificates", "level_exams", "settings", "lesson_progress", "track_progress")
#: Rows that may only grow (opening the program can add an event or attempt).
MAY_GROW = ("exercise_attempts", "review_items", "app_events", "profiles", "lessons")


def default_data_dir() -> Path:
    override = os.environ.get("BRAILLEBUDDY_DATA_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "BrailleBuddy"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _rows(connection, table: str) -> list[list]:
    try:
        cursor = connection.execute(f'SELECT * FROM "{table}" ORDER BY 1')
    except sqlite3.Error:
        return []
    return [[str(value) for value in row] for row in cursor.fetchall()]


def snapshot(data_dir: Path) -> dict:
    result = {"data_dir": str(data_dir), "files": {}, "tables": {}, "license": {}}
    if not data_dir.is_dir():
        result["error"] = "data folder not found"
        return result
    for path in sorted(data_dir.rglob("*")):
        if path.is_file() and path.suffix not in {".log", ".tmp"} and "-journal" not in path.name:
            result["files"][str(path.relative_to(data_dir))] = _sha256(path)
    database = next(iter(sorted(data_dir.rglob(DATABASE_NAME))), None)
    if database is not None:
        uri = database.resolve().as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            names = [row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            for table in names:
                rows = _rows(connection, table)
                result["tables"][table] = {
                    "count": len(rows),
                    "rows": rows if table in KEEP_EXACTLY else [],
                }
    licence = data_dir / "license.json"
    if licence.is_file():
        try:
            data = json.loads(licence.read_text(encoding="utf-8"))
            result["license"] = {
                "trial_started": data.get("trial_started", ""),
                "has_key": bool(data.get("key")),
            }
        except (OSError, ValueError):
            result["license"] = {"error": "unreadable"}
    return result


def compare(before: dict, after: dict) -> list[str]:
    """Problems found, each in English and Arabic; empty means everything kept."""
    problems = []
    for table in KEEP_EXACTLY:
        old = before["tables"].get(table)
        new = after["tables"].get(table)
        if old is None:
            continue
        if new is None:
            problems.append(f"{table}: table missing after upgrade / الجدول مفقود بعد التحديث")
            continue
        missing = [row for row in old["rows"] if row not in new["rows"]]
        if table == "settings":
            # A new version may add settings; existing values must stay.
            old_keys = {row[0]: row for row in old["rows"]}
            new_keys = {row[0]: row for row in new["rows"]}
            missing = [key for key, row in old_keys.items() if new_keys.get(key, [None, None])[1:2] != row[1:2]]
        if missing:
            problems.append(f"{table}: {len(missing)} row(s) lost or changed / "
                            f"{len(missing)} من الصفوف فُقدت أو تغيّرت")
    for table in MAY_GROW:
        old = before["tables"].get(table, {}).get("count", 0)
        new = after["tables"].get(table, {}).get("count", 0)
        if new < old:
            problems.append(f"{table}: {old} rows before, {new} after / عدد الصفوف نقص")
    exports_before = {name for name in before["files"] if name.lower().startswith(("exports", "backups"))}
    lost = [name for name in exports_before if name not in after["files"]]
    if lost:
        problems.append(f"{len(lost)} exported or backup file(s) missing / ملفات تصدير أو نسخ احتياطي مفقودة")
    old_licence, new_licence = before.get("license", {}), after.get("license", {})
    if old_licence.get("trial_started") and old_licence.get("trial_started") != new_licence.get("trial_started"):
        problems.append("trial start date changed (the trial restarted or was lost) / تغيّر تاريخ بدء الفترة التجريبية")
    if old_licence.get("has_key") and not new_licence.get("has_key"):
        problems.append("licence key lost / فُقد مفتاح الترخيص")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot", help="record the current learner data")
    snap.add_argument("output")
    snap.add_argument("--data-dir", type=Path, default=None)
    comp = sub.add_parser("compare", help="compare two snapshots")
    comp.add_argument("before")
    comp.add_argument("after", nargs="?", help="omit to take a fresh snapshot now")
    comp.add_argument("--data-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    data_dir = args.data_dir or default_data_dir()
    if args.command == "snapshot":
        result = snapshot(data_dir)
        Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        counts = {name: info["count"] for name, info in result["tables"].items()}
        print(f"Snapshot of {data_dir} saved to {args.output}")
        print(f"files: {len(result['files'])}; rows: {counts}")
        return 0 if "error" not in result else 1

    before = json.loads(Path(args.before).read_text(encoding="utf-8"))
    after = (json.loads(Path(args.after).read_text(encoding="utf-8"))
             if args.after else snapshot(data_dir))
    problems = compare(before, after)
    if problems:
        print("FAIL - learner data was not fully kept / فشل - لم تُحفظ بيانات المتعلّم كاملة:")
        for problem in problems:
            print("  - " + problem)
        return 1
    print("PASS - settings, progress, exams, certificates and licence were kept / "
          "نجاح - حُفظت الإعدادات والتقدّم والاختبارات والشهادات والترخيص")
    return 0


if __name__ == "__main__":
    sys.exit(main())
