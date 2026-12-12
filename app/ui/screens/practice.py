"""The practice screen: free practice and review outside the curriculum."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for
from app.exercises.base import AnswerKind
from app.utils.errors import ContentError
from app.ui.screens.base import Screen
from app.ui.widgets.exercise_view import ExerciseView, ResultView

__all__ = ["PracticeScreen"]


class PracticeScreen(Screen):
    """Runs a practice session and reports a simple score."""

    screen_id = "practice"

    def __init__(self, context, parent: QWidget | None = None) -> None:
        super().__init__(context, parent)
        self._session = None
        self._correct = 0
        self._answered = 0
        self._started = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self.build()

    def title(self) -> str:
        return self.tr("practice.title")

    def build(self) -> None:
        layout = self.layout()

        header = QHBoxLayout()
        self._heading = QLabel(self)
        self._heading.setObjectName("practiceHeading")
        self._heading.setWordWrap(True)
        accessible_label_for(self._heading, self.tr("practice.title"))
        header.addWidget(self._heading, 1)

        self._score = QLabel(self)
        self._score.setObjectName("practiceScore")
        accessible_label_for(self._score, self.tr("practice.score", correct=0, answered=0))
        header.addWidget(self._score)
        layout.addLayout(header)

        self._exercise_view = ExerciseView(self.context.translator, self)
        self._result_view = ResultView(self.context.translator, self)
        self._result_view.setVisible(False)
        layout.addWidget(self._exercise_view, 1)
        layout.addWidget(self._result_view)

        buttons = QHBoxLayout()
        self._start = QPushButton(self.tr("common.continue"), self)
        self._start.setObjectName("startPracticeButton")
        self._start.setDefault(True)
        self._start.clicked.connect(self.start)
        buttons.addWidget(self._start)

        self._check = QPushButton(self.tr("lesson.checkAnswer"), self)
        self._check.setObjectName("checkButton")
        self._check.clicked.connect(self._check_answer)
        buttons.addWidget(self._check)

        self._next = QPushButton(self.tr("common.next"), self)
        self._next.setObjectName("nextButton")
        self._next.clicked.connect(self._next_exercise)
        buttons.addWidget(self._next)

        self._end = QPushButton(self.tr("common.finish"), self)
        self._end.setObjectName("endPracticeButton")
        self._end.clicked.connect(self._finish)
        buttons.addStretch(1)
        buttons.addWidget(self._end)
        layout.addLayout(buttons)

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        """Build a practice session for the current track."""
        if not self.context.is_unlocked():
            self.navigate.emit("license")
            return
        try:
            self._session = self.context.lesson_engine.practice_session(
                self.context.language, self.context.category
            )
        except ContentError as exc:
            # A blocked track is the common case here rather than a failure:
            # the data is deliberately not usable yet.  Report the reason the
            # engine gave so the learner is told the data is missing instead of
            # seeing a generic error and an empty screen.
            message = self.tr(exc.message_key or "error.noVerifiedData")
            self.say(message, visible=True)
            self._heading.setText(message)
            self._heading.setAccessibleName(self._heading.text())
            self._exercise_view.setVisible(False)
            self._result_view.setVisible(False)
            self._update_score()
            self._log(exc)
            return
        except Exception as exc:
            self.say(self.tr("error.missingStandard"), visible=True)
            self._log(exc)
            return
        self._correct = 0
        self._answered = 0
        self._started = time.monotonic()
        self._heading.setText(self.tr("practice.prompt"))
        self._heading.setAccessibleName(self._heading.text())
        self._start.setEnabled(False)
        self._update_score()
        self._show_current()
        if self.context.settings.get("timed_practice", False):
            self._timer.start()
        self._end.setEnabled(True)

    def became_active(self) -> None:
        if self._session is None:
            self._start.setEnabled(True)

    def is_in_progress(self) -> bool:
        return self._session is not None

    def retranslate(self) -> None:
        if self._session is not None:
            self._show_current()

    def leave(self) -> None:
        """Stop the clock when the learner navigates away."""
        self._timer.stop()

    # ------------------------------------------------------------------ render
    def _show_current(self) -> None:
        session = self._session
        if session is None:
            return
        exercise = session.current_exercise()
        if exercise is None:
            self._finish()
            return
        self._result_view.setVisible(False)
        self._exercise_view.setVisible(True)
        self._exercise_view.show_exercise(exercise)
        self._check.setEnabled(exercise.answer_kind != AnswerKind.NONE)
        self._next.setEnabled(False)

    def _tick(self) -> None:
        minutes = int(self.context.settings.get("daily_goal_minutes", 15))
        left = minutes * 60 - int(time.monotonic() - self._started)
        if left <= 0:
            self._timer.stop()
            self._finish()
            return
        self._score.setAccessibleDescription(self.tr("practice.timeLeft", seconds=left))

    def _update_score(self) -> None:
        text = self.tr("practice.score", correct=self._correct, answered=self._answered)
        self._score.setText(text)
        self._score.setAccessibleName(text)

    # ----------------------------------------------------------------- actions
    def _check_answer(self) -> None:
        exercise = self._session.current_exercise() if self._session else None
        if exercise is None:
            return
        answer = self._exercise_view.current_answer()
        if not answer and exercise.answer_kind != AnswerKind.NONE:
            self.say(self.tr("feedback.blank"), visible=True)
            return
        result = exercise.check(answer)
        self._answered += 1
        if result.correct:
            self._correct += 1
        self._result_view.show_result(result)
        self._result_view.setVisible(True)
        self._next.setEnabled(True)
        self._update_score()
        self.say(self.tr(result.message_key, **result.message_args), visible=not result.correct)
        if self.context.settings.get("auto_advance", True) and result.correct:
            self._next_exercise()

    def _next_exercise(self) -> None:
        session = self._session
        if session is None:
            return
        if session.next() is None:
            self._finish()
            return
        self._show_current()

    def _finish(self) -> None:
        self._timer.stop()
        self._session = None
        self._exercise_view.setVisible(False)
        self._result_view.setVisible(False)
        self._heading.setText(self.tr("practice.finished"))
        self._heading.setAccessibleName(self._heading.text())
        self._update_score()
        self.say(self.tr("practice.finished"), visible=True)
        self.changed.emit()

    def _log(self, exc: Exception) -> None:
        from app.utils.logging_setup import get_logger

        get_logger("ui").error("Could not start a practice session", exc_info=exc)
