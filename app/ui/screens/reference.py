"""The reference screen: browse the loaded standards data.

The reference screen is the one place in the application that is *supposed*
to show unverified rows, because a reviewer cannot check a mapping they
cannot see.  Two rules keep that honest:

* every row carries its verification status and its source, in text, in
  their own columns - never colour alone, and never a badge that a screen
  reader skips past;
* the banner states, for the rows actually on show, how many are not verified
  against a published source.

The filters let a reviewer narrow by language, standard, level, category and
status, which is how a conflict or a gap in one part of a standard gets
isolated instead of lost in a list of everything.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for
from app.standards.models import Verification
from app.ui.screens.base import Screen
from app.ui.widgets.braille_widgets import BrailleStripView, dots_text

__all__ = ["ReferenceScreen"]

#: Column order.  Status and Source are last so a reviewer reading across
#: meets the evidence last, next to the thing it is evidence for.  Braille and
#: Dots are both shown because a reviewer needs to check the cell a screen
#: reader will actually speak, not only the dot numbers behind it.
_COLUMNS = (
    "reference.columnStandard",
    "common.symbol",
    "common.name",
    "reference.columnLevel",
    "reference.columnCategory",
    "common.braille",
    "common.dots",
    "common.usage",
    "reference.columnStatus",
    "reference.columnSource",
)
_ROLE = Qt.ItemDataRole.UserRole
_MAX_ROWS = 500
_ALL = "reference.filterAll"

#: Status label keys, in the order the status filter offers them.
_STATUS_LABELS: dict[str, str] = {
    Verification.VERIFIED: "reference.verified",
    Verification.PROVISIONAL: "reference.provisional",
    Verification.PLACEHOLDER: "reference.placeholder",
    Verification.DEPRECATED: "reference.deprecated",
    Verification.CONFLICTING: "reference.conflicting",
}



class _ValueNames(dict):
    """Maps a table, level, category or standard id ("grade1", "ueb") to its translation key.

    Every value is mapped, so the lists never show an internal id; an id without
    a translation is shown as words ("new_topic" becomes "New topic").
    """

    def __contains__(self, value) -> bool:
        return True

    def __getitem__(self, value) -> str:
        return f"reference.value.{value}"

class ReferenceScreen(Screen):
    """Search the Braille tables of the standard for the learning language."""

    screen_id = "reference"

    def __init__(self, context, parent: QWidget | None = None) -> None:
        super().__init__(context, parent)
        self._standard = None
        self.build()

    def title(self) -> str:
        return self.tr("reference.title")

    def build(self) -> None:
        layout = self.layout()

        self._banner = QLabel(self)
        self._banner.setObjectName("referenceVerificationBanner")
        self._banner.setWordWrap(True)
        self._banner.setFrameShape(QFrame.Shape.StyledPanel)
        layout.addWidget(self._banner)

        controls = QHBoxLayout()
        self._table = self._combo("referenceTable", self.tr("reference.table"))
        self._table.currentTextChanged.connect(lambda _t: self._reload())
        controls.addWidget(QLabel(self.tr("reference.table"), self))
        controls.addWidget(self._table)

        self._search = QLineEdit(self)
        self._search.setObjectName("referenceSearch")
        self._search.setPlaceholderText(self.tr("reference.searchPlaceholder"))
        accessible_label_for(self._search, self.tr("common.search"), self.tr("reference.searchPlaceholder"))
        self._search.textChanged.connect(lambda _t: self._reload())
        controls.addWidget(self._search, 1)
        layout.addLayout(controls)

        layout.addLayout(self._build_filters())

        self._count = QLabel(self)
        self._count.setObjectName("referenceCount")
        layout.addWidget(self._count)

        self._table_view = QTableWidget(self)
        # Tab leaves the table; arrows move between its cells.
        self._table_view.setTabKeyNavigation(False)
        self._table_view.setObjectName("referenceTableView")
        self._table_view.setColumnCount(len(_COLUMNS))
        self._table_view.setHorizontalHeaderLabels([self.tr(key) for key in _COLUMNS])
        self._table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table_view.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table_view.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table_view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        accessible_label_for(self._table_view, self.tr("reference.title"))
        self._table_view.itemSelectionChanged.connect(self._show_cells)
        layout.addWidget(self._table_view, 1)

        self._cells = BrailleStripView(show_dots=True, parent=self)
        layout.addWidget(self._cells)

    def _build_filters(self) -> QGridLayout:
        """The language/standard/level/category/status filter row."""
        grid = QGridLayout()
        grid.setSpacing(8)
        self._language = self._combo("referenceFilterLanguage", self.tr("reference.filterLanguage"))
        self._standard_filter = self._combo(
            "referenceFilterStandard", self.tr("reference.filterStandard")
        )
        self._level = self._combo("referenceFilterLevel", self.tr("reference.filterLevel"))
        self._category = self._combo("referenceFilterCategory", self.tr("reference.filterCategory"))
        self._status = self._combo("referenceFilterStatus", self.tr("reference.filterStatus"))
        filters = (
            (0, 0, self._language, "reference.filterLanguage"),
            (0, 2, self._standard_filter, "reference.filterStandard"),
            (1, 0, self._level, "reference.filterLevel"),
            (1, 2, self._category, "reference.filterCategory"),
            (0, 4, self._status, "reference.filterStatus"),
        )
        for row, column, combo, key in filters:
            grid.addWidget(QLabel(self.tr(key), self), row, column)
            grid.addWidget(combo, row, column + 1)
        for combo in (self._language, self._standard_filter, self._level, self._category, self._status):
            combo.currentTextChanged.connect(lambda _t: self._reload())
        return grid

    def _combo(self, object_name: str, label: str) -> QComboBox:
        combo = QComboBox(self)
        combo.setObjectName(object_name)
        accessible_label_for(combo, label)
        return combo

    def became_active(self) -> None:
        self._open_standard()

    def retranslate(self) -> None:
        self._table_view.setHorizontalHeaderLabels([self.tr(key) for key in _COLUMNS])
        self._open_standard()
        self._reload()

    # ------------------------------------------------------------------ loading
    def _open_standard(self) -> None:
        language = self.context.language
        try:
            self._standard = self.context.registry.standard_for(language)
        except Exception:
            self._standard = None
            self._table_view.setRowCount(0)
            self._count.setText(self.tr("error.missingStandard"))
            self._count.setAccessibleName(self._count.text())
            return
        names = _ValueNames()
        self._fill_combo(self._table, [table.name for table in self._standard.iter_tables()], label_map=names)
        self._fill_combo(self._language, self._known_values("language"),
                         label_map={code: f"language.{code}" for code in ("en", "ar", "nemeth")})
        self._fill_combo(self._standard_filter, [self._standard.id], label_map=names)
        self._fill_combo(self._level, self._known_values("level", from_tables=True), label_map=names)
        self._fill_combo(self._category, self._known_values("category", from_tables=True), label_map=names)
        self._fill_combo(self._status, list(Verification.ALL), label_map=_STATUS_LABELS)
        self._reload()

    def _known_values(self, attribute: str, *, from_tables: bool = False) -> list[str]:
        """Distinct values of *attribute* across the dataset, in table order.

        When *from_tables* is set the value is resolved the way the filter row
        resolves it - the row's own, else its table's - so the filter can never
        offer a value that no row actually has.
        """
        seen: list[str] = []
        for table, entry in self._standard.iter_pairs():
            if from_tables:
                value = getattr(entry, attribute, "") or getattr(table, attribute, "") or ""
            else:
                value = getattr(entry, attribute, "") or ""
            if value and value not in seen:
                seen.append(value)
        return seen

    def _fill_combo(self, combo: QComboBox, values, *, label_map: dict[str, str] | None = None) -> None:
        """Repopulate *combo* with an "All" entry plus *values*."""
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(self.tr(_ALL), "")
        for value in values:
            label = self.tr(label_map[value]) if label_map is not None and value in label_map else str(value)
            if label.startswith("[") and label.endswith("]"):  # no translation: show words, not an id
                label = str(value).replace("_", " ").capitalize()
            combo.addItem(label, value)
        combo.blockSignals(False)

    # ------------------------------------------------------------------ filter
    def _selected(self, combo: QComboBox) -> str:
        data = combo.currentData()
        return str(data) if data is not None else ""

    def _entries_to_show(self, table_name: str, query: str):
        """The ``(table, entry)`` pairs matching the table, search box and filters.

        An empty search box means *browse*, not *find nothing*: a search is a
        filter, and with no filter the whole table should be listed.
        """
        if self._standard is None:
            return ()
        if query:
            pairs = list(
                self._standard.search_pairs(query, table=table_name or None, limit=_MAX_ROWS)
            )
        elif table_name:
            try:
                table = self._standard.table(table_name)
            except (KeyError, ValueError):
                return ()
            pairs = [(table, entry) for entry in table]
        else:
            pairs = list(self._standard.iter_pairs())
        return tuple(self._apply_filters(pairs))[:_MAX_ROWS]

    def _apply_filters(self, pairs):
        """Keep only the rows matching every active filter.

        Level and category are compared against the *effective* value - the
        row's own, falling back to its table's - because most rows leave them
        blank and inherit, and a filter that compared against the blank would
        silently match nothing.
        """
        language = self._selected(self._language)
        standard = self._selected(self._standard_filter)
        level = self._selected(self._level)
        category = self._selected(self._category)
        status = self._selected(self._status)
        result = []
        for table, entry in pairs:
            if language and entry.language != language:
                continue
            if standard and self._standard.id != standard:
                continue
            if level and (entry.level or (table.level if table else "")) != level:
                continue
            if category and (entry.category or (table.category if table else "")) != category:
                continue
            if status and entry.verification != status:
                continue
            result.append((table, entry))
        return result

    def _reload(self) -> None:
        if self._standard is None:
            return
        table_name = self._table.currentData() or ""
        query = self._search.text().strip()
        matches = self._entries_to_show(table_name, query)

        self._table_view.setRowCount(len(matches))
        for row_index, (table, entry) in enumerate(matches):
            level = entry.level or (table.level if table else "")
            category = entry.category or (table.category if table else "")
            values = (
                self._standard.id,
                entry.symbol or self.tr("reference.noSymbol"),
                entry.name or self.tr("reference.noDescription"),
                level,
                category,
                entry.braille_unicode or self.tr("reference.notUsable"),
                dots_text(entry.dots) if entry.dots else self.tr("reference.notUsable"),
                self._usage(entry),
                self._verification(entry.verification),
                entry.source_citation or self.tr("reference.noSource"),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(_ROLE, entry_cells(entry))
                item.setToolTip(entry.notes or entry.source_citation or "")
                self._table_view.setItem(row_index, column, item)

        text = self.tr("reference.resultsCount", count=len(matches))
        self._count.setText(text)
        self._count.setAccessibleName(text)
        self._cells.set_cells(())
        self._update_banner([entry for _table, entry in matches])

    def _show_cells(self) -> None:
        """Show the selected row's cells in the strip below the table.

        The raw cells are shown even when the row is not usable, because a
        reviewer has to be able to see what a placeholder or a conflicting row
        actually contains in order to judge it.  What the row may be *used
        for* is settled by the policy layer, not hidden here.
        """
        selected = self._table_view.selectedItems()
        if not selected:
            self._cells.set_cells(())
            return
        cells = selected[0].data(_ROLE) or ()
        self._cells.set_cells(tuple(tuple(cell) for cell in cells))

    def _update_banner(self, matches) -> None:
        """Warn when the rows on show are not all verified against a source.

        The banner counts the rows actually displayed rather than asserting
        something about the whole standard, because a search result is what the
        learner is about to read.  It is hidden when everything shown has been
        checked, so a verified table is not permanently badged.
        """
        total = len(matches)
        unverified = sum(1 for entry in matches if not entry.is_official)
        if total and unverified == 0:
            self._banner.setText(self.tr("reference.allVerified", count=total))
        elif unverified:
            self._banner.setText(
                self.tr("reference.unverifiedSample", count=unverified, total=total)
            )
        else:
            self._banner.setText("")
        self._banner.setVisible(bool(self._banner.text()))
        self._banner.setAccessibleName(self._banner.text())

    def _usage(self, entry) -> str:
        """The one-line description shown in the Usage column.

        The description is a full sentence, which is too long for a table cell,
        so it is trimmed to its first sentence.  A multi-cell entry is called
        out because the dots column only shows the first cell's pattern.
        """
        if not entry.is_usable:
            return self.tr("reference.notUsable")
        if len(entry.cells) > 1:
            return self.tr("reference.multiCell", count=len(entry.cells))
        description = (entry.description or entry.name or "").strip()
        head = description.split(". ")[0].strip()
        return head or self.tr("reference.noDescription")

    def _verification(self, verification: str) -> str:
        return self.tr(_STATUS_LABELS.get(verification, "reference.provisional"))


def entry_cells(entry) -> tuple[tuple[int, ...], ...]:
    """The cells recorded for *entry*, or an empty tuple when it has none.

    Blocked rows keep whatever cells the data carries.  Hiding them would make
    a placeholder or a conflicting row unreviewable, and the Reference screen
    shows the status alongside, so the reviewer always sees what the row is.
    """
    return tuple(tuple(cell) for cell in (entry.cells or ()))
