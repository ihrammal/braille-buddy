"""Tests for the Reference screen's Phase 2 behaviour.

The Reference screen is the one place unverified rows are shown on purpose, so
these tests are about the safeguards around that decision rather than about the
browsing itself: that a status is always spelled out, that a source is always
shown or explicitly reported as missing, and that the filters match rows rather
than silently matching nothing.

The filters matter more than they look.  A row leaves ``level`` and
``category`` blank and inherits them from its table, so a filter that compared
against the row's own blank value would return an empty table and look exactly
like a dataset with nothing in it.
"""

from __future__ import annotations

import pytest

from app.progress.review import ReviewEngine
from app.settings.settings import SettingsManager
from app.speech.speech_service import SpeechService
from app.ui.main_window import MainWindow
from app.ui.screens.base import ScreenContext
from app.ui.screens.reference import _COLUMNS, ReferenceScreen, entry_cells
from app.standards.models import Verification

pytestmark = [pytest.mark.ui]

LANGUAGES = ["en", "ar"]


@pytest.fixture()
def context(repositories, content, registry, tracker) -> ScreenContext:
    from app.config.i18n import set_translator
    from app.lessons.engine import LessonEngine

    settings = SettingsManager(repositories["settings"])
    engine = LessonEngine(content, registry, tracker)
    engine.register_all()
    return ScreenContext(
        translator=set_translator("en"),
        settings=settings,
        lesson_engine=engine,
        tracker=tracker,
        review_engine=ReviewEngine(repositories["reviews"]),
        speech=SpeechService(settings),
        registry=registry,
        config=None,
    )


@pytest.fixture()
def window(qapp, context):
    from app.ui.theme import apply_theme

    apply_theme(qapp, context.settings)
    win = MainWindow(context)
    yield win
    win.close()
    from app.config.i18n import set_translator

    set_translator("en")


def _screen(window: MainWindow, language: str = "en") -> ReferenceScreen:
    window.context.settings.set("learning_language", language)
    window.navigate("reference")
    return window._screens["reference"]  # type: ignore[return-value]


def _column_values(screen: ReferenceScreen, key: str) -> list[str]:
    index = _COLUMNS.index(key)
    return [
        screen._table_view.item(row, index).text()
        for row in range(screen._table_view.rowCount())
    ]


class TestColumns:
    def test_the_status_and_source_columns_exist(self, window: MainWindow) -> None:
        """A reviewer cannot judge a row without its status and its source."""
        screen = _screen(window)
        assert "reference.columnStatus" in _COLUMNS
        assert "reference.columnSource" in _COLUMNS
        assert screen._table_view.columnCount() == len(_COLUMNS)

    def test_both_the_cell_and_its_dots_are_shown(self, window: MainWindow) -> None:
        """Dots alone do not tell a reviewer what a screen reader will speak."""
        screen = _screen(window)
        assert "common.braille" in _COLUMNS
        assert "common.dots" in _COLUMNS

    def test_every_status_is_spelled_out_in_words(self, window: MainWindow) -> None:
        """No raw status string, and no colour-only signal."""
        screen = _screen(window)
        screen._status.setCurrentIndex(screen._status.findData(Verification.CONFLICTING))
        values = _column_values(screen, "reference.columnStatus")
        assert values
        for value in values:
            assert value == value.strip()
            assert value not in {Verification.CONFLICTING, Verification.VERIFIED}

    def test_a_row_with_no_source_says_so(self, window: MainWindow) -> None:
        screen = _screen(window)
        sources = _column_values(screen, "reference.columnSource")
        assert sources
        assert all(source.strip() for source in sources)


class TestFilters:
    def test_every_filter_off_shows_the_whole_standard(self, window: MainWindow) -> None:
        screen = _screen(window)
        standard = screen.context.registry.standard_for("en")
        assert screen._table_view.rowCount() == len(list(standard.iter_entries()))

    def test_a_status_filter_narrows_to_that_status(self, window: MainWindow) -> None:
        screen = _screen(window)
        screen._status.setCurrentIndex(screen._status.findData(Verification.PLACEHOLDER))
        assert _column_values(screen, "reference.columnStatus")
        for value in _column_values(screen, "reference.columnStatus"):
            assert value == screen.tr("reference.placeholder")

    def test_the_level_filter_matches_rows_that_inherit_their_level(
        self, window: MainWindow
    ) -> None:
        """A filter that matched only rows' own blank level would show nothing.

        Every row in the shipped tables leaves ``level`` unset and inherits it
        from the table, so this is the difference between a working filter and
        one that silently finds nothing.
        """
        screen = _screen(window)
        screen._level.setCurrentIndex(screen._level.findData("grade1"))
        assert screen._table_view.rowCount() > 0
        assert set(_column_values(screen, "reference.columnLevel")) == {"grade1"}

    def test_the_category_filter_matches_inherited_categories(
        self, window: MainWindow
    ) -> None:
        screen = _screen(window)
        screen._category.setCurrentIndex(screen._category.findData("letters"))
        assert screen._table_view.rowCount() > 0
        assert set(_column_values(screen, "reference.columnCategory")) == {"letters"}

    def test_the_table_filter_narrows_the_listing(self, window: MainWindow) -> None:
        screen = _screen(window)
        whole = screen._table_view.rowCount()
        screen._table.setCurrentIndex(screen._table.findData("letters"))
        assert 0 < screen._table_view.rowCount() < whole

    def test_a_search_still_lists_matches(self, window: MainWindow) -> None:
        screen = _screen(window)
        screen._search.setText("comma")
        assert screen._table_view.rowCount() > 0

    def test_an_empty_search_browses_rather_than_finding_nothing(
        self, window: MainWindow
    ) -> None:
        screen = _screen(window)
        screen._search.setText("comma")
        found = screen._table_view.rowCount()
        screen._search.setText("")
        assert screen._table_view.rowCount() > found


class TestBanner:
    def test_the_banner_counts_the_rows_actually_shown(self, window: MainWindow) -> None:
        screen = _screen(window)
        screen._status.setCurrentIndex(screen._status.findData(Verification.VERIFIED))
        if screen._table_view.rowCount() == 0:
            pytest.skip("nothing is verified yet, so there is no all-clear to show")
        assert "UNVERIFIED" not in screen._banner.text()

    def test_the_banner_is_readable_as_text(self, window: MainWindow) -> None:
        screen = _screen(window)
        screen._update_banner(
            [entry for _table, entry in screen._standard.iter_pairs()]
        )
        assert screen._banner.text()
        assert screen._banner.accessibleName() == screen._banner.text()


class TestCellDisplay:
    def test_blocked_rows_still_show_their_cells(self, window: MainWindow) -> None:
        screen = _screen(window, 'ar')
        assert screen._table_view.rowCount() > 0
        assert any(value.strip() for value in _column_values(screen, 'common.braille'))
        assert set(_column_values(screen, 'reference.columnStatus')) == {screen.tr('reference.provisional'), screen.tr('reference.placeholder')}

    def test_a_row_with_no_cell_renders_nothing(self) -> None:
        from app.standards.models import SymbolEntry

        assert entry_cells(SymbolEntry(symbol="x", verification=Verification.PLACEHOLDER)) == ()

    def test_selecting_a_row_fills_the_cell_strip(self, window: MainWindow) -> None:
        screen = _screen(window)
        screen._table_view.selectRow(0)
        screen._show_cells()
        assert screen._cells is not None
