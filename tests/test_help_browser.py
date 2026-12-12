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


def test_the_contents_page_links_every_topic(window, opened):  # noqa: F811
    from pathlib import Path

    screen = _help(window)
    screen.open_in_browser("__contents__")
    contents = Path(opened[-1])
    assert contents.name == "index.html"
    links = re.findall(r'<a href="([^"]+)">', contents.read_text(encoding="utf-8"))
    assert len(links) == screen._topics.count()
    for link in links:
        page = (contents.parent / link).read_text(encoding="utf-8")
        assert 'href="index.html"' in page  # every page links back to the contents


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
    assert "<table>" in page and screen.tr("help.keys") in page
