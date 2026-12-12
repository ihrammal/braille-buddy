"""The Help screen: how to use the application.

The text is read from ``content/help/<language>.json`` rather than written here,
so a translator edits a file instead of a Python module and the prose is
versioned with the rest of the content.

The screen is a real navigable screen rather than a dialog because a help topic
the learner wants to come back to should not interrupt what they were doing.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for
from app.lessons.help_content import HelpDocument, HelpLibrary, get_help_library
from app.ui.screens.base import Screen

__all__ = ["HelpScreen"]

#: The list entry that shows the keyboard shortcut table.
SHORTCUTS_TOPIC = "__shortcuts__"


class HelpScreen(Screen):
    """Shows the help topics and the keyboard shortcuts for the interface."""

    screen_id = "help"

    def __init__(self, context, parent: QWidget | None = None) -> None:
        super().__init__(context, parent)
        self._library: HelpLibrary = get_help_library()
        self._document: HelpDocument | None = None
        self.build()

    def title(self) -> str:
        return self.tr("nav.help")

    # ------------------------------------------------------------------ layout
    def build(self) -> None:
        layout = self.layout()

        # Contents on one side, the topic text on the other: arrows move
        # through the topics and show each one beside the list.  Enter opens
        # the topic as a web page in the learner's browser, where the contents
        # are real links and a screen reader reads headings and links as usual.
        body = QHBoxLayout()
        contents = QVBoxLayout()
        contents_label = QLabel(self.tr("help.contents"), self)
        self._topics = QListWidget(self)
        self._topics.setObjectName("helpTopics")
        contents_label.setBuddy(self._topics)
        accessible_label_for(self._topics, self.tr("help.contents"), self.tr("help.contentsHint"))
        self._topics.currentRowChanged.connect(lambda _row: self._show_topic())
        self._topics.itemActivated.connect(lambda _item: self.open_in_browser())
        contents.addWidget(contents_label)
        contents.addWidget(self._topics, 1)

        self._shortcuts_button = QPushButton(self.tr("help.shortcuts"), self)
        self._shortcuts_button.setObjectName("helpShortcutsButton")
        self._shortcuts_button.clicked.connect(self.show_shortcuts)
        contents.addWidget(self._shortcuts_button)

        self._browser_button = QPushButton(self.tr("help.openInBrowser"), self)
        self._browser_button.setObjectName("helpOpenInBrowserButton")
        self._browser_button.setAccessibleName(self.tr("help.openInBrowser"))
        self._browser_button.setAccessibleDescription(self.tr("help.openInBrowserHint"))
        self._browser_button.clicked.connect(lambda: self.open_in_browser())
        contents.addWidget(self._browser_button)
        body.addLayout(contents, 1)

        self._browser = QTextBrowser(self)
        self._browser.setObjectName("helpBrowser")
        self._browser.setOpenExternalLinks(True)
        self._browser.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        accessible_label_for(self._browser, self.tr("nav.help"))
        back = QShortcut(QKeySequence("Escape"), self._browser)
        back.setContext(Qt.ShortcutContext.WidgetShortcut)
        back.activated.connect(lambda: self._topics.setFocus(Qt.FocusReason.ShortcutFocusReason))
        body.addWidget(self._browser, 3)
        layout.addLayout(body, 1)

        self._notice = QLabel(self)
        self._notice.setObjectName("helpNotice")
        self._notice.setWordWrap(True)
        self._notice.setFrameShape(QFrame.Shape.StyledPanel)
        layout.addWidget(self._notice)

    def became_active(self) -> None:
        self._reload()

    def retranslate(self) -> None:
        self._reload()

    # ---------------------------------------------------------------- loading
    def _reload(self) -> None:
        """Load the help for the current language and show the first topic."""
        self._document = self._load_document()
        if self._document is None:
            self._topics.clear()
            self._browser.setPlainText(self.tr("error.missingHelp"))
            accessible_label_for(self._browser, self.tr("error.missingHelp"))
            self._set_notice("", hidden=True)
            return

        current = self._current_topic()
        self._topics.blockSignals(True)
        self._topics.clear()
        for section in self._document.sections:
            item = QListWidgetItem(section.heading)
            item.setData(Qt.ItemDataRole.UserRole, section.id)
            self._topics.addItem(item)
        # A screen reader already says "3 of 14", so no number is added.
        shortcuts = QListWidgetItem(self.tr("help.shortcuts"))
        shortcuts.setData(Qt.ItemDataRole.UserRole, SHORTCUTS_TOPIC)
        self._topics.addItem(shortcuts)
        row = self._row_of(current)
        self._topics.setCurrentRow(row if row >= 0 else 0)
        self._topics.blockSignals(False)

        self._show_topic()
        if self._document.fallback_from:
            self._set_notice(self.tr("help.fallbackLanguage", shown=self._document.language), hidden=False)
        else:
            self._set_notice("", hidden=True)

    def _load_document(self) -> HelpDocument | None:
        """The help for the interface language, then the learning language.

        The interface language comes first because the learner is reading the
        help in it.  A learner who reads print Braille but not the interface
        language still gets the help in whichever language they can read.
        """
        for language in (self._interface_language(), self.context.language):
            document = self._library.load(language)
            if document is not None:
                return document
        return None

    def _interface_language(self) -> str:
        from app.config.i18n import get_translator

        return get_translator().language

    def _current_topic(self) -> str | None:
        item = self._topics.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _row_of(self, topic_id: str | None) -> int:
        for row in range(self._topics.count()):
            if self._topics.item(row).data(Qt.ItemDataRole.UserRole) == topic_id:
                return row
        return -1

    def open_in_browser(self, topic_id: str | None = None) -> Path | None:
        """Open the chosen topic (or the contents) as a web page in the browser.

        Returns the page opened, or None when there is no help to show.
        """
        if self._document is None:
            return None
        from app.config.paths import get_paths
        from app.ui.help_pages import write_help_pages

        folder = get_paths().data_root / "help" / self._document.language
        try:
            pages = write_help_pages(
                self._document, folder, self.tr,
                language=self._document.language,
                rtl=self._document.language == "ar",
            )
        except OSError:
            self.say(self.tr("error.missingHelp"), visible=True)
            return None
        wanted = topic_id or self._current_topic() or "__contents__"
        page = pages.get(wanted, pages["__contents__"])
        item = self._topics.item(self._row_of(wanted)) if self._row_of(wanted) >= 0 else None
        title = item.text() if item is not None else self.tr("help.contents")
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))
        self.say(self.tr("help.opening", topic=title), visible=True)
        return page

    def _read_topic(self) -> None:
        """Enter on a topic: move to its text so it can be read line by line."""
        self._browser.setFocus(Qt.FocusReason.OtherFocusReason)

    def show_topic(self, topic_id: str) -> None:
        """Select *topic_id* and put focus on its text."""
        row = self._row_of(topic_id)
        if row >= 0:
            self._topics.setCurrentRow(row)
            self._show_topic()
            self._read_topic()

    def _show_topic(self) -> None:
        section_id = self._current_topic()
        if section_id == SHORTCUTS_TOPIC:
            self._render_shortcuts()
            return
        section = self._document.section(section_id) if self._document and section_id else None
        if section is None:
            self._browser.setPlainText(self.tr("error.missingHelp"))
            return
        self._browser.setHtml(_topic_html(section.heading, section.paragraphs))
        self._browser.setAccessibleName(section.heading)

    def show_shortcuts(self) -> None:
        """Select the shortcut table and move to it."""
        row = self._row_of(SHORTCUTS_TOPIC)
        if row >= 0:
            self._topics.setCurrentRow(row)
        self._render_shortcuts()
        self._read_topic()

    def _render_shortcuts(self) -> None:
        """The shortcut table under group headings, or a note when there is none."""
        if not self._document or not self._document.shortcuts:
            self._browser.setPlainText(self.tr("help.noShortcuts"))
            accessible_label_for(self._browser, self.tr("help.shortcuts"))
            return
        import html

        heading = self.tr("help.shortcuts")
        parts = [f"<h1>{html.escape(heading)}</h1>"]
        group = None
        for shortcut in self._document.shortcuts:
            if shortcut.group != group:
                if group is not None:
                    parts.append("</ul>")
                group = shortcut.group
                if group:
                    parts.append(f"<h2>{html.escape(group)}</h2>")
                parts.append("<ul>")
            parts.append(
                f"<li>{html.escape(shortcut.keys)}: {html.escape(shortcut.action)}</li>"
            )
        parts.append("</ul>")
        self._browser.setHtml("".join(parts))
        self._browser.setAccessibleName(heading)

    def _set_notice(self, text: str, *, hidden: bool) -> None:
        self._notice.setText("" if hidden else text)
        self._notice.setVisible(not hidden)
        accessible_label_for(self._notice, text or self.tr("help.notice"))


def _topic_html(heading: str, paragraphs) -> str:
    """A topic as a heading and paragraphs; web and email addresses become links.

    Real headings let a screen reader jump with H, and links open in the
    browser with Enter.
    """
    import html
    import re

    def linked(text: str) -> str:
        escaped = html.escape(text)
        escaped = re.sub(
            r"(https?://[^\s<]+[^\s<.,;:)])",
            lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>',
            escaped,
        )
        return re.sub(
            r"\b([\w.+-]+@[\w-]+\.[\w.]+[\w])\b",
            lambda m: f'<a href="mailto:{m.group(1)}">{m.group(1)}</a>',
            escaped,
        )

    body = "".join(f"<p>{linked(paragraph)}</p>" for paragraph in paragraphs)
    return f"<h1>{html.escape(heading)}</h1>{body}"
