"""The lesson screen: run one session step by step.

This screen owns the loop a learner spends most of their time in, so it is
deliberately simple: one step at a time, one button to move forward, and every
change announced.  Grading, progress and review scheduling stay in
:class:`~app.progress.tracker.ProgressTracker`; this screen only presents them.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for, make_readable
from app.exercises.base import AnswerKind
from app.lessons.engine import LessonSession
from app.ui.screens.base import Screen
from app.ui.widgets.exercise_view import ExerciseView, ResultView
from app.utils.errors import ContentError

__all__ = ["LessonScreen"]


class LessonScreen(Screen):
    """Shows the current step of a lesson session."""

    screen_id = "lesson"

    def __init__(self, context, parent: QWidget | None = None) -> None:
        super().__init__(context, parent)
        self._session: LessonSession | None = None
        self._lesson_id = ""
        self._track_id = ""
        self._result: object | None = None
        self._step_started = 0.0
        self._hints_used = 0
        self._checkable = False
        self.build()

    def title(self) -> str:
        return self.tr("nav.lessons")

    # --------------------------------------------------------------------- ui
    def build(self) -> None:
        layout = self.layout()

        header = QHBoxLayout()
        self._heading = QLabel(self)
        self._heading.setObjectName("lessonHeading")
        self._heading.setWordWrap(True)
        make_readable(self._heading)
        accessible_label_for(self._heading, self.tr("nav.lessons"))
        header.addWidget(self._heading, 1)

        self._counter = QLabel(self)
        self._counter.setObjectName("stepCounter")
        accessible_label_for(self._counter, self.tr("lesson.exerciseNumber", current=1, total=1))
        header.addWidget(self._counter)
        layout.addLayout(header)

        self._progress = QProgressBar(self)
        self._progress.setObjectName("lessonProgress")
        self._progress.setTextVisible(True)
        accessible_label_for(self._progress, self.tr("progress.title"))
        layout.addWidget(self._progress)

        self._body = QVBoxLayout()
        layout.addLayout(self._body, 1)
        self._exercise_view = ExerciseView(self.context.translator, self)
        self._result_view = ResultView(self.context.translator, self)
        self._result_view.setVisible(False)
        self._body.addWidget(self._exercise_view)
        self._body.addWidget(self._result_view)
        self._body.addStretch(1)

        buttons = QHBoxLayout()
        self._back = QPushButton(self.tr("common.previous"), self)
        self._back.setObjectName("backButton")
        self._back.clicked.connect(self._go_back)
        buttons.addWidget(self._back)

        self._hint = QPushButton(self.tr("lesson.hint"), self)
        self._hint.setObjectName("hintButton")
        self._hint.clicked.connect(self._show_hint)
        buttons.addWidget(self._hint)

        self._speak = QPushButton(self.tr("lesson.listen"), self)
        self._speak.setObjectName("speakButton")
        self._speak.clicked.connect(self._speak_prompt)
        buttons.addWidget(self._speak)

        buttons.addStretch(1)

        self._check = QPushButton(self.tr("lesson.checkAnswer"), self)
        self._check.setObjectName("checkButton")
        self._check.setDefault(True)
        self._check.clicked.connect(self._check_answer)
        buttons.addWidget(self._check)

        self._next = QPushButton(self.tr("common.next"), self)
        self._next.setObjectName("nextButton")
        self._next.clicked.connect(self._go_next)
        self._next.setVisible(False)
        buttons.addWidget(self._next)

        self._finish = QPushButton(self.tr("common.finish"), self)
        self._finish.setObjectName("finishButton")
        self._finish.setVisible(False)
        self._finish.clicked.connect(self._finish_lesson)
        buttons.addWidget(self._finish)

        # Shown only while no lesson is open, so arriving here from the screen
        # list (or Ctrl+Tab) lands on something that can be read and used,
        # instead of bouncing straight back to Home.
        self._start_next = QPushButton(self.tr("lesson.startNext"), self)
        self._start_next.setObjectName("startNextLessonButton")
        self._start_next.clicked.connect(self._open_next_lesson)
        buttons.addWidget(self._start_next)

        self._choose = QPushButton(self.tr("lesson.chooseLesson"), self)
        self._choose.setObjectName("chooseLessonButton")
        self._choose.clicked.connect(lambda: self.navigate.emit("home"))
        buttons.addWidget(self._choose)
        layout.addLayout(buttons)
        self._show_empty()

    # ----------------------------------------------------------------- session
    def start(self, lesson_id: str) -> None:
        """Open the session for *lesson_id*.

        A lesson whose symbols are not usable under the active policy - most
        likely because the project does not hold the published standard - is
        refused here and explained, rather than raising out to the window and
        leaving the learner on a dead screen.
        """
        if not self.context.is_unlocked():
            self.navigate.emit("license")
            return
        self._lesson_id = lesson_id
        try:
            self._session = self.context.lesson_engine.session(lesson_id)
        except ContentError as exc:
            self._show_unavailable(lesson_id, exc)
            return
        language = self.context.language
        category = self.context.category
        self._track_id = self.context.lesson_engine.track_id(language, category)
        self.context.tracker.start_lesson(lesson_id, self._track_id)
        self._result = None
        self._result_view.setVisible(False)
        self._render()
        current = self._session.current() if self._session else None
        self.say(self.tr("lesson.exerciseNumber", current=1, total=self._session.total if self._session else 1))
        if current is not None:
            self.say(current.title)
        self._focus_step()

    def _show_unavailable(self, lesson_id: str, exc: ContentError) -> None:
        """Explain why this lesson cannot be started, and offer a way back."""
        self._session = None
        self._exercise_view.setVisible(False)
        self._result_view.setVisible(False)
        self._progress.setValue(0)
        message = self.tr("error.unverifiedLesson")
        self._heading.setText(message)
        self._heading.setAccessibleName(message)
        self._counter.setText("")
        self._check.setVisible(False)
        self._next.setVisible(False)
        self._hint.setVisible(False)
        self._speak.setVisible(False)
        self._finish.setVisible(True)
        self._back.setEnabled(False)
        self.say(message, visible=True)
        self._log_unavailable(lesson_id, exc)

    def _log_unavailable(self, lesson_id: str, exc: ContentError) -> None:
        """Record the refusal so a reviewer can see which content is blocked."""
        from app.utils.logging_setup import get_logger

        get_logger("ui.lesson").warning(
            "Lesson %s blocked by the learner-safety policy: %s", lesson_id, exc.technical_text()
        )

    def became_active(self) -> None:
        if self._session is None:
            self._show_empty()
            return
        self._render()

    def _show_empty(self) -> None:
        """No lesson is open: say so and offer the next lesson or the list."""
        self._exercise_view.setVisible(False)
        self._result_view.setVisible(False)
        message = self.tr("lesson.noneOpen")
        self._heading.setText(message)
        self._heading.setAccessibleName(message)
        self._counter.setText("")
        self._progress.setVisible(False)
        for button in (self._back, self._hint, self._speak, self._check, self._next, self._finish):
            button.setVisible(False)
        self._start_next.setVisible(True)
        self._choose.setVisible(True)

    def _open_next_lesson(self) -> None:
        entry = self.context.lesson_engine.continue_target(self.context.language, self.context.category)
        if entry is None:
            self.say(self.tr("track.empty"), visible=True)
            return
        self.open_lesson.emit(entry.lesson_id)

    # ------------------------------------------------- commands from the menu
    def has_session(self) -> bool:
        return self._session is not None

    def hint(self) -> None:
        if not self._hint.isHidden() and self._hint.isEnabled():
            self._show_hint()
        else:
            self.say(self.tr("lesson.noHint"), visible=True)

    def listen(self) -> None:
        if not self._speak.isHidden():
            self._speak_prompt()
        else:
            self.say(self._heading.text())

    def next_step(self) -> None:
        if not self._next.isHidden() and self._next.isEnabled():
            self._go_next()
        elif not self._finish.isHidden():
            self._finish_lesson()
        else:
            self.say(self.tr("lesson.answerFirst"), visible=True)

    def previous_step(self) -> None:
        if not self._back.isHidden() and self._back.isEnabled():
            self._go_back()
            current = self._session.current() if self._session else None
            if current is not None:
                self.say(current.title)

    def is_in_progress(self) -> bool:
        return self._session is not None

    def retranslate(self) -> None:
        for button, key in (
            (self._back, "common.previous"), (self._hint, "lesson.hint"),
            (self._speak, "lesson.listen"), (self._check, "lesson.checkAnswer"),
            (self._next, "common.next"), (self._finish, "common.finish"),
            (self._start_next, "lesson.startNext"), (self._choose, "lesson.chooseLesson"),
        ):
            button.setText(self.tr(key))
        if self._session is None:
            self._show_empty()
            return
        self._result = None
        self._result_view.setVisible(False)
        self._render()

    # ----------------------------------------------------------------- render
    def _render(self) -> None:
        session = self._session
        if session is None or session.current() is None:
            self._show_finished()
            return

        step = session.current()
        self._start_next.setVisible(False)
        self._choose.setVisible(False)
        self._progress.setVisible(True)
        self._back.setVisible(True)
        self._hint.setVisible(True)
        self._step_started = time.monotonic()
        self._hints_used = 0
        self._result = None
        self._result_view.setVisible(False)

        self._heading.setText(step.title)
        self._heading.setAccessibleName(step.title)
        position = self.tr("lesson.exerciseNumber", current=session.position + 1, total=session.total)
        self._counter.setText(position)
        self._counter.setAccessibleName(position)
        self._progress.setMaximum(max(session.total, 1))
        self._progress.setValue(session.position + 1)

        exercise = session.current_exercise()
        if exercise is None:
            self._show_text_step(step)
        else:
            self._exercise_view.setVisible(True)
            self._exercise_view.show_exercise(exercise)
            # The step title of an exercise is its type ("write"), which means
            # nothing read aloud; the heading says where the learner is.
            self._heading.setText(position)
            self._heading.setAccessibleName(position)
            self._checkable = exercise.answer_kind != "none"
            self._speak.setVisible(bool(exercise.audio_text))
        if exercise is None:
            self._checkable = False
            self._speak.setVisible(False)

        self._back.setEnabled(session.position > 0)
        self._check.setVisible(self._checkable)
        # A reading step (introduction, explanation) moves on with Next; only
        # the last step offers Finish.  Offering Finish on the introduction
        # used to end the lesson before the learner reached any exercise.
        last = session.is_complete
        self._next.setVisible(not last or self._checkable)
        self._next.setEnabled(not self._checkable)
        self._finish.setVisible(last and not self._checkable)
        self._hint.setEnabled(bool(exercise and exercise.hint_count))
        self._set_tab_order()

    def _set_tab_order(self) -> None:
        """Heading, the exercise top to bottom, then the buttons.

        Exercise widgets are created anew for every step, and a new widget
        joins the end of the window's Tab order: after the buttons and the
        screen list.  Without this the learner tabbed from the question
        straight out of the screen.
        """
        chain = [self._heading]
        if self._exercise_view.isVisibleTo(self):
            chain += self._exercise_view.focus_chain()
        chain += [self._back, self._hint, self._speak, self._check, self._next,
                  self._finish, self._start_next, self._choose]
        for first, second in zip(chain, chain[1:]):
            QWidget.setTabOrder(first, second)

    def _focus_step(self) -> None:
        """Move focus to the new step's text, so it is read without a search.

        Deferred one turn of the event loop: the window moves focus to the
        screen list when it shows this screen, and that must happen first.
        """
        from PySide6.QtCore import QTimer

        def focus() -> None:
            if not self.isVisible() or self._session is None:
                return
            if self._exercise_view.isVisible():
                self._exercise_view.focus_question()
            else:
                self._heading.setFocus(Qt.FocusReason.OtherFocusReason)

        QTimer.singleShot(0, focus)

    def _show_text_step(self, step) -> None:
        """Show a prose section: the introduction, objective or a summary."""
        self._exercise_view.setVisible(False)
        self._result_view.setVisible(False)
        section = step.section
        body = section.body if section is not None else ""
        if section is not None and section.body_ar and self.context.translator.language == "ar":
            # The Nemeth course is taught in English with an Arabic explanation.
            heading = f"{section.title_ar}\n" if section.title_ar else ""
            body = f"{body}\n\n{heading}{section.body_ar}"
        self._heading.setText(body or step.title)
        self._heading.setAccessibleName(self._heading.text())

    # ---------------------------------------------------------------- actions
    def _current_exercise(self):
        return self._session.current_exercise() if self._session else None

    def _check_answer(self) -> None:
        exercise = self._current_exercise()
        session = self._session
        if exercise is None or session is None:
            return
        answer = self._exercise_view.current_answer()
        if not answer and exercise.answer_kind != "none":
            self.say(self.tr("feedback.blank"), visible=True)
            return
        result = exercise.check(answer)
        self._result = result
        self._result_view.show_result(result)
        self._result_view.setVisible(True)
        self._next.setEnabled(True)
        self._hint.setEnabled(False)

        outcome = self.context.tracker.record_answer(
            lesson_id=self._lesson_id,
            track_id=self._track_id,
            exercise_id=exercise.id,
            exercise_type=exercise.type,
            correct=result.correct,
            answer=str(answer),
            expected=exercise.expected_answer,
            symbol_key=exercise.symbol_key(),
            symbol_text=exercise.symbol,
            elapsed_ms=int((time.monotonic() - self._step_started) * 1000),
            hints_used=self._hints_used,
            expected_symbols=session.symbol_keys(),
        )
        self.say(self.tr(result.message_key, **result.message_args), visible=not result.correct)
        if not result.correct:
            self._reveal_answer(exercise, result)
        if outcome.is_completed:
            self.say(self.tr("lesson.finished"), visible=True)

    def _go_next(self) -> None:
        session = self._session
        if session is None:
            return
        if session.next() is None:
            self._show_finished()
            return
        self._render()
        self.say(self.tr("lesson.exerciseNumber", current=session.position + 1, total=session.total))
        self._focus_step()

    def _go_back(self) -> None:
        if self._session is None:
            return
        self._session.back()
        self._render()
        self._focus_step()

    def _show_hint(self) -> None:
        hint = self._exercise_view.next_hint()
        if not hint:
            return
        self._hints_used += 1
        self.say(hint, visible=True)

    def _reveal_answer(self, exercise, result) -> None:
        """Show the correct answer in the input the learner used.

        Cells come from the graded result because a cell answer can be right in
        shape and still differ in dots; other kinds fall back to the expected
        answer the learner can read.
        """
        if exercise.answer_kind == AnswerKind.CELLS and result.cells_expected:
            self._exercise_view.set_answer([list(cell) for cell in result.cells_expected])
        else:
            self._exercise_view.set_answer(exercise.expected_answer)

    def _speak_prompt(self) -> None:
        exercise = self._current_exercise()
        text = str(getattr(exercise, "audio_text", "") or "")
        if not text:
            return
        if not self.context.speech.available:
            self.say(self.tr("speech.unavailable"), visible=True)
            return
        self.context.speech.say(text)

    def _finish_lesson(self) -> None:
        self._show_finished()

    def _show_finished(self) -> None:
        self._exercise_view.setVisible(False)
        self._result_view.setVisible(False)
        self._heading.setText(self.tr("lesson.finished"))
        self._heading.setAccessibleName(self._heading.text())
        self._check.setVisible(False)
        self._next.setVisible(False)
        self._hint.setVisible(False)
        self._speak.setVisible(False)
        self._back.setEnabled(False)
        self._finish.setVisible(False)
        self._progress.setValue(self._progress.maximum())
        self._start_next.setVisible(True)
        self._choose.setVisible(True)
        self._start_next.setFocus(Qt.FocusReason.OtherFocusReason)
        self.say(self.tr("lesson.finished"), visible=True)
        self.changed.emit()

    def leave(self) -> None:
        """Called by the window before navigating away."""
        if self._session is not None:
            self._session = None
        self._lesson_id = ""
