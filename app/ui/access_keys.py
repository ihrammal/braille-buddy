"""Access letters (mnemonics) for the menu bar, in English and Arabic.

TextBridge and Accessible Media Transcriber give every menu and every menu item
a letter: Alt+F opens File, and inside an open menu one letter press runs an
item. A screen reader reads the letter with the name ("File, F"), so a learner
can move through the menus without arrowing through every item.

The letters are chosen from the translated text when the menu is built and
again whenever the interface language changes, so they always belong to the
words on screen and never repeat inside one menu.
"""
from __future__ import annotations

from collections.abc import Iterable

#: Top-level letters that would clash with Alt shortcuts the program already
#: has (Alt+S opens Settings). On an Arabic keyboard the S key types "س".
RESERVED_TOP_LEVEL = frozenset({"s", "س"})

_ARABIC_ARTICLE = "ال"

#: Letters that need Shift on an Arabic keyboard, or end words only: used last.
_HARD_LETTERS = frozenset("إأآؤئءةى")


def _word_starts(text: str) -> list[int]:
    """Positions of the first letter of each word, skipping the Arabic article."""
    starts: list[int] = []
    at_start = True
    for index, char in enumerate(text):
        if char.isalpha():
            if at_start:
                if text.startswith(_ARABIC_ARTICLE, index) and index + 2 < len(text) and text[index + 2].isalpha():
                    starts.append(index + 2)
                starts.append(index)
            at_start = False
        else:
            at_start = True
    return starts


def _candidates(text: str) -> list[int]:
    """Letter positions in order of preference: word starts, other letters, hard letters."""
    ordered = _word_starts(text) + [i for i, c in enumerate(text) if c.isalpha()]
    easy = [i for i in ordered if text[i] not in _HARD_LETTERS]
    return easy + [i for i in ordered if text[i] in _HARD_LETTERS]


def _assign(actions, reserved: Iterable[str] = ()) -> None:
    """Letters for a group of actions; the ones with the fewest free letters choose first."""
    items = [a for a in actions if not a.isSeparator() and a.text()]
    blocked = {letter.lower() for letter in reserved}

    def choices(action) -> int:
        text = plain(action.text())
        return len({text[i].lower() for i in _candidates(text)} - blocked)

    used: set[str] = set()
    for action in sorted(items, key=choices):  # sorted() is stable: menu order breaks ties
        action.setText(with_access_letter(action.text(), used, reserved))
    for action in items:
        if action.menu() is not None:
            assign_menu(action.menu())


def plain(text: str) -> str:
    """The text without access letters ("&&" stays a literal ampersand)."""
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&&")


def with_access_letter(text: str, used: set[str], reserved: Iterable[str] = ()) -> str:
    """Return *text* with an "&" before a letter not yet in *used*.

    Preference: the first letter of a word, then any other letter. *used* is
    updated. When every letter is taken the text is returned without one.
    """
    text = plain(text)
    blocked = {letter.lower() for letter in reserved}
    for index in _candidates(text):
        letter = text[index].lower()
        if letter in used or letter in blocked:
            continue
        used.add(letter)
        return text[:index] + "&" + text[index:]
    return text


def assign_menu_bar(menu_bar) -> None:
    """Give every menu of *menu_bar*, and every item in each menu, a letter."""
    _assign(menu_bar.actions(), RESERVED_TOP_LEVEL)


def assign_menu(menu) -> None:
    """Letters for the items of one menu, and of its submenus."""
    _assign(menu.actions())
