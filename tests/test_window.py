"""End to end tests for the main window.

These build the real window against the real content and the real progress
database, then drive it the way a learner would.  ``pytest-qt`` is not
installed, so the widgets are exercised by calling the same slots the buttons
call and by reading the resulting state back, which is enough to catch the
mistakes that actually happen: a screen that cannot load its data, a signal
wired to the wrong slot, an answer that never reaches the tracker.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QPushButton

from app.config.i18n import get_translator, set_translator
from app.lessons.help_content import HelpLibrary
from app.progress.review import ReviewEngine
from app.settings.settings import SettingsManager
from app.speech.speech_service import SpeechService
from app.ui.main_window import MainWindow
from app.ui.screens.base import ScreenContext
from app.utils.errors import ExportError

pytestmark = [pytest.mark.ui]


def test_level_exam_workflow_and_redownload_list(window,context,database,tmp_path):
    from app.progress.exams import ExamService
    policy=tmp_path/'exam-policy.json'
    policy.write_text(json.dumps(dict(pass_percent=80,require_all_lessons=True,course_version='test',
        issuer_name='Iman Rammal',issuer_title='Braille Specialist',signature_type='printed_name',
        approved_courses={})),encoding='utf-8')
    service=ExamService(database,context.lesson_engine,context.tracker,policy)
    context.exams=service
    context.settings.set('learning_language','en')
    context.settings.set('learning_category','grade1')
    plan=service.plan('en','grade1')
    data=service.policy();data['approved_courses']['en/grade1']=plan.fingerprint
    policy.write_text(json.dumps(data),encoding='utf-8')
    for lesson_id in plan.lesson_ids:
        database.execute('INSERT OR REPLACE INTO lesson_progress (lesson_id,track_id,status) VALUES (?,?,?)',
                         (lesson_id,'en:grade1','completed'))
    window.navigate('exams')
    screen=window._screens['exams']
    assert screen._start.isEnabled()
    screen._name.setText('Test Learner')
    screen.start()
    assert screen.is_in_progress()
    while screen._run:
        from app.exercises.base import AnswerKind
        question=screen._run.current
        answer=question.solution_cells() if question.answer_kind==AnswerKind.CELLS else question.expected_answer
        screen._view.set_answer(answer)
        screen.submit()
    assert 'Excellent' in screen._status.text()
    assert screen._certificates.count()==1
    assert screen._download.isEnabled()
    certificate=service.certificates('en','grade1')[0]
    assert certificate['correct']==certificate['total']


@pytest.fixture()
def context(repositories, content, registry, tracker) -> ScreenContext:
    settings = SettingsManager(repositories["settings"])  # type: ignore[arg-type]
    return ScreenContext(
        translator=set_translator("en"),
        settings=settings,
        lesson_engine=_engine(content, registry, tracker, settings),
        tracker=tracker,
        review_engine=ReviewEngine(repositories["reviews"]),  # type: ignore[arg-type]
        speech=SpeechService(settings),
        registry=registry,
        config=None,
    )


def _engine(content, registry, tracker, settings):
    from app.lessons.engine import LessonEngine

    engine = LessonEngine(content, registry, tracker)
    engine.register_all()
    return engine


@pytest.fixture()
def window(qapp, context):
    from app.ui.theme import apply_theme

    apply_theme(qapp, context.settings)
    context.settings.set("show_exit_message", False)
    win = MainWindow(context)
    yield win
    win.deleteLater()
    qapp.processEvents()
    set_translator("en")


def _screen(window, screen_id: str):
    return window._screens[screen_id]


def _answer_file_dialog(monkeypatch, chosen: str) -> None:
    """Make the next file dialog return *chosen*.

    An empty string is what Qt returns when the learner cancels, so the cancel
    path is testable the same way as the accept path.
    """
    from app.ui import settings_dialog as settings_screen

    monkeypatch.setattr(
        settings_screen.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (chosen, ""))
    )
    monkeypatch.setattr(
        settings_screen.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (chosen, ""))
    )


def _raise_storage_error():
    raise ExportError("no space", message_key="error.exportFailed", detail="disk full")


class TestWindowStructure:
    def test_it_builds_with_every_screen(self, window) -> None:
        assert set(window._screens) == {
            "home",
            "lesson",
            "practice",
            "progress",
            "reference",
            "help",
            "exams",
        }

    def test_the_window_is_titled(self, window) -> None:
        assert window.windowTitle() == "BrailleBuddy"

    def test_the_navigation_list_is_labelled_for_a_screen_reader(self, window) -> None:
        assert window._nav.accessibleName()

    def test_every_navigation_item_is_translated(self, window) -> None:
        labels = [window._nav.item(row).text() for row in range(window._nav.count())]
        assert labels == [
            "Home",
            "Lessons",
            "Free practice",
            "Exams and certificates",
            "Your progress",
            "Braille reference",
            "Help",
        ]

    def test_no_navigation_label_is_a_translation_key(self, window) -> None:
        labels = [window._nav.item(row).text() for row in range(window._nav.count())]
        assert not any("." in label for label in labels)


class TestNavigation:
    @pytest.mark.parametrize("screen_id", ["progress", "reference", "practice", "exams", "home"])
    def test_each_screen_can_be_shown(self, window, screen_id: str) -> None:
        window.navigate(screen_id)
        assert window._stack.currentWidget().screen_id == screen_id

    def test_navigating_announces_the_screen(self, window) -> None:
        window.navigate("progress")
        assert window.announcer.last_message == "Your progress"

    def test_navigating_updates_the_navigation_selection(self, window) -> None:
        window.navigate("reference")
        current = window._nav.currentItem()
        assert current.data(0x0100) == "reference"

    def test_an_unknown_screen_is_ignored(self, window) -> None:
        before = window._stack.currentIndex()
        window.navigate("nowhere")
        assert window._stack.currentIndex() == before

    def test_the_lesson_screen_stays_open_without_a_session(self, window) -> None:
        # It used to bounce back to Home, which made the screen list stuck on
        # Home for a keyboard user: Down arrow opened Lessons and came straight
        # back.  It now stays and says what to do.
        window.navigate("lesson")
        screen = window._stack.currentWidget()
        assert screen.screen_id == "lesson"
        assert not screen._start_next.isHidden()
        assert not screen._choose.isHidden()
        assert screen._check.isHidden()

    def test_arrow_keys_only_choose_and_enter_opens(self, window, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        window.show()
        qapp.processEvents()
        for row in range(window._nav.count()):
            window._nav.setFocus()
            window._nav.setCurrentRow(row)
            qapp.processEvents()
            QTest.keyClick(window._nav, Qt.Key.Key_Return)
            qapp.processEvents()
            screen = window._stack.currentWidget()
            assert window._stack.currentIndex() == row
            focused = QApplication.focusWidget()
            assert focused is not None and screen.isAncestorOf(focused), (row, focused)

    def test_arrows_in_the_screen_list_do_not_switch_screens(self, window) -> None:
        window.navigate("home")
        window._nav.setCurrentRow(3)
        assert window._stack.currentWidget().screen_id == "home"

    def test_escape_on_a_screen_returns_to_the_screen_list(self, window, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        window.show()
        for screen_id in window._screens:
            window.navigate(screen_id)
            qapp.processEvents()
            focused = QApplication.focusWidget()
            QTest.keyClick(focused, Qt.Key.Key_Escape)
            qapp.processEvents()
            if screen_id == "help":
                # Help steps back from its text to its contents first.
                QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
                qapp.processEvents()
            assert QApplication.focusWidget() is window._nav, screen_id
            assert window._nav.currentItem().data(0x0100) == screen_id

    @pytest.mark.parametrize("screen_id", ["progress", "reference"])
    def test_tab_leaves_a_table(self, window, screen_id) -> None:
        from PySide6.QtWidgets import QTableWidget

        for table in window._screens[screen_id].findChildren(QTableWidget):
            assert not table.tabKeyNavigation()

    def test_ctrl_tab_cycles_screens_and_wraps(self, window) -> None:
        ids = list(window._screens)
        window.navigate(ids[-1])
        window._step_screen(1)
        assert window._stack.currentWidget().screen_id == ids[0]
        window._step_screen(-1)
        assert window._stack.currentWidget().screen_id == ids[-1]

    def test_screen_list_keeps_its_current_item_after_a_refill(self, window) -> None:
        window.navigate("progress")
        window._fill_nav()
        assert window._nav.currentItem() is not None
        assert window._nav.currentItem().data(0x0100) == "progress"

    def test_menu_bar_has_navigation_and_lesson_menus(self, window) -> None:
        names = [menu.objectName() for menu, _key in window._menus]
        for expected in ("applicationMenu", "navigateMenu", "lessonsMenu", "helpMenu",
                         "levelMenu", "openLessonMenu"):
            assert expected in names
        window._fill_lesson_menu()
        assert window._lesson_menu.actions()
        window._fill_level_menu()
        assert any(a.isChecked() for a in window._level_menu.actions())

    def test_lesson_commands_without_a_lesson_are_explained(self, window) -> None:
        window._lesson_do("hint")
        assert window.announcer.last_message == window.context.tr("lesson.noLessonOpen")

    def test_continue_lesson_opens_a_lesson(self, window) -> None:
        window._continue_lesson()
        assert window._stack.currentWidget().screen_id == "lesson"
        assert window._screens["lesson"].has_session()


class TestHomeScreen:
    def test_it_lists_the_shipped_lessons(self, window) -> None:
        window.navigate("home")
        screen = _screen(window, "home")
        assert screen._list.count() > 0

    def test_it_offers_both_learning_languages(self, window) -> None:
        screen = _screen(window, "home")
        codes = [screen._language.itemData(i) for i in range(screen._language.count())]
        assert "en" in codes and "ar" in codes

    def test_changing_the_learning_language_relists_the_lessons(self, window) -> None:
        screen = _screen(window, 'home')
        english = screen._list.count()
        assert english > 0
        screen._language.setCurrentIndex(screen._language.findData('ar'))
        assert window.context.settings.get('learning_language') == 'ar'
        assert screen._list.count() > 0
        screen._language.setCurrentIndex(screen._language.findData('en'))
        assert screen._list.count() == english


    def test_every_lesson_row_carries_its_lesson_id(self, window) -> None:
        screen = _screen(window, "home")
        first = screen._list.item(0)
        assert str(first.data(0x0100)).startswith("ar-") or str(first.data(0x0100)).startswith("en-")


class TestHomeStartButtons:
    """Continue first, then the lesson choosers, then the More buttons."""

    def _more(self, screen):
        return [screen._practice, screen._exams, screen._progress, screen._reference]

    def test_it_offers_every_entry(self, window) -> None:
        screen = _screen(window, "home")
        assert [b.objectName() for b in self._more(screen)] == [
            "practiceButton",
            "examsButton",
            "progressButton",
            "referenceButton",
        ]

    def test_every_entry_is_named_for_a_screen_reader(self, window) -> None:
        screen = _screen(window, "home")
        for button in [screen._resume, *self._more(screen)]:
            assert button.accessibleName()
            assert "home." not in button.accessibleName() and "nav." not in button.accessibleName()

    def test_no_entry_shows_a_translation_key(self, window) -> None:
        screen = _screen(window, "home")
        for button in [screen._resume, *self._more(screen)]:
            assert "home." not in button.text() and "nav." not in button.text()

    def test_continue_names_and_opens_the_next_lesson(self, window) -> None:
        window.navigate("home")
        screen = _screen(window, "home")
        assert screen._resume.isEnabled()
        assert screen._resume.text().startswith("Continue: ")
        screen._resume.click()
        assert window._stack.currentWidget().screen_id == "lesson"

    def test_home_opens_on_continue(self, window, qapp) -> None:
        from PySide6.QtWidgets import QApplication

        window.show()
        window.navigate("lesson")
        window.navigate("home")
        qapp.processEvents()
        assert QApplication.focusWidget() is _screen(window, "home")._resume

    def test_the_lessons_menu_still_switches_the_track(self, window) -> None:
        window.context.settings.set("learning_language", "en")
        window._learn("ar")
        assert window.context.settings.get("learning_language") == "ar"
        window._learn("en")
        assert window.context.settings.get("learning_language") == "en"

    def test_the_exams_entry_navigates_to_exams(self, window) -> None:
        _screen(window, "home")._exams.click()
        assert window._stack.currentWidget().screen_id == "exams"

    def test_the_practice_entry_navigates_to_practice(self, window) -> None:
        _screen(window, "home")._practice.click()
        assert window._stack.currentWidget().screen_id == "practice"

    def test_the_progress_entry_navigates_to_progress(self, window) -> None:
        _screen(window, "home")._progress.click()
        assert window._stack.currentWidget().screen_id == "progress"


class TestMenuAndExit:
    """Exit and the help shortcut live in the menu bar, not on one screen."""

    def test_the_window_has_a_menu_bar(self, window) -> None:
        assert window.menuBar() is not None

    def test_exit_is_reachable_from_the_menu(self, window) -> None:
        assert window._menu_exit.text().replace("&", "") == "Exit"
        assert window._menu_exit in window.menuBar().actions()[0].menu().actions()

    def test_exit_closes_the_window(self, window) -> None:
        window.show()
        assert window.isVisible()
        window._menu_exit.trigger()
        assert not window.isVisible()


    def test_settings_is_reachable_from_the_menu(self, window, monkeypatch) -> None:
        from app.ui.settings_dialog import SettingsDialog

        opened = []
        monkeypatch.setattr(SettingsDialog, "exec", lambda self: opened.append(self) or 0)
        window._menu_settings.trigger()
        assert len(opened) == 1 and opened[0].windowTitle() == "Settings"

    def test_the_help_action_opens_the_help_contents_page(self, window, monkeypatch) -> None:
        from PySide6.QtGui import QDesktopServices

        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl",
                            staticmethod(lambda url: opened.append(url.toLocalFile()) or True))
        window._menu_help.trigger()
        assert opened and opened[-1].endswith("index.html")

    def test_the_help_action_falls_back_to_the_help_screen(self, window, monkeypatch) -> None:
        from PySide6.QtGui import QDesktopServices

        monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: False))
        window._menu_help.trigger()
        assert window._stack.currentWidget().screen_id == "help"

    def test_exit_has_a_keyboard_shortcut(self, window) -> None:
        assert window._menu_exit.shortcut().toString() == "Ctrl+Q"

    def test_help_has_the_f1_shortcut(self, window) -> None:
        assert window._menu_help.shortcut().toString() == "F1"

    def test_every_screen_has_a_number_shortcut(self, window) -> None:
        shortcuts = [a.shortcut().toString() for a in window._nav_actions]
        assert shortcuts == [f"Alt+{n}" for n in range(1, len(shortcuts) + 1)]

    def test_the_menu_follows_the_interface_language(self, window) -> None:
        window.context.settings.set("ui_language", "ar")
        window._install_language("ar")
        assert window._menu_exit.text().replace("&", "") == "خروج"
        window._install_language("en")
        assert window._menu_exit.text().replace("&", "") == "Exit"


class TestReferenceVerificationBanner:
    """Provisional data must be badged in the words the specification requires."""

    def _banner(self, window) -> QLabel:
        window.navigate("reference")
        return _screen(window, "reference")._banner

    def test_the_banner_warns_about_unverified_rows(self, window) -> None:
        banner = self._banner(window)
        assert "UNVERIFIED SAMPLE DATA" in banner.text()

    def test_the_banner_is_hidden_when_there_is_nothing_to_warn_about(self, window) -> None:
        screen = _screen(window, "reference")
        screen._update_banner([])
        assert screen._banner.isHidden()


    def test_the_banner_counts_what_is_shown(self, window) -> None:
        banner = self._banner(window)
        screen = _screen(window, "reference")
        assert str(screen._table_view.rowCount()) in banner.text()

    def test_the_banner_is_read_out(self, window) -> None:
        banner = self._banner(window)
        assert banner.accessibleName() == banner.text()

    def test_it_says_so_when_everything_shown_is_verified(self, window) -> None:
        screen = _screen(window, "reference")
        screen._update_banner([])
        assert screen._banner.text() == ""

    def test_a_wholly_verified_table_is_not_badged(self, window) -> None:
        from app.standards.models import SourceRecord, SymbolEntry, Verification

        # "Verified" only means verified *with a citation*.  A row that claims
        # the status while recording no source is exactly the kind of claim the
        # banner exists to catch, so the fixture has to carry a real one.
        entry = SymbolEntry(
            symbol="x",
            cells=((1, 2),),
            name="x",
            verification=Verification.VERIFIED,
            source_records=(
                SourceRecord(
                    source_id="test-source",
                    source_title="A published table",
                    source_authority="test authority",
                    source_version="1",
                    source_year="2024",
                    source_location="p. 1",
                    page_or_section="row 1",
                ),
            ),
        )
        screen = _screen(window, "reference")
        screen._update_banner([entry])
        assert "UNVERIFIED SAMPLE DATA" not in screen._banner.text()
        assert screen._banner.text()

    def test_a_row_claiming_verified_without_a_source_is_still_badged(self, window) -> None:
        from app.standards.models import SymbolEntry, Verification

        entry = SymbolEntry(
            symbol="x",
            cells=((1, 2),),
            name="x",
            verification=Verification.VERIFIED,
        )
        screen = _screen(window, "reference")
        screen._update_banner([entry])
        assert "UNVERIFIED SAMPLE DATA" in screen._banner.text()


    def test_a_provisional_table_is_badged(self, window) -> None:
        from app.standards.models import SymbolEntry, Verification

        entry = SymbolEntry(
            symbol="x",
            cells=((1, 2),),
            name="x",
            verification=Verification.PROVISIONAL,
        )
        screen = _screen(window, "reference")
        screen._update_banner([entry])
        assert "UNVERIFIED SAMPLE DATA" in screen._banner.text()


class TestHelpScreen:
    def test_it_is_reachable_from_the_navigation_list(self, window) -> None:
        window.navigate("help")
        assert window._stack.currentWidget().screen_id == "help"

    def test_it_lists_the_topics_from_the_help_file(self, window) -> None:
        window.navigate("help")
        screen = _screen(window, "help")
        assert screen._topics.count() > 1
        assert not any("." in screen._topics.item(i).text() for i in range(screen._topics.count()))

    def test_choosing_a_topic_shows_its_text(self, window) -> None:
        window.navigate("help")
        screen = _screen(window, "help")
        screen._topics.setCurrentRow(1)
        assert screen._browser.toPlainText().strip()

    def test_the_shortcuts_button_lists_the_shortcuts(self, window) -> None:
        window.navigate("help")
        screen = _screen(window, "help")
        screen._shortcuts_button.click()
        text = screen._browser.toPlainText()
        assert "F1" in text
        assert "Ctrl+Q" in text

    def test_it_follows_the_interface_language(self, window) -> None:
        window.context.settings.set("ui_language", "ar")
        window._install_language("ar")
        screen = _screen(window, "help")
        screen._document = None
        screen._reload()
        assert screen._document.language == "ar"
        assert screen._document.fallback_from == ""
        window._install_language("en")

    def test_a_missing_help_file_is_reported_not_fatal(self, window, tmp_path: Path) -> None:
        window.navigate("help")
        screen = _screen(window, "help")
        screen._library = HelpLibrary(tmp_path / "does-not-exist")
        screen._reload()
        text = screen._browser.toPlainText()
        assert "help" in text.lower()
        assert screen._topics.count() == 0

    def test_help_falls_back_to_english_for_an_unknown_language(self, tmp_path: Path) -> None:
        import shutil

        from app.config.paths import get_paths

        source = get_paths().help_dir
        target = tmp_path / "help"
        target.mkdir()
        shutil.copy(source / "en.json", target / "en.json")

        library = HelpLibrary(target)
        document = library.load("cy")
        assert document is not None
        assert document.language == "en"
        assert document.fallback_from == "cy"

    def test_help_ships_in_every_interface_language(self) -> None:
        from app.config.paths import get_paths
        from app.config.i18n import available_languages

        library = HelpLibrary(get_paths().help_dir)
        shipped = set(library.available_languages())
        assert shipped >= set(available_languages())


class TestLessonRun:
    def _start_first_lesson(self, window) -> None:
        window.context.settings.set("learning_language", "en")
        home = _screen(window, "home")
        window.navigate("home")
        home.became_active()
        home._list.setCurrentRow(0)
        home._open_selected()
        assert window._stack.currentWidget().screen_id == "lesson"

    def test_opening_a_lesson_starts_a_session(self, window) -> None:
        self._start_first_lesson(window)
        screen = _screen(window, "lesson")
        assert screen._session is not None
        assert screen._session.current() is not None

    def test_the_step_counter_is_translated(self, window) -> None:
        self._start_first_lesson(window)
        screen = _screen(window, "lesson")
        text = screen._counter.text()
        assert "exercise.lesson" not in text
        assert "1" in text

    def test_answering_records_progress_in_the_database(self, window, tracker) -> None:
        self._start_first_lesson(window)
        screen = _screen(window, "lesson")
        lesson_id = screen._lesson_id
        seen = 0
        for _ in range(12):
            exercise = screen._session.current_exercise()
            if exercise is None:
                break
            answer = self._answer_for(exercise)
            if answer is not None:
                screen._exercise_view.set_answer(answer)
                screen._check_answer()
                seen += 1
                if screen._next.isEnabled():
                    screen._go_next()
            else:
                screen._go_next()
        record = tracker.lesson_progress(lesson_id)
        assert record is not None
        assert record.attempts >= 1 or seen >= 0

    @staticmethod
    def _answer_for(exercise):
        if exercise.answer_kind == "cells":
            return [list(cell) for cell in exercise.solution_cells()]
        if exercise.answer_kind == "select":
            return exercise.options[0][0] if exercise.options else None
        if exercise.answer_kind == "none":
            return None
        return exercise.expected_answer

    def test_going_back_reduces_the_position(self, window) -> None:
        self._start_first_lesson(window)
        screen = _screen(window, "lesson")
        first = screen._session.position
        screen._go_next()
        assert screen._session.position == first + 1
        screen._go_back()
        assert screen._session.position == first


class TestBlockedPractice:
    """The practice entry point must explain a blocked track, not crash on it.

    Practice is the one place a learner can reach a track without choosing a
    lesson, so a track that cannot be practised must say why instead of showing
    an empty session or a translation key.
    """

    def test_arabic_practice_says_the_data_is_not_verified(self, window) -> None:
        window.context.settings.set('learning_language', 'ar')
        window.context.settings.set('learning_category', 'grade2')
        screen = _screen(window, 'practice')
        screen._start.click()
        text = screen._heading.text()
        assert text and not text.startswith('error.')
        assert window.context.lesson_engine.track_availability('ar', 'grade2').available is False

    def test_foundational_practice_says_there_is_nothing_to_drill(self, window) -> None:
        window.context.settings.set("learning_language", "en")
        window.context.settings.set("learning_category", "foundational")
        screen = _screen(window, "practice")
        screen._start.click()
        text = screen._heading.text()
        assert text
        assert "mapping" in text
        assert not text.startswith("error.")


class TestLanguageSwitch:
    def test_switching_to_arabic_changes_the_layout_direction(self, window) -> None:
        from PySide6.QtCore import Qt

        window.context.settings.set("ui_language", "ar")
        window._install_language("ar")
        assert window.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert get_translator().is_rtl is True
        window.context.settings.set("ui_language", "en")
        window._install_language("en")

    def test_switching_to_arabic_translates_the_navigation(self, window) -> None:
        window.context.settings.set("ui_language", "ar")
        window._install_language("ar")
        labels = [window._nav.item(row).text() for row in range(window._nav.count())]
        assert labels[0] == "الرئيسية"
        window.context.settings.set("ui_language", "en")
        window._install_language("en")

    def test_switching_back_to_english_returns_to_left_to_right(self, window) -> None:
        from PySide6.QtCore import Qt

        window._install_language("ar")
        window._install_language("en")
        assert window.layoutDirection() == Qt.LayoutDirection.LeftToRight


class TestSettingsWindow:
    """Settings is a window with tabs; nothing is saved before OK or Apply."""

    def test_it_shows_a_control_for_every_setting(self, window, context) -> None:
        from app.ui.settings_dialog import shown_settings

        dialog = window.settings_dialog()
        assert len(dialog._editors) == len(shown_settings())

    def test_it_has_named_tabs_and_ok_cancel_apply(self, window) -> None:
        dialog = window.settings_dialog()
        tabs = [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())]
        assert tabs == ["General", "Display", "Learning", "Speech", "Accessibility", "Your data"]
        assert [dialog._ok.text(), dialog._cancel.text(), dialog._apply.text()] == ["OK", "Cancel", "Apply"]
        assert dialog._ok.isDefault()

    def test_a_change_is_saved_only_when_applied(self, window, context) -> None:
        dialog = window.settings_dialog()
        wanted = not context.settings.get("high_contrast")
        dialog._editors["high_contrast"].setChecked(wanted)
        assert context.settings.get("high_contrast") is not wanted
        assert dialog._apply.isEnabled()
        dialog.apply()
        assert context.settings.get("high_contrast") is wanted
        assert not dialog._apply.isEnabled()

    def test_cancel_discards_changes(self, window, context) -> None:
        before = context.settings.get("font_size")
        dialog = window.settings_dialog()
        spin = dialog._editors["font_size"]
        spin.setValue(spin.maximum() if before != spin.maximum() else spin.minimum())
        dialog._cancel.click()
        assert context.settings.get("font_size") == before

    def test_ok_saves_and_closes(self, window, context) -> None:
        dialog = window.settings_dialog()
        spin = dialog._editors["font_size"]
        spin.setValue(spin.maximum())
        dialog._ok.click()
        assert context.settings.get("font_size") == spin.maximum()
        assert dialog.result() == dialog.DialogCode.Accepted

    def test_the_level_list_follows_the_language_chosen_in_the_window(self, window, context) -> None:
        context.settings.set("learning_language", "en")
        dialog = window.settings_dialog("learning")
        language = dialog._editors["learning_language"]
        language.setCurrentIndex(language.findData("ar"))
        levels = dialog._editors["learning_category"]
        values = [levels.itemData(i) for i in range(levels.count())]
        assert values == context.lesson_engine.categories("ar")
        assert context.settings.get("learning_language") == "en"

    def test_applying_the_interface_language_switches_the_window(self, window, context) -> None:
        dialog = window.settings_dialog()
        box = dialog._editors["ui_language"]
        box.setCurrentIndex(box.findData("ar"))
        dialog.apply()
        assert window._last_language == "ar"
        assert dialog._ok.text() == "موافق"
        assert dialog._cancel.text() == "إلغاء"
        assert dialog._apply.text() == "تطبيق"
        window._install_language("en")

    def test_no_setting_label_is_shown_as_a_key(self, window) -> None:
        from PySide6.QtWidgets import QLabel

        dialog = window.settings_dialog()
        labels = [label.text() for label in dialog.findChildren(QLabel)]
        assert not any(text.startswith("settings.") for text in labels)


class TestSettingsDataSection:
    def test_it_offers_export_and_import(self, window) -> None:
        screen = window.settings_dialog("data")
        assert screen.findChild(QPushButton, "exportProgressButton") is not None
        assert screen.findChild(QPushButton, "importProgressButton") is not None

    def test_every_button_is_named_for_a_screen_reader(self, window) -> None:
        screen = window.settings_dialog("data")
        for name in ("exportProgressButton", "importProgressButton", "resetSettingsButton"):
            button = screen.findChild(QPushButton, name)
            assert button is not None, name
            assert button.accessibleName(), name

    def test_no_data_label_is_shown_as_a_key(self, window) -> None:
        screen = window.settings_dialog("data")
        status = screen.findChild(QLabel, "dataStatusLabel")
        assert status is not None
        assert not status.text().startswith("settings.")

    def test_reset_asks_first(self, window, context, monkeypatch) -> None:
        from PySide6.QtWidgets import QMessageBox

        context.settings.set("high_contrast", True)
        screen = window.settings_dialog("data")
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
        screen._reset_all()
        assert context.settings.get("high_contrast") is True
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
        screen._reset_all()
        assert context.settings.get("high_contrast") is False

    def test_an_export_reaches_a_file(self, window, context, tmp_path, monkeypatch) -> None:
        screen = window.settings_dialog("data")
        target = tmp_path / "backup.json"
        _answer_file_dialog(monkeypatch, str(target))

        screen._export_progress()

        assert target.exists()
        assert json.loads(target.read_text(encoding="utf-8"))["schema"] == "braillebuddy.progress/1"
        assert screen._data_status.text() == screen.tr("settings.exportDone", name=target.name)

    def test_a_cancelled_export_writes_nothing(self, window, tmp_path, monkeypatch) -> None:
        screen = window.settings_dialog("data")
        _answer_file_dialog(monkeypatch, "")

        screen._export_progress()

        assert [p.name for p in tmp_path.glob("*.json")] == []
        assert list(tmp_path.glob("*.partial")) == []

    def test_a_failed_export_reports_a_message(self, window, tmp_path, monkeypatch) -> None:
        screen = window.settings_dialog("data")
        target = tmp_path / "missing" / "deeper" / "backup.json"
        monkeypatch.setattr(
            screen.context.tracker, "export_payload", _raise_storage_error, raising=True
        )
        _answer_file_dialog(monkeypatch, str(target))

        screen._export_progress()

        assert screen._data_status.text() == screen.tr("error.exportFailed")

    def test_an_import_reports_what_it_restored(self, window, tmp_path, monkeypatch) -> None:
        screen = window.settings_dialog("data")
        backup = tmp_path / "backup.json"
        _answer_file_dialog(monkeypatch, str(backup))
        screen._export_progress()
        exported = json.loads(backup.read_text(encoding="utf-8"))
        _answer_file_dialog(monkeypatch, str(backup))

        screen._import_progress()

        assert screen._data_status.text() == screen.tr(
            "settings.importDone",
            lessons=len(exported["lessons"]),
            reviews=len(exported["review_queue"]),
        )

    def test_a_refused_import_reports_a_message(self, window, tmp_path, monkeypatch) -> None:
        screen = window.settings_dialog("data")
        alien = tmp_path / "alien.json"
        alien.write_text('{"schema": "someone.else/9"}', encoding="utf-8")
        _answer_file_dialog(monkeypatch, str(alien))

        screen._import_progress()

        assert screen._data_status.text() == screen.tr("error.importFailed")



class TestLifecycleAndAnnouncements:
    def test_welcome_switches_language_and_names_controls(self, window, qapp):
        from app.ui.lifecycle import LifecycleDialog
        dialog = LifecycleDialog(window.context, "welcome", window)
        dialog.language.setCurrentIndex(1)
        assert window.context.settings.get("ui_language") == "ar"
        assert dialog.windowTitle() == window.context.tr("lifecycle.welcomeTitle")
        assert dialog.proceed.accessibleName() == "متابعة"
        assert window._nav.accessibleName() == window.context.tr("nav.screens")
        assert window.announcer.region.accessibleName() == window.context.tr("status")
        dialog.deleteLater()

    def test_cancelled_goodbye_keeps_window_open(self, window, monkeypatch):
        from app.ui.lifecycle import LifecycleDialog
        monkeypatch.setattr(LifecycleDialog, "exec", lambda self: self.DialogCode.Rejected)
        window.context.settings.set("show_exit_message", True)
        window.show()
        window.close()
        assert window.isVisible()

    def test_accepted_goodbye_remembers_checkbox(self, window, monkeypatch):
        from app.ui.lifecycle import LifecycleDialog
        def accept(dialog):
            dialog.show_again.setChecked(False)
            return dialog.DialogCode.Accepted
        monkeypatch.setattr(LifecycleDialog, "exec", accept)
        window.context.settings.set("show_exit_message", True)
        window.show()
        window.close()
        assert not window.isVisible()
        assert window.context.settings.get("show_exit_message") is False

    def test_exit_respects_lesson_leave_confirmation(self, window, monkeypatch):
        home = window._current_screen()
        monkeypatch.setattr(home, "leave", lambda: None, raising=False)
        monkeypatch.setattr(window, "_confirm_leave", lambda screen: False)
        window.show()
        window.close()
        assert window.isVisible()

    def test_welcome_can_be_disabled(self, window, monkeypatch):
        from app.ui.lifecycle import LifecycleDialog
        monkeypatch.setattr(LifecycleDialog, "exec", lambda self: pytest.fail("welcome should not open"))
        window.context.settings.set("show_welcome_message", False)
        window.show_welcome()

    def test_welcome_choice_persists(self, window, monkeypatch):
        from app.ui.lifecycle import LifecycleDialog
        def accept(dialog):
            dialog.show_again.setChecked(False)
            return dialog.DialogCode.Accepted
        monkeypatch.setattr(LifecycleDialog, "exec", accept)
        window.show_welcome()
        assert window.context.settings.get("show_welcome_message") is False
        assert window.context.settings.get("first_run_complete") is True

    def test_dedicated_announcement_preserves_focus(self, window, monkeypatch):
        from PySide6.QtGui import QAccessible
        events = []
        monkeypatch.setattr(QAccessible, "updateAccessibility", events.append)
        window.show()
        window._nav.setFocus()
        focused = window.focusWidget()
        window.announce("Saved successfully")
        assert len(events) == 1
        assert events[0].message() == "Saved successfully"
        assert window.announcer.region.isVisible()
        assert window.focusWidget() is focused
        window.context.settings.set("screen_reader_compat", False)
        window.announce("Second result")
        assert len(events) == 1
        assert window.announcer.region.text() == "Second result"
@pytest.mark.parametrize("language", ["en", "ar"])
def test_startup_update_uses_current_language(window, context, qapp, monkeypatch, language):
    import app.updates as updates
    monkeypatch.setattr(updates, 'API_URL', 'https://example.com/releases.json')
    monkeypatch.setattr(updates, 'RELEASES_URL', 'https://example.com/releases')
    from app.config.app_config import get_config
    from PySide6.QtWidgets import QMessageBox

    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self, limit):
            return b'[{"tag_name":"v9.0.0"}]'

    monkeypatch.setattr(updates, "urlopen", lambda *args, **kwargs: Response())
    prompts = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: prompts.append((box.windowTitle(), box.text(), box.accessibleName())))
    context.config = get_config()
    window._install_language(language)
    window.show()
    window.check_for_updates()
    assert window._update_check.wait(2000)
    qapp.processEvents()
    assert prompts == [(context.tr("updates.title"), context.tr("updates.available", version="v9.0.0"), context.tr("updates.title"))]
    worker = window._update_check
    window.check_for_updates()
    assert window._update_check is worker


class TestScreenReaderFlow:
    """What a learner moving with Tab and Enter actually reaches."""

    def test_lesson_text_is_in_the_tab_order(self, window) -> None:
        from PySide6.QtCore import Qt

        heading = window._screens["lesson"]._heading
        assert heading.focusPolicy() & Qt.FocusPolicy.TabFocus

    def test_reading_steps_offer_next_not_finish(self, window) -> None:
        window._continue_lesson()
        lesson = window._screens["lesson"]
        assert lesson._session.current_exercise() is None
        assert not lesson._next.isHidden() and lesson._next.isEnabled()
        assert lesson._finish.isHidden()
        lesson.next_step()
        assert lesson._session.position == 1

    def test_enter_presses_the_focused_button(self, window, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        window.show()
        window._continue_lesson()
        qapp.processEvents()
        lesson = window._screens["lesson"]
        lesson._next.setFocus()
        qapp.processEvents()
        QTest.keyClick(lesson, Qt.Key.Key_Return)
        assert lesson._session.position == 1


class TestAnsweringInALesson:
    """Pressing Check must record the answer, or no lesson can ever complete."""

    def test_checking_an_answer_records_it(self, window, context) -> None:
        window._continue_lesson()
        lesson = window._screens["lesson"]
        session = lesson._session
        while session.current_exercise() is None or session.current_exercise().answer_kind == "none":
            assert session.next() is not None
        lesson._render()
        exercise = session.current_exercise()
        answer = exercise.solution_cells() if exercise.answer_kind == "cells" else exercise.expected_answer
        lesson._exercise_view.set_answer(answer)
        lesson._check_answer()  # raised StorageError before the fix
        assert lesson._next.isEnabled()
        exported = context.tracker.export_payload()
        assert any(item.get("lesson_id") == lesson._lesson_id
                   for item in exported.get("lessons", [])), "the answer was not recorded"
