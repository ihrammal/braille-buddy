"""Trial period, licence keys and what is locked when the trial ends.

The real signing key lives only in the separate key generator, so these tests
sign with a throwaway key pair and pass its public half to ``parse_key``; the
manager is then checked through a patched public key.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from app.licensing import ed25519, keys
from app.licensing.manager import (
    STATE_LICENSED,
    STATE_TRIAL,
    STATE_TRIAL_ENDED,
    TRIAL_DAYS,
    LicenseManager,
)

SECRET = bytes(range(32))
PUBLIC_HEX = ed25519.public_key(SECRET).hex()
DAY0 = dt.date(2026, 11, 18)


class Clock:
    def __init__(self, day=DAY0):
        self.day = day

    def __call__(self):
        return self.day


@pytest.fixture()
def test_public_key(monkeypatch):
    monkeypatch.setattr(keys, "PUBLIC_KEY_HEX", PUBLIC_HEX)
    monkeypatch.setattr(keys.parse_key, "__defaults__", (None, PUBLIC_HEX))
    return PUBLIC_HEX


@pytest.fixture()
def clock():
    return Clock()


@pytest.fixture()
def manager(tmp_path, clock, test_public_key):
    m = LicenseManager(tmp_path, use_registry=False, today=clock)
    m.ensure_trial_started()
    return m


# ------------------------------------------------------------------ key format
def test_ed25519_matches_rfc8032_test_vector_1():
    secret = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    public = ed25519.public_key(secret)
    assert public.hex() == "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    signature = ed25519.sign(secret, b"")
    assert signature.hex().startswith("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    assert ed25519.verify(public, b"", signature)


def test_key_round_trip_with_arabic_name():
    key = keys.make_key(SECRET, "إيمان رمّال", serial=1001, issued=DAY0)
    assert key.startswith("BBDY-")
    info = keys.parse_key(key, public_key_hex=PUBLIC_HEX)
    assert info["name"] == "إيمان رمّال"
    assert info["serial"] == 1001
    assert info["type"] == "lifetime"
    assert info["expires"] is None


def test_key_survives_email_formatting():
    key = keys.make_key(SECRET, "Learner", serial=7, issued=DAY0)
    messy = "  " + key.lower()[:40] + "\r\n  " + key.lower()[40:].replace("-", " - ") + "\n"
    assert keys.parse_key(messy, public_key_hex=PUBLIC_HEX)["name"] == "Learner"


def test_altered_key_is_rejected():
    key = keys.make_key(SECRET, "Learner", serial=7, issued=DAY0)
    position = len(key) // 2
    replacement = "A" if key[position] != "A" else "B"
    altered = key[:position] + replacement + key[position + 1:]
    with pytest.raises(keys.LicenseError) as error:
        keys.parse_key(altered, public_key_hex=PUBLIC_HEX)
    assert error.value.code in {"signature", "format", "version"}


def test_key_from_another_signer_is_rejected():
    key = keys.make_key(bytes(32), "Learner", serial=7, issued=DAY0)
    with pytest.raises(keys.LicenseError) as error:
        keys.parse_key(key, public_key_hex=PUBLIC_HEX)
    assert error.value.code == "signature"


def test_garbage_is_a_format_error():
    with pytest.raises(keys.LicenseError) as error:
        keys.parse_key("hello", public_key_hex=PUBLIC_HEX)
    assert error.value.code == "format"


def test_expiring_key():
    key = keys.make_key(SECRET, "School", keys.TYPE_EXPIRING, expires=DAY0 + dt.timedelta(days=10),
                        serial=3, issued=DAY0)
    assert keys.parse_key(key, today=DAY0, public_key_hex=PUBLIC_HEX)["type"] == "expiring"
    with pytest.raises(keys.LicenseError) as error:
        keys.parse_key(key, today=DAY0 + dt.timedelta(days=11), public_key_hex=PUBLIC_HEX)
    assert error.value.code == "expired"


# ----------------------------------------------------------------------- trial
def test_trial_runs_for_thirty_days(manager, clock):
    assert TRIAL_DAYS == 30
    assert manager.status().state == STATE_TRIAL
    assert manager.status()["days_left"] == 30
    clock.day = DAY0 + dt.timedelta(days=29)
    assert manager.status()["days_left"] == 1
    assert manager.is_unlocked()
    clock.day = DAY0 + dt.timedelta(days=30)
    assert manager.status().state == STATE_TRIAL_ENDED
    assert not manager.is_unlocked()


def test_reopening_does_not_restart_the_trial(manager, clock, tmp_path):
    clock.day = DAY0 + dt.timedelta(days=12)
    manager.ensure_trial_started()
    assert manager.status()["days_left"] == 18


def test_deleting_the_file_does_not_restart_the_trial(manager, clock, tmp_path):
    registry = manager.registry
    manager.path.unlink()
    clock.day = DAY0 + dt.timedelta(days=31)
    again = LicenseManager(tmp_path, use_registry=False, today=clock)
    again.registry = registry
    again.ensure_trial_started()
    assert again.status().state == STATE_TRIAL_ENDED
    assert json.loads(again.path.read_text(encoding="utf-8"))["trial_started"] == DAY0.isoformat()


def test_moving_the_clock_back_ends_the_trial(manager, clock):
    clock.day = DAY0 + dt.timedelta(days=20)
    manager.ensure_trial_started()
    clock.day = DAY0 + dt.timedelta(days=5)
    assert manager.status().state == STATE_TRIAL_ENDED


def test_reminder_once_a_day_in_the_last_week(manager, clock):
    assert not manager.should_remind_today()
    clock.day = DAY0 + dt.timedelta(days=24)
    assert manager.should_remind_today()
    assert not manager.should_remind_today()
    clock.day += dt.timedelta(days=1)
    assert manager.should_remind_today()


# --------------------------------------------------------------------- licence
def test_activation_unlocks_after_the_trial(manager, clock):
    clock.day = DAY0 + dt.timedelta(days=40)
    assert not manager.is_unlocked()
    key = keys.make_key(SECRET, "Learner", serial=1001, issued=DAY0)
    manager.activate(key)
    status = manager.status()
    assert status.state == STATE_LICENSED
    assert status["name"] == "Learner"
    assert manager.is_unlocked()
    manager.deactivate()
    assert manager.status().state == STATE_TRIAL_ENDED


def test_invalid_activation_changes_nothing(manager):
    with pytest.raises(keys.LicenseError):
        manager.activate("BBDY-NOT-A-KEY")
    assert manager.stored_key() == ""
    assert manager.status().state == STATE_TRIAL


def test_corrupt_licence_file_never_crashes(manager):
    manager.path.write_text("{not json", encoding="utf-8")
    assert manager.status().state in {STATE_TRIAL, STATE_TRIAL_ENDED}


def test_purchase_email_draft_is_bilingual():
    assert LicenseManager.purchase_mailto("en").startswith("mailto:iman.rammal@gmail.com?subject=")
    assert "%D8" in LicenseManager.purchase_mailto("ar")


def test_every_licence_string_exists_in_both_languages(repo_root):
    en = json.loads((repo_root / "locales/en.json").read_text(encoding="utf-8-sig"))
    ar = json.loads((repo_root / "locales/ar.json").read_text(encoding="utf-8-sig"))
    en_keys = {k for k in en if k.startswith("license.")}
    ar_keys = {k for k in ar if k.startswith("license.")}
    assert en_keys and en_keys == ar_keys
    for code in ("format", "signature", "version", "expired"):
        assert f"license.error.{code}" in en_keys


def test_key_generator_copy_is_identical(repo_root):
    """The key generator outside the project must share the key format."""
    keygen = repo_root.parent / "BrailleBuddy Key Generator"
    if not keygen.is_dir():
        pytest.skip("key generator folder not present on this machine")
    for name in ("keys.py", "ed25519.py"):
        ours = (repo_root / "app/licensing" / name).read_bytes().replace(b"\r\n", b"\n")
        theirs = (keygen / name).read_bytes().replace(b"\r\n", b"\n")
        assert ours == theirs, f"{name} differs from the key generator copy"


# ------------------------------------------------------------------ the window
from tests.test_window import context  # noqa: E402,F401 - pytest fixture


@pytest.fixture()
def locked_window(qapp, context, tmp_path, clock, test_public_key, monkeypatch):  # noqa: F811
    from app.ui.main_window import MainWindow
    from app.ui.theme import apply_theme

    manager = LicenseManager(tmp_path, use_registry=False, today=clock)
    manager.ensure_trial_started()
    clock.day = DAY0 + dt.timedelta(days=TRIAL_DAYS)
    context.license = manager
    context.settings.set("show_exit_message", False)
    apply_theme(qapp, context.settings)
    shown = []
    monkeypatch.setattr(MainWindow, "show_license", lambda self, reason="": shown.append(reason))
    win = MainWindow(context)
    win.shown_license = shown
    yield win
    win.deleteLater()
    qapp.processEvents()


def _first_lesson(context):  # noqa: F811
    return context.lesson_engine.lessons(context.language, context.category)[0].lesson_id


def test_ended_trial_blocks_lessons_practice_and_exams(locked_window):
    win = locked_window
    lesson_screen = win._screens["lesson"]
    win.open_lesson(_first_lesson(win.context))
    assert win.shown_license == ["license.locked"]
    assert getattr(lesson_screen, "_session", None) is None

    win._screens["practice"].start()
    assert getattr(win._screens["practice"], "_session", None) is None
    win.context.exams = object()  # any service: the licence check comes first
    win._screens["exams"].start()
    assert win._screens["exams"]._run is None
    assert len(win.shown_license) == 3


def test_ended_trial_keeps_progress_reference_and_help_open(locked_window, monkeypatch):
    from app.ui.settings_dialog import SettingsDialog

    win = locked_window
    for screen_id in ("progress", "reference", "help", "exams", "home"):
        win.navigate(screen_id)
        assert win._current_screen().screen_id == screen_id
    opened = []
    monkeypatch.setattr(SettingsDialog, "exec", lambda self: opened.append(self) or 0)
    win.navigate("settings")
    assert len(opened) == 1
    assert win.shown_license == []


def test_window_title_and_home_button_state_the_trial(locked_window):
    win = locked_window
    win._update_title()
    assert "trial ended" in win.windowTitle()
    button = win._screens["home"]._license
    assert "free trial has ended" in button.text()


def test_home_language_switch_does_not_duplicate_controls(locked_window):
    from PySide6.QtWidgets import QPushButton
    from app.config.i18n import set_translator

    home = locked_window._screens["home"]
    before = len([b for b in home.findChildren(QPushButton) if b.parent() is home])
    for code in ("ar", "en"):
        locked_window._install_language(code)
        locked_window.context.settings.set("ui_language", code)
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()
    after = len([b for b in home.findChildren(QPushButton) if b.parent() is home])
    assert after == before
    set_translator("en")


def test_licence_dialog_activates_a_key(qapp, context, tmp_path, clock, test_public_key):  # noqa: F811
    from app.ui.license_dialog import LicenseDialog

    manager = LicenseManager(tmp_path, use_registry=False, today=clock)
    manager.ensure_trial_started()
    context.license = manager
    dialog = LicenseDialog(context)
    dialog.quiet = True
    assert "iman.rammal@gmail.com" in dialog.contact.text()
    dialog.key.setPlainText("not a key")
    assert not dialog.activate()
    assert "not a BrailleBuddy license key" in dialog.status.text()
    dialog.key.setPlainText(keys.make_key(SECRET, "Learner", serial=5, issued=DAY0))
    assert dialog.activate()
    assert "Licensed to Learner" in dialog.status.text()
    assert dialog.key.isEnabled()
    assert dialog.activate_button.isEnabled()
    dialog.deleteLater()


def test_paste_button_and_enter_activate(qapp, context, tmp_path, clock, test_public_key):  # noqa: F811
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    from app.ui.license_dialog import LicenseDialog

    for name in ("Paster", "Typist"):
        manager = LicenseManager(tmp_path / name, use_registry=False, today=clock)
        manager.ensure_trial_started()
        context.license = manager
        dialog = LicenseDialog(context)
        dialog.quiet = True
        assert dialog.paste_button.accessibleName()
        assert dialog.paste_button.accessibleDescription()
        key = keys.make_key(SECRET, name, serial=7, issued=DAY0)
        if name == "Paster":
            QApplication.clipboard().setText("")
            assert not dialog.paste_and_activate()
            QApplication.clipboard().setText("Hello,\nYour license key is: " + key + "\nThank you!")
            assert dialog.paste_and_activate()
        else:
            dialog.key.setPlainText(key)
            QApplication.sendEvent(dialog.key, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                                                         Qt.KeyboardModifier.NoModifier))
        assert "Licensed to " + name in dialog.status.text()
        assert dialog.key.isEnabled()
        assert dialog.paste_button.isEnabled()
        dialog.deleteLater()


def test_key_inside_a_pasted_email_is_found():
    key = keys.make_key(SECRET, "Reader", serial=3, issued=DAY0)
    for text in ("Your key: " + key + ". Keep this email.",
                 "مفتاح الترخيص: " + key + " شكرًا لك"):
        assert keys.parse_key(text, today=DAY0, public_key_hex=PUBLIC_HEX)["name"] == "Reader"
