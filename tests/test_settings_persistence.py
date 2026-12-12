"""Choice settings must survive a save and a restart."""

from __future__ import annotations

from app.settings.settings import SettingsManager


def test_choice_settings_round_trip(repositories) -> None:
    repo = repositories["settings"]
    manager = SettingsManager(repo)
    manager.set("braille_input_mode", "perkins")
    manager.set("input_separator", "enter")
    manager.set("learning_language", "ar")

    reopened = SettingsManager(repo)  # a fresh manager has no cache, like a restart
    assert reopened.get("braille_input_mode") == "perkins"
    assert reopened.get("input_separator") == "enter"
    assert reopened.get("learning_language") == "ar"


def test_unquoted_legacy_choice_is_still_read(repositories) -> None:
    repo = repositories["settings"]
    repo.set("input_separator", "both", "string")  # stored raw
    repo._db.execute("UPDATE settings SET kind = 'choice' WHERE key = 'input_separator'")
    assert SettingsManager(repo).get("input_separator") == "both"


def test_status_region_name_is_translated() -> None:
    """The live status region is read by screen readers; it must not show a raw key."""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "locales"
    for name in ("en.json", "ar.json"):
        strings = json.loads((root / name).read_text(encoding="utf-8"))
        assert strings.get("status", "").strip(), name
