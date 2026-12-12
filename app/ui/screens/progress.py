"""The progress screen: what the learner has covered and what to review."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for
from app.ui.screens.base import Screen

__all__ = ["ProgressScreen"]

_COLUMNS = ("nav.lessons", "progress.attempts", "progress.accuracy", "progress.mastery", "progress.coverage")
_ROLE = Qt.ItemDataRole.UserRole


class ProgressScreen(Screen):
    """Shows per-lesson results and the review queue for the current track."""

    screen_id = "progress"

    def __init__(self, context, parent: QWidget | None = None) -> None:
        super().__init__(context, parent)
        self.build()

    def title(self) -> str:
        return self.tr("progress.title")

    def build(self) -> None:
        layout = self.layout()

        self._summary = QLabel(self)
        self._summary.setObjectName("progressSummary")
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)

        self._table = QTableWidget(self)
        # Tab leaves the table; arrows move between its cells.
        self._table.setTabKeyNavigation(False)
        self._table.setObjectName("progressTable")
        self._table.setColumnCount(len(_COLUMNS))
        self._table.setHorizontalHeaderLabels([self.tr(key) for key in _COLUMNS])
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        accessible_label_for(self._table, self.tr("progress.title"))
        layout.addWidget(self._table, 1)

        review = QGroupBox(self.tr("progress.reviewQueue"), self)
        row = QHBoxLayout(review)
        self._review = QLabel(self)
        self._review.setObjectName("reviewSummary")
        self._review.setWordWrap(True)
        row.addWidget(self._review, 1)
        self._review_button = QPushButton(self.tr("nav.practice"), self)
        self._review_button.setObjectName("reviewButton")
        self._review_button.clicked.connect(lambda: self.navigate.emit("practice"))
        row.addWidget(self._review_button)
        layout.addWidget(review)

        self._reset = QPushButton(self.tr("progress.resetTrack"), self)
        self._reset.setObjectName("resetButton")
        self._reset.clicked.connect(self._reset_track)
        layout.addWidget(self._reset, 0, Qt.AlignmentFlag.AlignLeft)

    def became_active(self) -> None:
        self._reload()

    def retranslate(self) -> None:
        self._table.setHorizontalHeaderLabels([self.tr(key) for key in _COLUMNS])
        self._reload()

    # ------------------------------------------------------------------ render
    def _reload(self) -> None:
        language = self.context.language
        category = self.context.category
        track_id = self.context.lesson_engine.track_id(language, category)
        try:
            entries = self.context.lesson_engine.lessons(language, category)
        except Exception:
            entries = []
        statuses = self.context.tracker.lesson_statuses(track_id)

        rows = []
        for entry in entries:
            record = statuses.get(entry.lesson_id)
            if record is None:
                continue
            rows.append(
                (
                    entry.title,
                    str(record.attempts),
                    self._percent(record.best_accuracy),
                    self._percent(record.mastery),
                    self._percent(getattr(record, "coverage", 0.0)),
                )
            )

        self._table.setRowCount(len(rows))
        for row_index, values in enumerate(rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self._table.setItem(row_index, column, item)

        if not rows:
            self._summary.setText(self.tr("progress.noData"))
        else:
            completed = sum(1 for entry in entries if (statuses.get(entry.lesson_id) and statuses[entry.lesson_id].status == "completed"))
            self._summary.setText(
                self.tr("lesson.coverage", covered=completed, total=len(entries))
            )
        self._summary.setAccessibleName(self._summary.text())
        self._render_review(track_id)

    def _render_review(self, track_id: str) -> None:
        review = self.context.review_engine
        due = review.due_count(track_id)
        mastered = review.mastered_count(track_id)
        if due:
            self._review.setText(self.tr("progress.reviewDue", count=due))
            self._review_button.setEnabled(True)
        else:
            self._review.setText(self.tr("progress.noData"))
            self._review_button.setEnabled(False)
        self._review.setAccessibleName(
            f"{self._review.text()} {self.tr('progress.mastery')} {self._percent(mastered)}"
        )

    @staticmethod
    def _percent(value: object) -> str:
        try:
            return f"{round(float(value) * 100)}%"
        except (TypeError, ValueError):
            return "-"

    # ----------------------------------------------------------------- actions
    def _reset_track(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        track_id = self.context.lesson_engine.track_id(self.context.language, self.context.category)
        confirm = QMessageBox.question(
            self,
            self.tr("progress.resetTrack"),
            self.tr("progress.resetConfirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.context.tracker.reset_track(track_id)
        self._reload()
        self.say(self.tr("progress.resetTrack"), visible=True)
        self.changed.emit()
