"""Enter on a Help topic opens it as a web page whose contents are links."""

from __future__ import annotations

import re

import pytest

from tests.test_window import context, window  # noqa: F401 - pytest fixtures

pytestmark = [pytest.mark.ui]


@pytest.fixture()
def opened(monkeypatch, tmp_path):
    from PySide6.QtGui import QDesktopServices

    from app.config import paths

    monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path))
    paths.reset_paths_cache()
    urls: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: urls.append(url.toLocalFile()) or True))
    yield urls
    paths.reset_paths_cache()


def _help(window):  # noqa: F811
    window.navigate("help")
    return window._screens["help"]


def test_enter_on_a_topic_opens_its_web_page(window, opened):  # noqa: F811
    screen = _help(window)
    screen._topics.setCurrentRow(1)
    item = screen._topics.currentItem()
    screen._topics.itemActivated.emit(item)
    assert len(opened) == 1
    page = opened[0]
    text = open(page, encoding="utf-8").read()
    assert f"<h1>{item.text()}</h1>" in text.replace("&#x27;", "'")
    assert window.announcer.last_message == screen.tr("help.opening", topic=item.text())


def test_pages_are_laid_out_like_textbridge_help(window, opened):  # noqa: F811
    from pathlib import Path

    screen = _help(window)
    screen.open_in_browser("__contents__")
    contents = Path(opened[-1])
    assert contents.name == "index.html"
    text = contents.read_text(encoding="utf-8")
    assert '<a class="skip" href="#main">' in text
    assert 'href="../ar/index.html"' in text, "a link to the same page in Arabic"
    links = set(re.findall(r'<a href="([^"/#]+\.html)"', text)) - {"index.html"}
    assert len(links) == screen._topics.count()
    for link in links:
        page = (contents.parent / link).read_text(encoding="utf-8")
        assert 'href="index.html"' in page  # every page lists the topics
        assert (contents.parent.parent / "ar" / link).exists(), link


def test_help_menu_items_open_their_pages(window, opened):  # noqa: F811
    window._show_shortcuts()
    assert opened[-1].endswith("shortcuts.html")
    window._show_help_topic("about-contact")
    assert opened[-1].endswith("about-contact.html")
    window.open_help_page("__contents__")
    assert opened[-1].endswith("index.html")


def test_help_menu_falls_back_to_the_help_screen(window, monkeypatch):  # noqa: F811
    from PySide6.QtGui import QDesktopServices

    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: False))
    window._show_shortcuts()
    assert window._current_screen() is window._screens["help"]


def test_contact_page_has_working_links(window, opened):  # noqa: F811
    from pathlib import Path

    screen = _help(window)
    screen.open_in_browser("about-contact")
    page = Path(opened[-1]).read_text(encoding="utf-8")
    assert 'href="mailto:iman.rammal@gmail.com"' in page
    assert 'href="https://github.com/ihrammal/braille-buddy"' in page


def test_arabic_pages_read_right_to_left(window, opened):  # noqa: F811
    from pathlib import Path

    window.context.settings.set("ui_language", "ar")
    window._install_language("ar")
    screen = _help(window)
    screen.open_in_browser("__shortcuts__")
    page = Path(opened[-1]).read_text(encoding="utf-8")
    assert '<html lang="ar" dir="rtl">' in page
    assert "<table>" in page and "<kbd>" in page and screen.tr("help.keys") in page
