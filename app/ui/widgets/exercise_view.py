"""Render one exercise and collect the learner's answer.

Every exercise type is answered through the same :class:`ExerciseView`, which
picks a widget from the exercise's ``ANSWER_KIND``.  Keeping one view means the
keyboard order, the labelling and the result announcement are identical no
matter which type the lesson chose.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for, make_readable
from app.exercises.base import AnswerKind
from app.utils.text import join_dots
from app.ui.widgets.braille_widgets import BrailleInput, BrailleStripView

__all__ = ["ExerciseView", "ResultView"]


class ExerciseView(QWidget):
    """Show a question and gather an answer in the widget the type needs."""

    #: Emitted with whatever the learner entered, for grading.
    answer_entered = Signal(object)
    #: Emitted when the learner asks to hear the prompt again.
    replay_requested = Signal()
    #: Emitted when the learner asks for a hint.
    hint_requested = Signal()

    def __init__(self, translator, parent: QWidget | None = None, *, exam_mode: bool = False) -> None:
        super().__init__(parent)
        self._tr = translator
        self._exam_mode = exam_mode
        self._exercise = None
        self._hint_index = 0
        self.setLayout(QVBoxLayout(self))
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.layout().setSpacing(12)

    def show_exercise(self, exercise) -> None:
        """Replace the contents with *exercise*."""
        self._exercise = exercise
        self._hint_index = 0
        self._clear()
        self.layout().addWidget(self._build_prompt())
        self.layout().addWidget(self._build_answer_widget())
        self.layout().addStretch(1)

    def _clear(self) -> None:
        layout = self.layout()
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _build_prompt(self) -> QWidget:
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        question = self._exercise.question_override or self._tr(
            self._exercise.question_key, **self._exercise.question_args
        )
        title = QLabel(question, container)
        title.setObjectName("questionText")
        title.setWordWrap(True)
        make_readable(title)
        accessible_label_for(title, question)
        self._question = title
        self._question_text = question
        layout.addWidget(title)

        subject = getattr(self._exercise, "symbol", "") or getattr(self._exercise, "text", "")
        if subject and not (self._exam_mode and self._exercise.answer_kind == AnswerKind.CELLS):
            shown = BrailleStripView(
                self._exercise.solution_cells(), show_dots=False, parent=container
            )
            layout.addWidget(shown)

        explanation = getattr(self._exercise, "explanation", "")
        if explanation and not self._exam_mode:
            note = QLabel(explanation, container)
            note.setWordWrap(True)
            note.setAccessibleName(explanation)
            make_readable(note)
            layout.addWidget(note)
        return container

    def _build_answer_widget(self) -> QWidget:
        kind = getattr(self._exercise, "answer_kind", AnswerKind.TEXT)
        if kind == AnswerKind.CELLS:
            return self._build_cell_answer()
        if kind == AnswerKind.SELECT:
            return self._build_choice_answer()
        if kind == AnswerKind.NONE:
            return self._build_none_answer()
        return self._build_text_answer()

    def _build_cell_answer(self) -> QWidget:
        container = QGroupBox(self._tr("input.cells"), self)
        layout = QVBoxLayout(container)
        self._input = BrailleInput(parent=container)
        accessible_label_for(self._input, self._tr("input.answerLabel"), self._answer_description())
        layout.addWidget(self._input)
        hint = QLabel(self._tr("input.help"), container)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return container

    def _build_text_answer(self) -> QWidget:
        container = QGroupBox(self._tr("input.answerLabel"), self)
        layout = QVBoxLayout(container)
        self._line = QLineEdit(container)
        self._line.setAccessibleName(self._tr("input.answerLabel"))
        self._line.setAccessibleDescription(self._answer_description())
        self._line.returnPressed.connect(lambda: self.answer_entered.emit(self._line.text()))
        layout.addWidget(self._line)
        return container

    def _build_choice_answer(self) -> QWidget:
        container = QGroupBox(self._tr("input.answerLabel"), self)
        layout = QVBoxLayout(container)
        self._option_values: list[str] = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, option in enumerate(_option_pairs(self._exercise)):
            value, display = option
            label = f"{index + 1}. {display}"
            button = QRadioButton(label, container)
            button.setAccessibleName(label)
            self._group.addButton(button, index)
            self._option_values.append(value)
            layout.addWidget(button)
        if not self._option_values:
            layout.addWidget(QLabel(self._tr("reference.notUsable"), container))
        return container

    def _build_none_answer(self) -> QWidget:
        container = QWidget(self)
        layout = QVBoxLayout(container)
        self._line = QLineEdit(container)
        self._line.setVisible(False)
        layout.addWidget(self._line)
        return container

    def _answer_description(self) -> str:
        """The question and the input help, read when the answer box is focused."""
        return " ".join(part for part in (getattr(self, "_question_text", ""), self._tr("input.help")) if part)

    def focus_chain(self) -> list:
        """The exercise's focusable widgets, top to bottom, for the Tab order."""
        from PySide6.QtWidgets import QWidget

        return [
            widget for widget in self.findChildren(QWidget)
            if widget.focusPolicy() & Qt.FocusPolicy.TabFocus and not widget.isHidden()
            and widget.parent() is not None
        ]

    def focus_question(self) -> None:
        """Put focus on the question, so a screen reader reads it first."""
        question = getattr(self, "_question", None)
        if question is not None:
            question.setFocus(Qt.FocusReason.OtherFocusReason)

    def current_answer(self) -> Any:
        """The learner's answer, in the form the exercise expects."""
        if self._exercise is None:
            return None
        kind = getattr(self._exercise, "answer_kind", AnswerKind.TEXT)
        if kind == AnswerKind.CELLS:
            cells = [list(cell) for cell in self._input.cells()]
            # The final empty slot is the editor's next-cell cursor. Internal
            # blanks are part of the answer and must reach the grader intact.
            if cells and not cells[-1]:
                cells.pop()
            return cells
        if kind == AnswerKind.SELECT:
            checked = self._group.checkedId()
            if checked < 0 or checked >= len(self._option_values):
                return ""
            return self._option_values[checked]
        return self._line.text()

    def set_answer(self, answer: Any) -> None:
        """Show *answer*, used when revealing the correct answer."""
        if self._exercise is None:
            return
        kind = getattr(self._exercise, "answer_kind", AnswerKind.TEXT)
        if kind == AnswerKind.CELLS:
            self._input.set_cells(answer)
        elif kind == AnswerKind.SELECT:
            values = _option_pairs(self._exercise)
            for index, (value, _display) in enumerate(values):
                if value == answer:
                    self._group.button(index).setChecked(True)
                    return
        else:
            self._line.setText(str(answer))

    def next_hint(self) -> str:
        """Return the next hint, or an empty string when there are none left."""
        if self._exercise is None:
            return ""
        if self._hint_index >= self._exercise.hint_count:
            return ""
        hint = self._exercise.hint(self._hint_index)
        self._hint_index += 1
        return hint


class ResultView(QWidget):
    """Show whether an answer was right, and what the right answer was."""

    def __init__(self, translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tr = translator
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._verdict = QLabel(self)
        self._verdict.setWordWrap(True)
        self._verdict.setObjectName("resultVerdict")
        accessible_label_for(self._verdict, self._tr("feedback.correct"))
        layout.addWidget(self._verdict)
        self._answer = BrailleStripView(show_dots=True, parent=self)
        layout.addWidget(self._answer)

    def show_result(self, result) -> None:
        """Render *result*."""
        self._verdict.setText(self._tr(result.message_key, **result.message_args))
        self._verdict.setAccessibleName(self._verdict.text())
        self._answer.set_cells(getattr(result, "cells_expected", ()) or ())


def spoken_cells(cells) -> str:
    """A run of cells as a screen reader should read it."""
    return " ".join(join_dots(cell) if cell else "blank" for cell in cells)


def _option_pairs(exercise) -> list[tuple[str, str]]:
    """The ``(value, display)`` options of *exercise*, tolerating plain strings.

    An exercise may offer either form, so both are accepted rather than
    requiring every one of them to build a two-tuple.
    """
    pairs: list[tuple[str, str]] = []
    for option in getattr(exercise, "options", ()) or ():
        if isinstance(option, (tuple, list)) and len(option) == 2:
            pairs.append((str(option[0]), str(option[1])))
        else:
            pairs.append((str(option), str(option)))
    return pairs
