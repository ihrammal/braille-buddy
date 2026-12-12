"""Base class shared by every screen.

A screen owns one area of the window and is told when it becomes active so it
can refresh itself.  Refresh is explicit rather than automatic because the
curriculum, the review queue and the settings can all change while a screen is
hidden, and a screen that only redraws when it is shown can never show stale
data.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

__all__ = ["Screen", "ScreenContext", "learning_language_choices"]


#: Learning tracks, each named in the script its learners read.  Nemeth is the
#: braille code for mathematics used with English braille, so it is named in
#: English.  This is a separate list from the interface languages: Nemeth is
#: something to learn, not a language to show the program in.
LEARNING_LANGUAGES = (("en", "English"), ("ar", "العربية"), ("nemeth", "Nemeth Code (mathematics)"))


def learning_language_choices(registry=None) -> list[tuple[str, str]]:
    """The learning tracks that have a Braille standard installed."""
    from app.config.i18n import get_translator

    known = set(registry.languages()) if registry is not None else None
    translator = get_translator()
    choices = []
    for code, name in LEARNING_LANGUAGES:
        if known is None or code in known:
            # Named in the interface language, so an Arabic window has no English item.
            translated = translator.tr(f"language.{code}")
            choices.append((code, name if translated.startswith("[") else translated))
    return choices


class ScreenContext:
    """The services a screen is allowed to reach.

    Passing one object instead of eight keeps the constructor of every screen
    the same, and makes it obvious when a screen has grown a dependency.
    """

    def __init__(
        self,
        *,
        translator,
        settings,
        lesson_engine,
        tracker,
        review_engine,
        speech,
        registry,
        config,
        exams=None,
        license=None,
    ) -> None:
        self.translator = translator
        self.settings = settings
        self.lesson_engine = lesson_engine
        self.tracker = tracker
        self.review_engine = review_engine
        self.speech = speech
        self.registry = registry
        self.config = config
        self.exams = exams
        #: :class:`~app.licensing.LicenseManager`, or ``None`` for an unlocked
        #: build (the tests, and tools that drive the screens directly).
        self.license = license

    def is_unlocked(self) -> bool:
        """True while the trial runs or a licence is active."""
        return self.license is None or self.license.is_unlocked()

    def tr(self, key: str, /, **fields) -> str:
        """Translate *key* with the installed interface language."""
        return self.translator.tr(key, **fields)

    @property
    def language(self) -> str:
        """The language the learner is studying."""
        return str(self.settings.get("learning_language", "en"))

    @property
    def category(self) -> str:
        """The curriculum level the learner is working through."""
        return str(self.settings.get("learning_category", "grade1"))


class Screen(QWidget):
    """One navigable area of the application."""

    #: Emitted with a screen id when the screen wants the window to navigate.
    navigate = Signal(str)
    #: Emitted with a lesson id when the learner picks a lesson to study.
    open_lesson = Signal(str)
    #: Emitted with a message when something worth announcing has happened.
    announce = Signal(str, bool)
    #: Emitted when the learner changed something the rest of the app must know.
    changed = Signal()
    #: Emitted when the learner presses Escape: go back to the Screens list.
    back = Signal()

    #: Stable id used for navigation and for remembering the last screen.
    screen_id = "screen"

    def __init__(self, context: ScreenContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self.setLayout(QVBoxLayout(self))
        self.layout().setContentsMargins(16, 16, 16, 16)
        self.layout().setSpacing(12)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Enter presses the focused button; Escape goes back to the Screens list.

        Qt only uses Space for that outside dialogs, so a learner pressing
        Enter on Next or Start heard nothing happen.  Text boxes and Braille
        cell boxes handle Enter themselves and never pass it up to here.

        Escape reaches this handler only when the focused control did not use
        it itself (a list that steps back first, an open drop-down), so it
        always means "leave this screen": focus returns to the Screens list,
        the same as closing a window would.  Nothing in progress is lost.
        """
        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            self.back.emit()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = QApplication.focusWidget()
            if isinstance(focused, QPushButton) and focused.isEnabled() and self.isAncestorOf(focused):
                focused.click()
                return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------ helpers
    def tr(self, key: str, /, **fields) -> str:
        """Translate *key* with the installed interface language."""
        return self.context.tr(key, **fields)

    def say(self, message: str, *, visible: bool = False) -> None:
        """Announce *message* to the learner."""
        self.announce.emit(message, visible)

    # ------------------------------------------------------------------ hooks
    def build(self) -> None:
        """Create the widgets.  Called once, after construction."""

    def is_in_progress(self) -> bool:
        """Whether the screen holds work worth confirming before leaving.

        Only a screen with something to lose should raise a confirmation, so
        the answer is false by default and a screen overrides it when it holds
        an unfinished session.
        """
        return False

    def became_active(self) -> None:
        """Called whenever the screen becomes the visible one."""

    def focus_first(self) -> None:
        """Put focus on the first control a learner works with on this screen.

        The first in tab order, which is reading order, not creation order.
        A screen may override this to start somewhere more useful.
        """
        widget = self.nextInFocusChain()
        for _ in range(1000):
            if widget is self:
                return
            if (self.isAncestorOf(widget) and widget.isVisibleTo(self) and widget.isEnabled()
                    and widget.focusPolicy() & Qt.FocusPolicy.TabFocus):
                widget.setFocus(Qt.FocusReason.TabFocusReason)
                return
            widget = widget.nextInFocusChain()

    def retranslate(self) -> None:
        """Rebuild text after the interface language changes."""

    def title(self) -> str:
        """The screen title, already translated."""
        return self.tr("nav.home")
