"""Tests for the shipped interface translations.

The locale files are the only place a learner-facing string lives, so they are
worth testing like any other content.  ``collect_locale_keys.py`` finds the keys
the code asks for; these tests make sure the files answer all of them.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.config.i18n import RTL_LANGUAGES, Translator, available_languages, is_rtl

PLACESHOLDER = re.compile(r"\{(\w+)\}")


@pytest.fixture(scope="module")
def locales(repo_root: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for path in sorted((repo_root / "locales").glob("*.json")):
        with path.open(encoding="utf-8") as handle:
            out[path.stem] = json.load(handle)
    return out


@pytest.fixture(scope="module")
def code_keys(repo_root: Path) -> set[str]:
    """Every translation key the running code asks for."""
    script = repo_root / "scripts" / "collect_locale_keys.py"
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        cwd=repo_root,
        check=True,
    )
    return set(json.loads(result.stdout))


class TestLocaleFiles:
    def test_both_languages_ship(self, locales: dict[str, dict[str, str]]) -> None:
        assert set(locales) == {"en", "ar"}

    def test_every_key_has_a_value(self, locales: dict[str, dict[str, str]]) -> None:
        for code, strings in locales.items():
            empty = [key for key, value in strings.items() if not str(value).strip()]
            assert not empty, f"{code} has empty values: {empty}"

    def test_english_is_the_fallback_language(self, locales: dict[str, dict[str, str]]) -> None:
        assert "__language__" in locales["en"]

    def test_the_language_code_is_not_the_display_name(self, locales: dict[str, dict[str, str]]) -> None:
        # is_rtl and the language picker work off this, so it has to be the code.
        assert locales["ar"]["__language__"] == "ar"
        assert locales["en"]["__language__"] == "en"

    def test_the_two_locales_define_the_same_keys(self, locales: dict[str, dict[str, str]]) -> None:
        assert set(locales["en"]) == set(locales["ar"])

    def test_placeholders_agree_across_locales(self, locales: dict[str, dict[str, str]]) -> None:
        for key in locales["en"]:
            english = set(PLACESHOLDER.findall(locales["en"][key]))
            arabic = set(PLACESHOLDER.findall(locales["ar"][key]))
            assert english == arabic, f"{key}: {sorted(english)} vs {sorted(arabic)}"


class TestCodeKeysAreTranslated:
    def test_every_key_the_code_uses_exists(self, locales: dict[str, dict[str, str]], code_keys: set[str]) -> None:
        missing = sorted(code_keys - set(locales["en"]))
        assert not missing, f"keys used in code but absent from locales/en.json: {missing}"

    def test_the_arabic_locale_answers_every_code_key(
        self, locales: dict[str, dict[str, str]], code_keys: set[str]
    ) -> None:
        missing = sorted(code_keys - set(locales["ar"]))
        assert not missing, missing

    def test_no_key_is_left_as_the_bare_key(self, locales: dict[str, dict[str, str]]) -> None:
        # A value equal to its own key means someone pasted the key by mistake.
        for code, strings in locales.items():
            for key, value in strings.items():
                assert value != key, f"{code}: {key}"

    def test_the_audit_script_is_happy(self, repo_root: Path) -> None:
        """The audit is run by hand, so it is run here too.

        ``scripts/audit_message_keys.py`` sees the keys that the collector
        cannot: those passed to ``tr`` or assigned to a ``*_key`` name rather
        than written in a ``tr("...")`` call.  A failure here means a key was
        used without being translated, in whichever of the two ways it was
        written.
        """
        result = subprocess.run(
            [sys.executable, str(repo_root / "scripts" / "audit_message_keys.py")],
            capture_output=True,
            text=True,
            cwd=repo_root,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    def test_the_audit_script_ignores_log_channels(self, repo_root: Path) -> None:
        """A logger name is not a message key.

        ``progress.tracker`` is both a log channel and a key namespace, so a
        scan that treats every dotted string as a key reports it as missing and
        makes the audit's output something to skim past.
        """
        sys.path.insert(0, str(repo_root / "scripts"))
        try:
            import audit_message_keys
        finally:
            sys.path.remove(str(repo_root / "scripts"))

        channels = audit_message_keys.log_channels(repo_root / "app")
        assert "progress.tracker" in channels
        assert audit_message_keys.used_keys(repo_root / "app").isdisjoint(channels)


class TestTranslator:
    def test_a_missing_key_degrades_to_a_visible_marker(self, repo_root: Path) -> None:
        translator = Translator.load(repo_root / "locales" / "en.json")
        assert translator.tr("no.such.key") == "[no.such.key]"

    def test_placeholders_are_filled(self, repo_root: Path) -> None:
        translator = Translator.load(repo_root / "locales" / "en.json")
        assert "{expected}" not in translator.tr("feedback.identifyResult", expected="a")

    def test_a_missing_placeholder_does_not_raise(self, repo_root: Path) -> None:
        translator = Translator.load(repo_root / "locales" / "en.json")
        # The wrong argument name must still produce a string, not an exception.
        assert isinstance(translator.tr("feedback.identifyResult", wrong="a"), str)

    def test_arabic_is_marked_right_to_left(self, repo_root: Path) -> None:
        translator = Translator.load(repo_root / "locales" / "ar.json")
        assert translator.is_rtl
        assert "ar" in RTL_LANGUAGES

    def test_english_is_not_right_to_left(self, repo_root: Path) -> None:
        assert not Translator.load(repo_root / "locales" / "en.json").is_rtl

    def test_is_rtl_ignores_the_region(self) -> None:
        assert is_rtl("ar-EG")
        assert not is_rtl("en-GB")

    def test_available_languages_lists_the_files(self, repo_root: Path) -> None:
        assert available_languages(repo_root / "locales") == ["ar", "en"]
