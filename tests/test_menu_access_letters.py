"""Every menu and menu item has its own access letter, in English and Arabic (as in TextBridge)."""
import re

import pytest

from app.ui.access_keys import plain, with_access_letter
from tests.test_window import context, window  # noqa: F401  (fixtures)


def _letter(text):
    match = re.search(r"&([^&])", text)
    return match.group(1).lower() if match else None


def _check(actions, where):
    letters = []
    for action in actions:
        if action.isSeparator() or not action.text():
            continue
        letter = _letter(action.text())
        assert letter, (where, action.text())
        assert letter not in "إأآؤئءةى", (where, action.text())
        letters.append(letter)
        if action.menu() is not None:
            _check(action.menu().actions(), plain(action.text()))
    assert len(letters) == len(set(letters)), (where, letters)


@pytest.mark.parametrize("language", ["en", "ar"])
def test_every_menu_and_item_has_its_own_letter(window, language):
    window._install_language(language)
    window._fill_level_menu()
    bar = window.menuBar()
    _check(bar.actions(), "menu bar")
    top = [_letter(a.text()) for a in bar.actions()]
    assert "s" not in top and "س" not in top  # Alt+S already opens Settings


@pytest.mark.parametrize("language", ["en", "ar"])
def test_screen_list_and_menu_bar_have_different_names(window, language):
    window._install_language(language)
    assert window._nav.accessibleName() == window.context.tr("nav.screens")
    assert window.menuBar().accessibleName() == window.context.tr("nav.menuBar")
    assert window._nav.accessibleName() != window.menuBar().accessibleName()


def test_literal_ampersand_is_kept_and_letters_skip_used_ones():
    used = {"h"}
    assert with_access_letter("Help", used) == "H&elp"
    assert plain("Salt && pepper") == "Salt && pepper"
