"""Help lists every window shortcut, in both languages, and nothing else."""

from __future__ import annotations

import json

from PySide6.QtGui import QKeySequence

from tests.test_window import context, window  # noqa: F401 - pytest fixtures

#: Keys described in Help that are not window actions (Qt handles them).
_STANDARD_KEYS = {
    "Tab", "Shift+Tab", "Enter", "Alt", "Escape", "Up / Down arrows",
    "Space", "Backspace", "F D S J K L",
}


def _help_keys(repo_root, language):
    data = json.loads((repo_root / f"content/help/{language}.json").read_text(encoding="utf-8-sig"))
    return {item["keys"] for item in data["shortcuts"]}


def test_help_shortcut_table_matches_the_window(window, repo_root):  # noqa: F811
    actual = set()
    for action in window.findChildren(type(window._menu_exit)):
        sequence = action.shortcut()
        if not sequence.isEmpty():
            actual.add(sequence.toString(QKeySequence.SequenceFormat.PortableText))
    assert "Ctrl+F12" in actual
    for language in ("en", "ar"):
        described = _help_keys(repo_root, language) - _STANDARD_KEYS
        assert described == actual, (language, described ^ actual)


def test_help_sections_match_in_both_languages(repo_root):
    sections = {}
    for language in ("en", "ar"):
        data = json.loads((repo_root / f"content/help/{language}.json").read_text(encoding="utf-8-sig"))
        sections[language] = [s["id"] for s in data["sections"]]
        assert "BrailleBuddy" in data["title"]
    assert sections["en"] == sections["ar"]
    assert {"trial-and-license", "exams-and-certificates"} <= set(sections["en"])
