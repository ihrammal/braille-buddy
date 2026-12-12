"""Tests for the accessibility helpers and the Braille widgets.

These are marked ``ui`` and ``a11y`` and need a real ``QApplication``, which the
``qapp`` fixture provides offscreen.  They run on a build agent with no display,
so nothing here depends on a window actually being shown.
"""

from __future__ import annotations

import pytest

from app.accessibility.announcer import Announcer, accessible_label_for, announceable
from app.exercises.base import AnswerKind
from app.ui.theme import cell_font_size, text_font_size
from app.ui.widgets.braille_widgets import BrailleCellView, BrailleInput, BrailleStripView
from app.ui.widgets.exercise_view import ExerciseView

pytestmark = [pytest.mark.ui, pytest.mark.a11y]


@pytest.fixture(autouse=True)
def english_interface():
    """Install the English locale for these tests.

    The process-wide translator starts empty and only gains strings when a
    language is installed, which ``main`` does before it builds any widget.
    """
    from app.config.i18n import get_translator, set_translator

    previous = get_translator().language
    set_translator("en")
    yield
    set_translator(previous)


class TestAnnouncer:
    def test_it_keeps_the_message_for_a_screen_reader(self, qapp) -> None:
        announcer = Announcer()
        seen: list[str] = []
        announcer.announced.connect(seen.append)
        announcer.announce("Correct. Cell 1 2 5.")
        assert seen == ["Correct. Cell 1 2 5."]
        assert announcer.last_message == "Correct. Cell 1 2 5."
        assert announcer.region.text() == "Correct. Cell 1 2 5."

    def test_a_routine_message_remains_visible_for_assistive_technology(self, qapp) -> None:
        announcer = Announcer()
        announcer.announce("Lesson 2")
        assert announcer.message_visible is True
        assert announcer.region.text() == "Lesson 2"

    def test_a_visible_message_is_shown_and_still_announced(self, qapp) -> None:
        announcer = Announcer()
        announcer.announce("Try again", visible=True)
        assert announcer.message_visible is True

    def test_repeating_repeats(self, qapp) -> None:
        announcer = Announcer()
        seen: list[str] = []
        announcer.announced.connect(seen.append)
        announcer.announce("Cell 2 4")
        announcer.repeat()
        assert seen == ["Cell 2 4", "Cell 2 4"]

    def test_clearing_empties_the_region(self, qapp) -> None:
        announcer = Announcer()
        announcer.announce("Something")
        announcer.clear()
        assert announcer.last_message == ""
        assert announcer.region.text() == ""

    def test_a_message_is_collapsed_onto_one_line(self, qapp) -> None:
        announcer = Announcer()
        announcer.announce("  Well   done.\n\n  Cell 12.\n")
        assert announcer.last_message == "Well done. Cell 12."

    def test_the_live_region_is_labelled(self, qapp) -> None:
        announcer = Announcer()
        assert announcer.region.accessibleName()


class TestLabelHelpers:
    def test_a_label_gets_a_name_and_description(self, qapp) -> None:
        from PySide6.QtWidgets import QLabel

        label = accessible_label_for(QLabel(), "Cell 1 2 5", "the letter b")
        assert label.accessibleName() == "Cell 1 2 5"
        assert label.accessibleDescription() == "the letter b"

    def test_a_bare_braille_cell_falls_back_to_words(self) -> None:
        assert announceable("", "empty cell") == "empty cell"
        assert announceable("  1 2 5 ") == "1 2 5"


class TestBrailleCellView:
    def test_an_empty_cell_says_so(self, qapp) -> None:
        view = BrailleCellView()
        assert view.spoken() == "empty cell"
        assert view.accessibleName() == "empty cell"

    def test_dots_are_reported_in_order(self, qapp) -> None:
        view = BrailleCellView((5, 1, 2))
        assert view.dots() == (1, 2, 5)
        assert view.spoken() == "1 2 5"

    def test_an_eight_dot_cell_is_described_fully(self, qapp) -> None:
        view = BrailleCellView((1, 2, 3, 4, 5, 6, 7, 8))
        assert view.spoken() == "1 2 3 4 5 6 7 8"

    def test_setting_dots_updates_the_label(self, qapp) -> None:
        view = BrailleCellView((1))
        view.set_dots((2, 5))
        assert view.accessibleName() == "2 5"

    def test_it_has_a_size_that_leaves_room_for_dot_numbers(self, qapp) -> None:
        plain = BrailleCellView((1,), show_dots=False)
        numbered = BrailleCellView((1,), show_dots=True)
        assert numbered.sizeHint().height() > plain.sizeHint().height()

    def test_it_paints_without_error(self, qapp) -> None:
        from PySide6.QtGui import QPixmap

        view = BrailleCellView((1, 2, 3, 4, 5, 6, 7, 8))
        view.resize(view.sizeHint())
        pixmap = QPixmap(view.size())
        view.render(pixmap)
        assert not pixmap.isNull()


class TestBrailleStripView:
    def test_cells_are_kept_in_order(self, qapp) -> None:
        strip = BrailleStripView([(1,), (1, 2), (2, 5)])
        assert strip.cells() == ((1,), (1, 2), (2, 5))

    def test_a_gap_marks_a_word_break(self, qapp) -> None:
        strip = BrailleStripView([(1, 2), (), (1, 2, 4)])
        assert strip.cells()[1] == ()

    def test_the_strip_is_readable_as_a_sentence(self, qapp) -> None:
        strip = BrailleStripView([(1, 2), (2, 5)])
        assert strip.accessibleName() == "1 2 2 5"

    def test_an_empty_strip_says_nothing_is_shown(self, qapp) -> None:
        strip = BrailleStripView([])
        assert strip.accessibleName() == "no cells"


class TestBrailleInput:
    def test_it_starts_with_one_empty_cell(self, qapp) -> None:
        widget = BrailleInput()
        assert widget.cells() == [()]

    def test_digits_go_into_the_current_cell(self, qapp) -> None:
        widget = BrailleInput()
        widget.set_current_digits("12")
        assert widget.cells() == [(1, 2)]

    def test_going_back_drops_an_empty_trailing_cell(self, qapp) -> None:
        widget = BrailleInput()
        widget.set_current_digits("12")
        widget.next_cell()
        assert len(widget.cells()) == 2
        widget.previous_cell()
        assert widget.cells() == [(1, 2)]

    def test_going_back_clears_a_filled_cell(self, qapp) -> None:
        widget = BrailleInput()
        widget.set_current_digits("12")
        widget.previous_cell()
        assert widget.cells() == [()]

    def test_clearing_restarts_the_row(self, qapp) -> None:
        widget = BrailleInput()
        widget.set_current_digits("12")
        widget.next_cell()
        widget.set_current_digits("45")
        widget.clear()
        assert widget.cells() == [()]

    def test_each_cell_is_labelled_for_a_screen_reader(self, qapp) -> None:
        widget = BrailleInput()
        widget.set_current_digits("12")
        widget.next_cell()
        widget.set_current_digits("45")
        edits = widget.findChildren(type(widget._edits[0]))
        names = [edit.accessibleName() for edit in edits if edit.accessibleName()]
        assert any("Cell 1: 1 2" in name for name in names)
        assert any("Cell 2: 4 5" in name for name in names)

    def test_the_widget_tells_changes(self, qapp) -> None:
        widget = BrailleInput()
        seen: list[list] = []
        widget.cells_changed.connect(seen.append)
        widget.set_current_digits("1")
        assert seen[-1] == [(1,)]


class TestExerciseView:
    class _Stub:
        """The parts of an exercise the view touches."""

        def __init__(self, kind: str) -> None:
            self.answer_kind = kind
            self.question_key = "exercise.identify.identifyCell"
            self.question_args: dict[str, object] = {"dots": "1 2 5"}
            self.question_override = ""
            self.symbol = "b"
            self.text = "b"
            self.explanation = ""
            self.options = (("1 2", "1 2"), ("1 2 4", "1 2 4"))
            self._hints = ["dots 1 and 2", "dot 2 is on the right"]

        def solution_cells(self):
            return [(1, 2)]

        def hint(self, index: int = 0) -> str:
            if 0 <= index < len(self._hints):
                return self._hints[index]
            return ""

        @property
        def hint_count(self) -> int:
            return len(self._hints)

    def test_a_cell_exercise_collects_cells(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.CELLS))
        view._input.set_current_digits("12")
        assert view.current_answer() == [[1, 2]]

    def test_an_empty_cell_answer_is_not_reported_as_a_guess(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.CELLS))
        assert view.current_answer() == []

    def test_a_select_exercise_reports_the_chosen_value(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.SELECT))
        view._group.button(1).setChecked(True)
        assert view.current_answer() == "1 2 4"

    def test_a_select_exercise_shows_the_display_text(self, qapp) -> None:
        from PySide6.QtWidgets import QRadioButton

        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.SELECT))
        buttons = view.findChildren(QRadioButton)
        assert [button.text() for button in buttons] == ["1. 1 2", "2. 1 2 4"]

    def test_a_select_exercise_with_nothing_chosen_is_empty(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.SELECT))
        assert view.current_answer() == ""

    def test_a_text_exercise_reports_what_was_typed(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.TEXT))
        view._line.setText("apple")
        assert view.current_answer() == "apple"

    def test_the_question_is_translated_not_shown_as_a_key(self, qapp) -> None:
        from PySide6.QtWidgets import QLabel

        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.TEXT))
        question = self._Stub(AnswerKind.TEXT).question_key
        label = view.findChild(QLabel, "questionText")
        assert label is not None
        assert question not in label.text()
        assert "1 2 5" in label.text()
        assert label.accessibleName() == label.text()

    def test_a_supplied_question_replaces_the_translated_one(self, qapp) -> None:
        """A content file may write its own question when no translation key
        has anything to fill in.

        A foundational exercise names no symbol and no print text, so the
        translated question would read "Which letter uses dots …?" with the
        dots missing.  The verbatim ``question`` override must win, and the
        override must not leak into the answer widget.
        """
        from PySide6.QtWidgets import QLabel

        from app.config.i18n import get_translator

        stub = self._Stub(AnswerKind.TEXT)
        stub.question_override = "Which cell has dots 1 and 2?"
        view = ExerciseView(get_translator())
        view.show_exercise(stub)
        label = view.findChild(QLabel, "questionText")
        assert label is not None
        assert label.text() == "Which cell has dots 1 and 2?"
        assert label.accessibleName() == label.text()

    def test_hints_are_given_one_at_a_time_then_run_out(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.CELLS))
        assert view.next_hint() == "dots 1 and 2"
        assert view.next_hint() == "dot 2 is on the right"
        assert view.next_hint() == ""

    def test_showing_the_answer_fills_a_cell_input(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.CELLS))
        view.set_answer([[1, 2, 5]])
        assert view.current_answer() == [[1, 2, 5]]

    def test_showing_the_answer_selects_a_choice(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.SELECT))
        view.set_answer("1 2 4")
        assert view.current_answer() == "1 2 4"

    def test_showing_the_answer_fills_a_text_input(self, qapp) -> None:
        from app.config.i18n import get_translator

        view = ExerciseView(get_translator())
        view.show_exercise(self._Stub(AnswerKind.TEXT))
        view.set_answer("apple")
        assert view.current_answer() == "apple"

    def test_a_plain_string_option_is_accepted(self, qapp) -> None:
        from app.config.i18n import get_translator

        stub = self._Stub(AnswerKind.SELECT)
        stub.options = ("1 2", "1 2 4")
        view = ExerciseView(get_translator())
        view.show_exercise(stub)
        view._group.button(0).setChecked(True)
        assert view.current_answer() == "1 2"



class TestThemeClamps:
    class _Settings:
        def __init__(self, **values: object) -> None:
            self._values = values

        def get(self, key: str, default: object = None) -> object:
            return self._values.get(key, default)

    def test_a_normal_text_size_is_kept(self) -> None:
        assert text_font_size(self._Settings(font_size=14)) == 14

    def test_a_huge_text_size_is_reduced_to_a_limit(self) -> None:
        assert text_font_size(self._Settings(font_size=400)) == 28

    def test_a_nonsense_text_size_falls_back(self) -> None:
        assert text_font_size(self._Settings(font_size="big")) == 12

    def test_a_tiny_cell_size_is_raised_to_a_floor(self) -> None:
        assert cell_font_size(self._Settings(braille_font_size=2)) == 10

    def test_settings_are_optional(self) -> None:
        assert text_font_size(None) == 12
        assert cell_font_size(None) == 16
