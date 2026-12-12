"""The home screen: choose a language, then a category, then a lesson.

The path is three plain steps a screen reader can follow in order:

1. the learning language (a combo box),
2. the Categories list - each category says how many of its lessons are done,
3. the Lessons list of the chosen category - each lesson says its status.

Enter on a category moves straight to its lessons; Backspace or Escape in the
lessons goes back to the categories.  The lessons of one category are never
mixed with another's.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for
from app.ui.screens.base import Screen

__all__ = ["HomeScreen"]


def _language_choices(registry=None) -> list[tuple[str, str]]:
    """The learning languages offered, each shown in its own script.

    A learner who cannot read the interface language may still recognise their
    learning language, so the name is never translated into the interface
    language it would be unreadable in.
    """
    from app.ui.screens.base import learning_language_choices

    return learning_language_choices(registry)


class HomeScreen(Screen):
    """Lists the categories of the learning language, then their lessons."""

    screen_id = "home"

    def __init__(self, context, parent: QWidget | None = None) -> None:
        super().__init__(context, parent)
        self._lessons: list = []
        self.build()

    def title(self) -> str:
        return self.tr("nav.home")

    def build(self) -> None:
        layout = self.layout()

        # Trial state first, as a button: it is read on arrival, says how many
        # days are left, and opens the buy / enter-key dialog when pressed.
        self._license = QPushButton(self)
        self._license.setObjectName("licenseButton")
        self._license.clicked.connect(lambda: self.navigate.emit("license"))
        self._license.setVisible(self.context.license is not None)
        layout.addWidget(self._license)
        self.refresh_license()

        layout.addWidget(self._build_start_group())

        # Step 1: the learning language.
        language_row = QHBoxLayout()
        language_label = QLabel(self.tr("settings.learningLanguage"), self)
        self._language = QComboBox(self)
        self._language.setObjectName("learningLanguage")
        language_label.setBuddy(self._language)
        accessible_label_for(self._language, self.tr("settings.learningLanguage"))
        self._language.currentTextChanged.connect(self._on_language_changed)
        language_row.addWidget(language_label)
        language_row.addWidget(self._language, 1)
        layout.addLayout(language_row)

        # Steps 2 and 3: categories beside the lessons of the chosen one.
        lists = QHBoxLayout()
        lists.setSpacing(12)

        category_column = QVBoxLayout()
        category_label = QLabel(self.tr("home.categories"), self)
        category_label.setObjectName("categoryHeading")
        self._categories = QListWidget(self)
        self._categories.setObjectName("categoryList")
        category_label.setBuddy(self._categories)
        accessible_label_for(
            self._categories, self.tr("home.categories"), self.tr("home.categoriesHint")
        )
        self._categories.currentRowChanged.connect(self._on_category_row)
        self._categories.itemActivated.connect(lambda _item: self._focus_lessons())
        category_column.addWidget(category_label)
        category_column.addWidget(self._categories, 1)
        lists.addLayout(category_column, 2)

        lesson_column = QVBoxLayout()
        self._lessons_heading = QLabel(self.tr("nav.lessons"), self)
        self._lessons_heading.setObjectName("lessonHeading")
        self._list = QListWidget(self)
        self._list.setObjectName("lessonList")
        self._lessons_heading.setBuddy(self._list)
        accessible_label_for(self._list, self.tr("nav.lessons"), self.tr("home.lessonsHint"))
        self._list.itemActivated.connect(self._open_selected)
        self._list.itemDoubleClicked.connect(self._open_selected)
        for key in ("Backspace", "Escape"):
            back = QShortcut(QKeySequence(key), self._list)
            back.setContext(Qt.ShortcutContext.WidgetShortcut)
            back.activated.connect(self._focus_categories)
        lesson_column.addWidget(self._lessons_heading)
        lesson_column.addWidget(self._list, 1)
        lists.addLayout(lesson_column, 3)
        layout.addLayout(lists, 1)

        self._summary = QLabel(self)
        self._summary.setWordWrap(True)
        self._summary.setObjectName("trackSummary")
        layout.addWidget(self._summary)

        # Learner-safety banner.  When the standards data behind a track cannot
        # back instruction, that is stated in its own framed panel rather than
        # in the small summary line, because the learner deserves to know why.
        self._unavailable = QLabel(self)
        self._unavailable.setObjectName("trackUnavailableBanner")
        self._unavailable.setWordWrap(True)
        self._unavailable.setFrameShape(QFrame.Shape.StyledPanel)
        self._unavailable.setVisible(False)
        accessible_label_for(self._unavailable, self.tr("content.emptyTrack"))
        layout.addWidget(self._unavailable)

        buttons = QHBoxLayout()
        self._continue = QPushButton(self.tr("home.openLesson"), self)
        self._continue.setObjectName("continueButton")
        self._continue.setDefault(True)
        self._continue.clicked.connect(self._open_selected)
        buttons.addWidget(self._continue)
        buttons.addStretch(1)
        layout.addLayout(buttons)

    def retranslate(self) -> None:
        # Rebuild from an empty layout: building on top of the old widgets
        # left a second, stale copy of every control after each language change.
        _clear_layout(self.layout())
        self.build()
        self.became_active()

    def _build_start_group(self) -> QGroupBox:
        """Quick ways in: learn English, Arabic or Nemeth, practise, progress.

        These are real buttons that navigate, so a learner can reach every
        track without the lists below.
        """
        group = QGroupBox(self.tr("home.startHere"), self)
        group.setObjectName("startGroup")
        grid = QGridLayout(group)
        grid.setSpacing(8)

        self._learn_english = self._start_button(
            "home.learnEnglish", "learnEnglishButton", grid, lambda: self._learn("en")
        )
        self._learn_arabic = self._start_button(
            "home.learnArabic", "learnArabicButton", grid, lambda: self._learn("ar")
        )
        self._learn_nemeth = self._start_button(
            "home.learnNemeth", "learnNemethButton", grid, lambda: self._learn("nemeth")
        )
        self._practice = self._start_button(
            "nav.practice", "practiceButton", grid, lambda: self.navigate.emit("practice")
        )
        self._progress = self._start_button(
            "nav.progress", "progressButton", grid, lambda: self.navigate.emit("progress")
        )
        return group

    def _start_button(
        self, key: str, object_name: str, grid: QGridLayout, handler: Callable[[], None]
    ) -> QPushButton:
        """One start button wired to *handler*."""
        button = QPushButton(self.tr(key), self)
        button.setObjectName(object_name)
        button.setMinimumHeight(48)
        button.setAccessibleName(self.tr(key))
        button.setAccessibleDescription(self.tr(f"{key}Hint"))
        button.clicked.connect(handler)
        index = grid.count()
        grid.addWidget(button, index // 3, index % 3)
        return button

    def _learn(self, language: str) -> None:
        """Switch to *language* and put focus on its categories."""
        self.context.settings.set("learning_language", language)
        self._ensure_category()
        self._fill_choices()
        self._load_track()
        self._categories.setFocus()
        self.changed.emit()
        self.say(self.tr(f"home.{language}Chosen"))

    def refresh_license(self) -> None:
        """Show the current trial or licence state on the licence button."""
        if self.context.license is None:
            return
        from app.ui.license_dialog import status_text
        text = status_text(self.tr, self.context.license.status())
        self._license.setText(text)
        self._license.setAccessibleName(text)
        self._license.setAccessibleDescription(self.tr("license.buttonHint"))

    def became_active(self) -> None:
        self.refresh_license()
        self._ensure_category()
        self._fill_choices()
        self._load_track()

    # ------------------------------------------------------------------ choices
    def _ensure_category(self) -> None:
        """Keep the category valid for the learning language.

        Each language has its own categories (Nemeth has only mathematics), so
        a category carried over from the previous language could be missing,
        and its lesson list would come up empty.
        """
        categories = self.context.lesson_engine.categories(self.context.language)
        if categories and self.context.category not in categories:
            self.context.settings.set("learning_category", categories[0])

    def _category_name(self, category: str) -> str:
        label = self.tr(f"track.{category}")
        return category if label == f"track.{category}" else label

    def _fill_choices(self) -> None:
        """Fill the language box and the category list without side effects.

        Filling a widget emits change signals for every added item; they are
        blocked so only a real choice by the learner writes a setting.
        """
        self._language.blockSignals(True)
        if self._language.count() == 0:
            for code, name in _language_choices(self.context.registry):
                self._language.addItem(name, code)
        index = self._language.findData(self.context.language)
        if index >= 0:
            self._language.setCurrentIndex(index)
        self._language.blockSignals(False)

        engine = self.context.lesson_engine
        language = self.context.language
        self._categories.blockSignals(True)
        self._categories.clear()
        for category in engine.categories(language):
            item = QListWidgetItem(self._category_label(language, category))
            item.setData(Qt.ItemDataRole.UserRole, category)
            self._categories.addItem(item)
            if category == self.context.category:
                self._categories.setCurrentItem(item)
        self._categories.blockSignals(False)

    def _category_label(self, language: str, category: str) -> str:
        """"Grade 2: contracted, 4 of 42 complete" - name and progress together."""
        engine = self.context.lesson_engine
        try:
            entries = [
                entry for entry in engine.lessons(language, category)
                if engine.safety_for(entry.lesson_id).is_safe
            ]
        except Exception:
            entries = []
        statuses = self.context.tracker.lesson_statuses(engine.track_id(language, category))
        done = sum(1 for e in entries if getattr(statuses.get(e.lesson_id), "status", "") == "completed")
        progress = self.tr("track.completedCount", done=done, total=len(entries))
        return self._category_name(category) + self.tr("common.listSeparator") + progress

    def _on_language_changed(self, _text: str) -> None:
        data = self._language.currentData()
        if data:
            self.context.settings.set("learning_language", data)
        self._ensure_category()
        self._fill_choices()
        self._load_track()
        self.changed.emit()

    def _on_category_row(self, row: int) -> None:
        item = self._categories.item(row)
        if item is None:
            return
        category = item.data(Qt.ItemDataRole.UserRole)
        if category and category != self.context.category:
            self.context.settings.set("learning_category", category)
            self._load_track()
            self.changed.emit()

    def _focus_lessons(self) -> None:
        if self._list.count():
            self._list.setFocus(Qt.FocusReason.OtherFocusReason)
            self.say(self._lessons_heading.text())

    def _focus_categories(self) -> None:
        self._categories.setFocus(Qt.FocusReason.OtherFocusReason)

    # -------------------------------------------------------------------- track
    def _load_track(self) -> None:
        language = self.context.language
        category = self.context.category
        heading = self.tr("home.lessonsIn", category=self._category_name(category))
        self._lessons_heading.setText(heading)
        accessible_label_for(self._list, heading, self.tr("home.lessonsHint"))

        availability = self.context.lesson_engine.track_availability(language, category)
        authored_only = (
            not availability.available
            and availability.reason == "no_rows_for_level"
            and self.context.lesson_engine.next_lesson(language, category) is not None
        )
        if not availability.available and not authored_only:
            self._lessons = []
            self._list.clear()
            message = self.tr(
                {
                    "sample_dataset": "error.sampleDataset",
                    "all_rows_blocked": "error.noVerifiedData",
                    "no_rows_for_level": "error.noVerifiedData",
                    "missing_standard": "error.missingStandard",
                }.get(availability.reason, "error.noVerifiedData"),
                detail=availability.detail,
            )
            self._show_unavailable(message, availability)
            return

        self._unavailable.setVisible(False)
        self._unavailable.setText("")

        try:
            self._lessons = [
                entry for entry in self.context.lesson_engine.lessons(language, category)
                if self.context.lesson_engine.safety_for(entry.lesson_id).is_safe
            ]
        except Exception as exc:
            self._lessons = []
            self._summary.setText(self.tr("error.missingContent"))
            self._summary.setAccessibleName(self._summary.text())
            self.say(self.tr("error.missingContent"), visible=True)
            self._log_failure(exc)
            return

        statuses = self.context.tracker.lesson_statuses(
            self.context.lesson_engine.track_id(language, category)
        )
        self._list.clear()
        for index, entry in enumerate(self._lessons, start=1):
            record = statuses.get(entry.lesson_id)
            status = record.status if record else "not_started"
            item = QListWidgetItem(self._lesson_label(index, entry, status))
            item.setData(Qt.ItemDataRole.UserRole, entry.lesson_id)
            item.setData(Qt.ItemDataRole.UserRole + 1, status)
            self._list.addItem(item)

        self._select_next_lesson()
        self._update_summary()
        self._continue.setEnabled(bool(self._lessons))

    def _status_label(self, status: str) -> str:
        return self.tr(
            {
                "completed": "lesson.completed",
                "in_progress": "lesson.inProgress",
                "not_started": "lesson.notStarted",
            }.get(status, "lesson.notStarted")
        )

    def _show_unavailable(self, message: str, availability) -> None:
        """Display the reason a track cannot be taught."""
        self._unavailable.setText(message)
        self._unavailable.setAccessibleName(message)
        self._unavailable.setVisible(True)
        self._summary.setText(self.tr("content.emptyTrack"))
        self._summary.setAccessibleName(self._summary.text())
        self._continue.setEnabled(False)
        self.say(message, visible=True)

    def _lesson_label(self, index: int, entry, status: str) -> str:
        # The status is part of the spoken name; a tooltip is never read.
        return f"{index}. {entry.title}" + self.tr("common.listSeparator") + self._status_label(status)

    def _select_next_lesson(self) -> None:
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1) != "completed":
                self._list.setCurrentRow(row)
                return
        if self._list.count():
            self._list.setCurrentRow(self._list.count() - 1)

    def _update_summary(self) -> None:
        statuses = self.context.tracker.lesson_statuses(
            self.context.lesson_engine.track_id(self.context.language, self.context.category)
        )
        done = sum(1 for record in statuses.values() if record.status == "completed")
        done = min(done, len(self._lessons))
        text = self.tr("track.completedCount", done=done, total=len(self._lessons))
        self._summary.setText(text)
        self._summary.setAccessibleName(text)

    def _open_selected(self, *_args) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        lesson_id = item.data(Qt.ItemDataRole.UserRole)
        if not lesson_id:
            return
        self.open_lesson.emit(str(lesson_id))

    def _log_failure(self, exc: Exception) -> None:
        from app.utils.logging_setup import get_logger

        get_logger("ui").error("Could not list lessons for %s", self.context.language, exc_info=exc)


def _clear_layout(layout) -> None:
    """Remove and delete every widget and nested layout in *layout*."""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())
