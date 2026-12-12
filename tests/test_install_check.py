"""The before/after upgrade checker finds lost learner data."""

from __future__ import annotations

import json
import sqlite3
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "scripts"))
import install_check  # noqa: E402


def _make(data_dir, certificates, settings):
    data_dir.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(data_dir / install_check.DATABASE_NAME) as db:
        db.execute("CREATE TABLE IF NOT EXISTS course_certificates (id INTEGER, name TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT, value TEXT)")
        db.execute("DELETE FROM course_certificates")
        db.execute("DELETE FROM settings")
        db.executemany("INSERT INTO course_certificates VALUES (?, ?)", certificates)
        db.executemany("INSERT INTO settings VALUES (?, ?)", settings)
    (data_dir / "license.json").write_text(json.dumps({"trial_started": "2026-11-18"}), encoding="utf-8")


def test_unchanged_data_passes_and_new_settings_are_allowed(tmp_path):
    _make(tmp_path, [(1, "A")], [("ui_language", "ar")])
    before = install_check.snapshot(tmp_path)
    _make(tmp_path, [(1, "A")], [("ui_language", "ar"), ("new_option", "1")])
    assert install_check.compare(before, install_check.snapshot(tmp_path)) == []


def test_lost_certificate_changed_setting_and_reset_trial_fail(tmp_path):
    _make(tmp_path, [(1, "A"), (2, "B")], [("ui_language", "ar")])
    before = install_check.snapshot(tmp_path)
    _make(tmp_path, [(1, "A")], [("ui_language", "en")])
    (tmp_path / "license.json").write_text(json.dumps({"trial_started": "2026-12-01"}), encoding="utf-8")
    problems = install_check.compare(before, install_check.snapshot(tmp_path))
    text = " ".join(problems)
    assert "course_certificates" in text and "settings" in text and "trial" in text
