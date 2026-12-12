"""Widgets for showing and entering Braille cells."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.utils.text import parse_dots

__all__ = [
    "BrailleCellView",
    "BrailleStripView",
    "BrailleInput",
    "as_cell",
    "dots_text",
    "spoken_dots",
    "parse_cell_spec",
]


def as_cell(value: object) -> tuple[int, ...]:
    """Coerce *value* into a sorted tuple of dot numbers.

    Callers reach this widget from several places: a standard entry carries a
    tuple, a document may hold ``"1 2 5"``, and a caller that wrote ``(1)``
    instead of ``((1,),)`` is easy to imagine.  Accepting all of them here means
    a mistake shows up as a sane cell rather than a crash in the middle of a
    lesson.
    """
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(sorted(parse_dots(value)))
    if isinstance(value, int):
        return (value,) if 1 <= value <= 8 else ()
    try:
        dots = tuple(sorted({int(dot) for dot in value}))  # type: ignore[union-attr]
    except TypeError:
        return ()
    return tuple(dot for dot in dots if 1 <= dot <= 8)


def dots_text(dots: object) -> str:
    """The conventional printed notation, ``1-2-5``, for on screen labels."""
    return "-".join(str(dot) for dot in as_cell(dots))


def spoken_dots(dots: object) -> str:
    """The form a screen reader should read: ``1 2 5``, spaces not dashes.

    A hyphen makes a screen reader announce "one dash two dash five", which is
    slower to follow than plain "one two five".
    """
    return " ".join(str(dot) for dot in as_cell(dots))



class BrailleCellView(QWidget):
    """Draw one cell and, optionally, its dot numbers.

    A Braille cell is meaningless read as a character, so the dot numbers are
    shown by default and the widget always carries an accessible name spelled
    out in words.  An eight dot cell is drawn with the two extra dots on a
    lower line, which is how computer Braille is shown.
    """

    def __init__(self, dots: object = (), *, show_dots: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dots = as_cell(dots)
        self._show_dots = show_dots
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.refresh()

    def dots(self) -> tuple[int, ...]:
        """The dot numbers in this cell."""
        return self._dots

    def set_dots(self, dots: object) -> None:
        """Replace the cell contents."""
        self._dots = as_cell(dots)
        self.refresh()

    def set_show_dots(self, show: bool) -> None:
        """Show or hide the dot numbers under the cell."""
        self._show_dots = bool(show)
        self.refresh()

    def refresh(self) -> None:
        """Recompute the size hint and the accessible description."""
        self.setAccessibleName(self.spoken())
        self.setAccessibleDescription(self.spoken())
        self.updateGeometry()
        self.update()

    def spoken(self) -> str:
        """The cell as a screen reader should say it."""
        if not self._dots:
            return "empty cell"
        return spoken_dots(self._dots)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        base = self._cell_size()
        extra = (base * 0.2) if self._is_extended() else 0
        return QSize(base, base + extra + (16 if self._show_dots else 0))

    def _is_extended(self) -> bool:
        return any(dot in (7, 8) for dot in self._dots)

    def _cell_size(self) -> int:
        font = QFont(self.font())
        return max(24, font.pointSize() * 2)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        size = self._cell_size()
        width = self.width() - 2
        label_height = 16 if self._show_dots else 0
        height = min(size, self.height() - label_height)
        extended = self._is_extended()

        colour = self.palette().color(self.foregroundRole())
        painter.setPen(QPen(colour, 1.5))
        painter.drawRoundedRect(1, 1, width - 2, height - 2, 4, 4)

        centre_x = 1 + (width - 2) / 2
        columns = (centre_x - width * 0.22, centre_x + width * 0.22)
        top = 1 + (height - 2) * 0.28
        bottom = 1 + (height - 2) * 0.72
        rows = [top, (top + bottom) / 2, bottom]
        if extended:
            rows.append(bottom + (bottom - top) * 0.5)
        radius = max(2.0, width * 0.09)

        for dot, (x, y) in _dot_positions(self._dots, columns, rows):
            filled = dot in self._dots
            painter.setBrush(colour if filled else Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(colour, 1.5))
            painter.drawEllipse(int(x - radius), int(y - radius), int(radius * 2), int(radius * 2))

        if self._show_dots:
            painter.setPen(QPen(colour))
            painter.drawText(0, height + 2, width + 2, 16, Qt.AlignmentFlag.AlignCenter, dots_text(self._dots))
        painter.end()


def _dot_positions(dots, columns, rows):
    """Yield ``(dot, (x, y))`` for each dot in a cell.

    ``columns`` holds the two x positions and ``rows`` the three y positions of
    a six dot cell, followed by a fourth y position for the extra line that dots
    7 and 8 occupy.  Dots 1, 2 and 3 are the left column top to bottom, 4, 5 and
    6 the right column, which is the standard layout every reader expects.
    """
    left, right = columns
    top, middle, bottom = rows[0], rows[1], rows[2]
    layout = {
        1: (left, top),
        2: (left, middle),
        3: (left, bottom),
        4: (right, top),
        5: (right, middle),
        6: (right, bottom),
    }
    for dot in (1, 2, 3, 4, 5, 6):
        if dot in dots:
            yield dot, layout[dot]
    extended = [dot for dot in (7, 8) if dot in dots]
    if not extended:
        return
    if len(rows) < 4:
        extra = bottom + (bottom - top) * 0.5
    else:
        extra = rows[3]
    spacing = (right - left) / 2 if extended else 0
    for index, dot in enumerate(extended):
        yield dot, (left + index * spacing, extra)


class BrailleStripView(QWidget):
    """A row of cells with a space between words.

    This is what the learner reads.  A blank cell is drawn as a gap, so word
    boundaries are visible without relying on colour.
    """

    def __init__(self, cells: object = (), *, show_dots: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._show_dots = show_dots
        self.set_cells(cells)

    def cells(self) -> tuple[tuple[int, ...], ...]:
        return tuple(self._cell_dots)

    def set_cells(self, cells: object) -> None:
        """Replace the strip contents."""
        self._cell_dots = [as_cell(cell) for cell in (cells or ())]
        self._rebuild()

    def set_show_dots(self, show: bool) -> None:
        self._show_dots = bool(show)
        self._rebuild()

    def _rebuild(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for cell in self._cell_dots:
            view = BrailleCellView(cell, show_dots=self._show_dots, parent=self)
            self._layout.addWidget(view)
        words = " ".join(
            spoken_dots(cell) for cell in self._cell_dots if cell
        )
        if not words:
            from app.config.i18n import get_translator
            words = get_translator().tr("braille.noCells")
        self.setAccessibleName(words)
        self.setAccessibleDescription(self.accessibleName())


class BrailleInput(QWidget):
    """Enter Braille cells one at a time.

    The learner types the dot numbers for a cell, presses the separator to move
    on, and can go back to change an earlier cell.  This is the one place where
    a screen reader user needs live feedback, so every change is announced and
    the whole row is exposed as a single labelled group.
    """

    cells_changed = Signal(list)

    def __init__(self, *, separator: str = "space", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edits: list[QLabel] = []
        self._values: list[tuple[int, ...]] = []
        self._separator = separator
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setSpacing(4)
        layout.addLayout(row)
        self._row = row
        self.setAccessibleName("Your cells")
        self._append_cell()

    def _append_cell(self, value: object = ()) -> QLabel:
        cell = as_cell(value)
        edit = QLabel(self._text(cell), self)
        edit.setObjectName("cellEdit")
        edit.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        # After the flags: setting them resets the focus policy, which took
        # every cell out of the Tab order, so the answer could not be reached
        # from the keyboard at all.
        edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        edit.setAccessibleName(f"Cell {len(self._values) + 1}: {spoken_dots(cell) if cell else 'empty'}")
        self._row.addWidget(edit)
        self._edits.append(edit)
        self._values.append(cell)
        return edit

    @staticmethod
    def _text(value: tuple[int, ...]) -> str:
        return dots_text(value) if value else "-"

    def cells(self) -> list[tuple[int, ...]]:
        """The cells entered so far."""
        return list(self._values)

    def clear(self) -> None:
        """Remove every cell and start again with one empty one."""
        self._values = []
        for edit in self._edits:
            edit.deleteLater()
        self._edits = []
        self._append_cell()
        self.cells_changed.emit(self.cells())

    def set_cells(self, cells: object) -> None:
        """Replace the contents, used when showing the correct answer."""
        self._values = []
        for edit in self._edits:
            edit.deleteLater()
        self._edits = []
        for cell in cells or ():
            self._append_cell(as_cell(cell))
        if not self._edits:
            self._append_cell()
        for edit, value in zip(self._edits, self._values):
            edit.setText(self._text(value))
        self.cells_changed.emit(self.cells())

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        key = event.key()
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.next_cell()
            return
        if key == Qt.Key.Key_Backspace:
            self.previous_cell()
            return
        if event.text().isdigit() and event.text():
            self.set_current_digits(event.text())
            return
        super().keyPressEvent(event)

    def set_current_digits(self, digits: str) -> None:
        """Add *digits* to the cell being edited."""
        if not self._edits:
            self._append_cell()
        current = self._values[-1]
        added = tuple(int(digit) for digit in digits if digit.isdigit())
        if not added:
            return
        self._values[-1] = tuple(sorted(set(current) | set(added)))
        self._refresh_current()

    def next_cell(self) -> None:
        """Move to a new cell."""
        self._append_cell()
        self.cells_changed.emit(self.cells())

    def previous_cell(self) -> None:
        """Drop the trailing empty cell, or clear the last real one."""
        if len(self._values) > 1 and not self._values[-1]:
            self._values.pop()
            edit = self._edits.pop()
            edit.deleteLater()
        elif self._values:
            self._values[-1] = ()
        self._refresh_current()

    def _refresh_current(self) -> None:
        if not self._edits:
            self._append_cell()
        for index, (edit, value) in enumerate(zip(self._edits, self._values), start=1):
            edit.setText(self._text(value))
            edit.setAccessibleName(f"Cell {index}: {spoken_dots(value) if value else 'empty'}")
        self.cells_changed.emit(self.cells())


def parse_cell_spec(text: str) -> tuple[int, ...]:
    """Parse a single cell written as dot numbers, for text entry fallbacks."""
    return parse_dots(text)
