"""Accessibility helpers.

Screen reader support is the primary channel for a learner using this
application, so announcements are treated as a first-class feature rather than
a nicety.  Every screen change, exercise result and progress change goes
through :class:`Announcer`, which writes to a live region and raises a Qt
accessibility event so a screen reader picks it up.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

__all__ = ["Announcer", "LiveRegion", "accessible_label_for", "announceable", "make_readable"]


class LiveRegion(QLabel):
    """A label that holds the most recent announcement.

    It is shown in the window rather than hidden, because a visually hidden
    widget is not reliably picked up by every screen reader, and a learner who
    does not run one still benefits from seeing the same text.  Callers decide
    the surrounding layout; this class only guarantees that the text is set
    politely, never steals focus, and never truncates the announcement.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("liveRegion")
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        from app.config.i18n import get_translator
        self.setAccessibleName(get_translator().tr("status"))


class Announcer(QObject):
    """Write short messages for a screen reader.

    A message is visible in the status region and delivered through a dedicated
    Qt announcement event without moving keyboard focus.
    """

    #: Emitted after every announcement, so a test can assert on it.
    announced = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._region = LiveRegion(parent)
        self._region.setVisible(False)
        self.enabled = True
        self._last = ""
        self._visible = False

    @property
    def region(self) -> LiveRegion:
        """The widget holding the latest message."""
        return self._region

    @property
    def last_message(self) -> str:
        """The most recent message, useful for tests and for repeating it."""
        return self._last

    @property
    def message_visible(self) -> bool:
        """Whether the last message was asked to be shown on screen.

        Tracked separately from the region's own visibility because a child
        widget reports itself hidden whenever its parent has not been shown,
        which would make this untestable and misleading.
        """
        return self._visible

    def announce(self, message: str, *, visible: bool = False) -> None:
        """Announce *message*.

        Args:
            message: The text to speak.  An empty string clears the region.
            visible: Retained for callers; all messages remain visible so screen
                readers and sighted learners can inspect the same status.
        """
        text = " ".join(str(message).split())
        self._last = text
        self._visible = bool(text)
        self._region.setVisible(self._visible)
        self._region.setText(text)
        self._region.setAccessibleDescription("")
        if not text:
            return
        event = QAccessibleAnnouncementEvent(self._region, text)
        event.setPoliteness(QAccessible.AnnouncementPoliteness.Polite)
        if self.enabled:
            QAccessible.updateAccessibility(event)
        self.announced.emit(text)

    def repeat(self) -> None:
        """Announce the last message again, for a repeat request."""
        if self._last:
            self.announce(self._last)

    def clear(self) -> None:
        """Empty the live region."""
        self.announce("")


def accessible_label_for(widget: QWidget, name: str, description: str = "") -> QWidget:
    """Attach an accessible name and description to *widget* and return it.

    Qt derives an accessible name from a widget's text, which is wrong for a
    button whose visible text is an icon or for a cell that shows dots.  Setting
    the properties explicitly is what makes the screen reader say something
    useful.
    """
    widget.setAccessibleName(name)
    if description:
        widget.setAccessibleDescription(description)
    return widget


def announceable(text: str, fallback: str = "") -> str:
    """Return *text*, or *fallback* when *text* carries no information.

    Braille cells are made of dots, and a control whose label is a bare cell can
    read as nothing at all; callers pass a spoken description as the fallback.
    """
    cleaned = " ".join(str(text or "").split())
    return cleaned or fallback


def make_readable(label: QLabel) -> QLabel:
    """Let Tab stop on *label*, so a screen reader reads its text.

    A plain label is skipped by Tab, so lesson text or a question shown in one
    is never spoken to a learner who moves with Tab: they hear the buttons and
    nothing of what the buttons are about.  Taking focus and allowing keyboard
    selection makes the label a read-only text a screen reader announces.
    """
    label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByKeyboard | Qt.TextInteractionFlag.TextSelectableByMouse
    )
    # After the flags: setting them resets the focus policy to click-only,
    # which takes the label back out of the Tab order.
    label.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    return label
