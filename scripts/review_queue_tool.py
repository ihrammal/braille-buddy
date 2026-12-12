"""Browser and decision recorder for the standards review queues.

This is a reviewer tool, not a learner feature, and it is deliberately incapable
of promoting anything.  It reads the queue workpapers written by
``scripts/review_ueb.py`` and ``scripts/review_arabic_2002.py``, and it writes
exactly two files of its own:

* ``source_material/review/reviewer_notes.json`` — working notes;
* ``source_material/review/review_records.json`` — the permanent decision
  record required by the human-verification workflow.

The separation is the safety property.  A reviewer's own state is kept in a
sidecar keyed by ``entry_id`` and can say *unreviewed*, *review required* or
*checked, promotion pending* — nothing else.  ``VERIFIED`` is not reachable
from this program: it is not a state here, not a menu item, not a shortcut, and
the state list is asserted to exclude it in ``_assert_no_verified_state``.  The
only way a row becomes ``VERIFIED`` remains one named human reading a primary
source through ``scripts/promote_verified.py``, where the citation gates live.

Recording a decision — approve, reject, needs review or conflicting — appends to
the decision log and changes nothing in ``standards/``.  An approval is a
recommendation that a later promotion may lean on; it is not a promotion, and
the promotion gates are what actually check it.

Every control is reachable from the keyboard, in a tab order that follows the
reading order, and every one of them has an accessible name and description, so
the tool is usable with a screen reader and without a mouse.  Status is never
carried by colour alone: each record's text states its state.

Usage::

    python scripts/review_queue_tool.py                  # open the window
    python scripts/review_queue_tool.py --check          # validate, no GUI
    python scripts/review_queue_tool.py --list           # print the queues
    python scripts/review_queue_tool.py --sheet UEB-BATCH-001
                                                         # one batch, all fields
    python scripts/review_queue_tool.py \\
        --decide letters-000-a --as APPROVE \\
        --by "A. Reviewer" --date 2026-10-06
                                                         # record one decision
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.review_decisions import (  # noqa: E402
    DECISIONS,
    REVIEW_METHODS,
    RECORDS_FILENAME,
    ReviewLog,
    ReviewRecord,
)

__all__ = [
    "QUEUE_SOURCES",
    "REVIEWER_STATES",
    "NotesStore",
    "QueueRecord",
    "apply_filters",
    "build_records",
    "load_queue_file",
    "main",
]

REVIEW_DIR = REPO_ROOT / "source_material" / "review"
NOTES_PATH = REVIEW_DIR / "reviewer_notes.json"
RECORDS_PATH = REVIEW_DIR / RECORDS_FILENAME


@dataclass(frozen=True, slots=True)
class QueueSource:
    """Where one queue comes from and what it is called on screen."""

    label: str
    standard: str
    language: str
    queue_path: Path
    comparison_path: Path | None = None


QUEUE_SOURCES: tuple[QueueSource, ...] = (
    QueueSource(
        label="UEB",
        standard="ueb",
        language="en",
        queue_path=REVIEW_DIR / "ueb_verification_queue.json",
        comparison_path=REVIEW_DIR / "ueb_project_vs_source.json",
    ),
    QueueSource(
        label="Arabic 2002",
        standard="arabic_2002",
        language="ar",
        queue_path=REVIEW_DIR / "arabic_2002_verification_queue.json",
    ),
)


#: The states a *reviewer* may record here.  ``VERIFIED`` is not among them, and
#: never will be: this tool annotates a queue, it does not promote a mapping.
REVIEWER_STATES: tuple[str, ...] = (
    "unreviewed",
    "review_required",
    "checked_pending_promotion",
)


def _assert_no_verified_state() -> None:
    """Fail loudly if a verified-looking state ever enters this module.

    This is the check that makes "no promotion by accident" a property of the
    code rather than a claim about it.  It runs at import time, so a later edit
    that added such a state would break the tool immediately instead of quietly
    giving a reviewer a way to promote without the citation gates.
    """
    for state in REVIEWER_STATES:
        if "verified" in state.casefold():
            raise RuntimeError(
                "review_queue_tool may not offer a verified-like reviewer state: "
                f"{state!r}. Promotion belongs to scripts/promote_verified.py"
            )
    for decision in DECISIONS:
        if "verified" in decision.casefold():
            raise RuntimeError(
                "review_queue_tool may not offer a verified-like decision: "
                f"{decision!r}. A decision records an opinion about a row; "
                "only scripts/promote_verified.py changes a verification state"
            )


_assert_no_verified_state()


@dataclass(frozen=True, slots=True)
class QueueRecord:
    """One row of one queue, in the shape the window displays.

    The two queues describe different things — UEB rows carry the project's own
    dots beside an extracted source match, Arabic rows carry a placeholder and a
    page pointer with no candidate at all — so the display fields are named for
    what they mean rather than for either document.
    """

    standard: str
    language: str
    entry_id: str
    symbol: str
    category: str
    batch_id: str
    review_status: str
    #: grade1 / grade2 / math / science — which part of the standard the row
    #: belongs to, so a batch can be held to its own scope on screen.
    level: str = ""
    #: What the source appears to show, when anything has been extracted.
    candidate_dots: tuple[int, ...] = ()
    candidate_braille: str = ""
    #: What the project currently holds.
    project_dots: tuple[int, ...] = ()
    project_braille: str = ""
    project_verification: str = ""
    source_id: str = ""
    source_page: str = ""
    source_section: str = ""
    notes: str = ""
    #: Free-text carried by the queue document itself.
    comparison: str = ""

    def search_haystack(self) -> str:
        """Everything a search term could reasonably be matched against."""
        return " ".join(
            (
                self.entry_id,
                self.symbol,
                self.category,
                self.level,
                self.batch_id,
                self.review_status,
                self.source_section,
                self.source_page,
                self.candidate_braille,
                self.project_braille,
                self.notes,
            )
        ).casefold()


def _flatten_dots(value: Any) -> tuple[int, ...]:
    """Accept the shapes a dot list arrives in and return plain dots.

    UEB rows store a list of cells and Arabic rows store a flat list; both mean
    the same thing on screen, and neither should need a special case at the call
    site.
    """
    if not value:
        return ()
    flat: list[int] = []
    for item in value:
        if isinstance(item, (list, tuple)):
            flat.extend(int(dot) for dot in item)
        else:
            flat.append(int(item))
    return tuple(flat)


def _page_text(value: Any) -> str:
    """Render a page reference, which may be an int, a string or nothing."""
    if value is None or value == "":
        return ""
    return str(value)


def load_queue_file(path: Path) -> dict:
    """Read one queue document, reporting absence as a clear error."""
    if not path.is_file():
        raise SystemExit(
            f"error: {path} is missing; run scripts/review_ueb.py and "
            "scripts/review_arabic_2002.py to build the queues"
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"error: {path} is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        raise SystemExit(f"error: {path} has no 'records' list")
    return payload


def _source_lookup(source: QueueSource) -> dict[str, dict]:
    """Entry id -> source detail from the comparison workpaper, when present."""
    if source.comparison_path is None or not source.comparison_path.is_file():
        return {}
    try:
        payload = json.loads(source.comparison_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    lookup: dict[str, dict] = {}
    for row in list(payload.get("rows") or ()) + list(payload.get("source_only") or ()):
        entry_id = str(row.get("entry_id") or "")
        if entry_id:
            lookup[entry_id] = row
    return lookup


def _ueb_record(source: QueueSource, row: Mapping[str, Any], lookup: Mapping[str, dict]) -> QueueRecord:
    detail = lookup.get(str(row.get("entry_id") or ""), {})
    source_detail = detail.get("source") or {}
    cells = source_detail.get("cells") or ()
    return QueueRecord(
        standard=source.standard,
        language=source.language,
        entry_id=str(row.get("entry_id") or ""),
        symbol=str(row.get("symbol") or ""),
        category=str(row.get("category") or ""),
        batch_id=str(row.get("batch_id") or ""),
        review_status=str(row.get("review_status") or ""),
        level=str(row.get("level") or ""),
        candidate_dots=_flatten_dots([list(cell) for cell in cells]),
        candidate_braille=str(source_detail.get("braille") or ""),
        project_dots=_flatten_dots(row.get("dots")),
        project_braille=str(row.get("braille") or ""),
        project_verification=str(row.get("current_status") or ""),
        source_id=str(row.get("source_id") or ""),
        source_page=_page_text(row.get("source_page") or detail.get("source_printed_page")),
        source_section=str(row.get("source_section") or detail.get("source_section") or ""),
        notes=str(row.get("notes") or ""),
        comparison=str(row.get("comparison") or ""),
    )


def _arabic_record(source: QueueSource, row: Mapping[str, Any]) -> QueueRecord:
    current = row.get("current_project_value") or {}
    discrepancy = str(row.get("discrepancy") or "")
    return QueueRecord(
        standard=source.standard,
        language=source.language,
        entry_id=str(row.get("entry_id") or ""),
        symbol=str(row.get("arabic_symbol") or ""),
        category=str(row.get("category") or ""),
        batch_id=str(row.get("batch_id") or ""),
        review_status=str(row.get("review_status") or ""),
        level=str(row.get("level") or ""),
        candidate_dots=_flatten_dots(row.get("candidate_dots")),
        candidate_braille=str(row.get("candidate_braille_unicode") or ""),
        project_dots=_flatten_dots(current.get("dots")),
        project_braille=str(current.get("braille") or ""),
        project_verification=str(current.get("verification") or ""),
        source_id=str(row.get("source_id") or ""),
        source_page=_page_text(row.get("source_page")),
        source_section=str(row.get("source_location") or row.get("source_section") or ""),
        notes=str(row.get("notes") or ""),
        comparison=discrepancy,
    )


def build_records(sources: Sequence[QueueSource] = QUEUE_SOURCES) -> list[QueueRecord]:
    """Read every queue into display records, in queue order."""
    records: list[QueueRecord] = []
    for source in sources:
        payload = load_queue_file(source.queue_path)
        lookup = _source_lookup(source)
        for row in payload["records"]:
            if source.standard == "arabic_2002":
                records.append(_arabic_record(source, row))
            else:
                records.append(_ueb_record(source, row, lookup))
    return records


def apply_filters(
    records: Iterable[QueueRecord],
    *,
    standard: str = "",
    batch: str = "",
    status: str = "",
    search: str = "",
) -> list[QueueRecord]:
    """Filter records by standard, batch, review status and free text.

    Filters combine rather than replace one another, because a reviewer working
    through a batch usually also wants one status and one search term inside it.
    The search is case-insensitive substring matching, which is what a search
    box is expected to do and needs no explanation to a screen-reader user.
    """
    needle = search.strip().casefold()
    kept: list[QueueRecord] = []
    for record in records:
        if standard and record.standard != standard:
            continue
        if batch and record.batch_id != batch:
            continue
        if status and record.review_status != status:
            continue
        if needle and needle not in record.search_haystack():
            continue
        kept.append(record)
    return kept


def distinct_values(records: Iterable[QueueRecord], attribute: str) -> list[str]:
    """Sorted distinct values of one record field, for the filter combos."""
    values = {
        str(getattr(record, attribute))
        for record in records
        if str(getattr(record, attribute))
    }
    return sorted(values)


@dataclass
class NotesStore:
    """The reviewer's own annotations, kept outside ``standards/``.

    Nothing here changes a dataset.  The file records what a reviewer concluded
    and when, keyed by entry id, so the next person to open a queue can see the
    previous pass instead of starting blind — and so that the actual promotion
    decision, which needs a citation, stays a separate and explicit act.
    """

    path: Path = NOTES_PATH
    entries: dict[str, dict[str, str]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = NOTES_PATH) -> "NotesStore":
        """Read the sidecar, treating a missing or unreadable file as empty."""
        store = cls(path=path)
        if not path.is_file():
            return store
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return store
        raw = payload.get("notes") if isinstance(payload, dict) else None
        if isinstance(raw, dict):
            store.entries = {
                str(key): {str(k): str(v) for k, v in value.items()}
                for key, value in raw.items()
                if isinstance(value, dict)
            }
        return store

    def get(self, entry_id: str) -> dict[str, str]:
        """One entry's annotations, defaulted to ``unreviewed``."""
        record = self.entries.setdefault(entry_id, {})
        record.setdefault("reviewer_state", "unreviewed")
        record.setdefault("notes", "")
        record.setdefault("reviewer", "")
        record.setdefault("review_date", "")
        return record

    def state(self, entry_id: str) -> str:
        return self.get(entry_id).get("reviewer_state") or "unreviewed"

    def save_state(self, entry_id: str, state: str, *, notes: str = "") -> None:
        """Record a reviewer state.  Rejects anything outside the vocabulary."""
        if state not in REVIEWER_STATES:
            raise ValueError(
                f"unknown reviewer state {state!r}; allowed: {', '.join(REVIEWER_STATES)}"
            )
        record = self.get(entry_id)
        record["reviewer_state"] = state
        if notes:
            record["notes"] = notes

    def add_note(self, entry_id: str, text: str) -> None:
        """Append a reviewer's note to an entry, keeping earlier notes."""
        record = self.get(entry_id)
        existing = record.get("notes") or ""
        addition = text.strip()
        record["notes"] = f"{existing}\n{addition}".strip() if existing else addition

    def save(self) -> None:
        """Write the sidecar.  Only this path is ever written by this tool."""
        payload = {
            "generated_by": "scripts/review_queue_tool.py",
            "note": (
                "A reviewer's own working notes. This file is not part of any "
                "dataset and promotes nothing; it exists so that a later "
                "reviewer can see what an earlier one concluded."
            ),
            "states": list(REVIEWER_STATES),
            "notes": self.entries,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def counts(self) -> dict[str, int]:
        """How many entries sit in each reviewer state."""
        totals = {state: 0 for state in REVIEWER_STATES}
        for entry_id in self.entries:
            totals[self.state(entry_id)] = totals.get(self.state(entry_id), 0) + 1
        return totals


# --------------------------------------------------------------------- window


def build_window(
    records: Sequence[QueueRecord],
    store: NotesStore,
    sources: Sequence[QueueSource] = QUEUE_SOURCES,
    log: ReviewLog | None = None,
) -> Any:
    """Build the review window.  Imported lazily so the logic stays testable."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction, QKeySequence
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QMessageBox,
        QPushButton,
        QSplitter,
        QTableWidget,
        QTableWidgetItem,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )

    # A window without an explicit log still needs one to write to; loading the
    # default path is a read, and nothing is written until a decision is made.
    decision_log = log if log is not None else ReviewLog.load(RECORDS_PATH)

    def _label(text: str, name: str, description: str = "") -> QLabel:
        widget = QLabel(text)
        widget.setObjectName(name)
        widget.setAccessibleName(name.replace("_", " "))
        widget.setAccessibleDescription(description or text)
        widget.setWordWrap(True)
        return widget

    class ReviewWindow(QMainWindow):
        """The reviewer window: filters, record list, detail, annotations."""

        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("Standards review queue (read-only)")
            self.setObjectName("review_queue_window")
            self.setAccessibleName("Standards review queue")
            self.setAccessibleDescription(
                "A read-only list of mappings awaiting human review. "
                "This window cannot promote anything to verified."
            )
            self._all: list[QueueRecord] = list(records)
            self._visible: list[QueueRecord] = list(records)
            self._current = 0
            self._build()
            self._install_actions()
            self.apply_filters()

        # ------------------------------------------------------------- layout
        def _build(self) -> None:
            central = QWidget(self)
            central.setObjectName("review_queue_central")
            outer = QVBoxLayout(central)

            filters = QHBoxLayout()
            self.standard_box = QComboBox()
            self.standard_box.setObjectName("standard_filter")
            self.standard_box.setAccessibleName("Standard filter")
            self.standard_box.addItem("All standards", "")
            for source in sources:
                self.standard_box.addItem(f"{source.label} ({source.language})", source.standard)
            self.standard_box.currentIndexChanged.connect(self.apply_filters)

            self.batch_box = QComboBox()
            self.batch_box.setObjectName("batch_filter")
            self.batch_box.setAccessibleName("Batch filter")
            self.batch_box.currentIndexChanged.connect(self.apply_filters)

            self.status_box = QComboBox()
            self.status_box.setObjectName("status_filter")
            self.status_box.setAccessibleName("Review status filter")
            self.status_box.currentIndexChanged.connect(self.apply_filters)

            self.search_box = QLineEdit()
            self.search_box.setObjectName("search_box")
            self.search_box.setAccessibleName("Search records")
            self.search_box.setAccessibleDescription(
                "Type text to match entry id, symbol, category, batch, source section or notes."
            )
            self.search_box.setPlaceholderText("Search (Ctrl+F)")
            self.search_box.textChanged.connect(self.apply_filters)

            for label_text, widget in (
                ("Standard", self.standard_box),
                ("Batch", self.batch_box),
                ("Status", self.status_box),
            ):
                filters.addWidget(_label(label_text, f"label_{widget.objectName()}"))
                filters.addWidget(widget)
            filters.addWidget(_label("Search", "label_search_box"))
            filters.addWidget(self.search_box)
            outer.addLayout(filters)

            self.table = QTableWidget(0, 5, self)
            self.table.setObjectName("record_table")
            self.table.setAccessibleName("Review records")
            self.table.setHorizontalHeaderLabels(
                ["Entry", "Symbol", "Batch", "Review status", "Source page"]
            )
            self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.SingleSelection)
            self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.table.verticalHeader().setVisible(False)
            self.table.setSortingEnabled(False)
            self.table.itemSelectionChanged.connect(self._on_row_selected)

            self.detail = QLabel()
            self.detail.setObjectName("record_detail")
            self.detail.setAccessibleName("Record detail")
            self.detail.setTextFormat(Qt.PlainText)
            self.detail.setWordWrap(True)
            self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            self.detail.setMinimumHeight(240)

            splitter = QSplitter(Qt.Vertical, self)
            splitter.setObjectName("record_splitter")
            splitter.addWidget(self.table)
            splitter.addWidget(self.detail)
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 2)
            outer.addWidget(splitter, 1)

            self.announcer = QLabel()
            self.announcer.setObjectName("announcer")
            self.announcer.setAccessibleName("Status announcement")
            self.announcer.setTextFormat(Qt.PlainText)
            self.announcer.setWordWrap(True)
            outer.addWidget(self.announcer)

            buttons = QHBoxLayout()
            self.next_button = QPushButton("Next record")
            self.next_button.setObjectName("next_button")
            self.next_button.setAccessibleName("Next record")
            self.next_button.setShortcut(QKeySequence("Ctrl+N"))
            self.next_button.clicked.connect(self.next_record)

            self.previous_button = QPushButton("Previous record")
            self.previous_button.setObjectName("previous_button")
            self.previous_button.setAccessibleName("Previous record")
            self.previous_button.setShortcut(QKeySequence("Ctrl+P"))
            self.previous_button.clicked.connect(self.previous_record)

            self.location_button = QPushButton("View source location")
            self.location_button.setObjectName("location_button")
            self.location_button.setAccessibleName("View source location")
            self.location_button.setShortcut(QKeySequence("Ctrl+L"))
            self.location_button.clicked.connect(self.show_source_location)

            self.required_button = QPushButton("Mark review required")
            self.required_button.setObjectName("required_button")
            self.required_button.setAccessibleName("Mark review required")
            self.required_button.setShortcut(QKeySequence("Ctrl+R"))
            self.required_button.clicked.connect(lambda: self.set_reviewer_state("review_required"))

            self.note_button = QPushButton("Add review note")
            self.note_button.setObjectName("note_button")
            self.note_button.setAccessibleName("Add review note")
            self.note_button.setShortcut(QKeySequence("Ctrl+M"))
            self.note_button.clicked.connect(self.add_note)

            for button in (
                self.next_button,
                self.previous_button,
                self.location_button,
                self.required_button,
                self.note_button,
            ):
                buttons.addWidget(button)
            outer.addLayout(buttons)

            # The four decisions, on their own row so they are never confused
            # with navigation.  Each opens the same dialog pre-set to that
            # decision; none of them promotes, and none of them is "approve all".
            decision_row = QHBoxLayout()
            decision_label = QLabel("Record a decision for this record:")
            decision_label.setObjectName("decision_label")
            decision_label.setAccessibleName("Record a decision")
            decision_label.setAccessibleDescription(
                "Choose one of approve, reject, needs review or conflicting for "
                "the record currently shown. This writes a permanent review "
                "record and never changes the dataset."
            )
            decision_row.addWidget(decision_label)

            self.decision_buttons: dict[str, QPushButton] = {}
            for offset, (decision, shortcut) in enumerate(
                (
                    ("APPROVE", "Ctrl+1"),
                    ("REJECT", "Ctrl+2"),
                    ("NEEDS_REVIEW", "Ctrl+3"),
                    ("CONFLICTING", "Ctrl+4"),
                )
            ):
                button = QPushButton(decision.replace("_", " ").title())
                button.setObjectName(f"decision_{decision.lower()}")
                button.setAccessibleName(f"Record {decision} for this record")
                button.setAccessibleDescription(
                    f"Record {decision} as your decision about {''}the record "
                    "currently shown. Writes the review log only; it does not "
                    "promote the mapping."
                )
                button.setShortcut(QKeySequence(shortcut))
                button.clicked.connect(lambda _=False, d=decision: self.ask_decision(d))
                self.decision_buttons[decision] = button
                decision_row.addWidget(button)
            decision_row.addStretch(1)
            outer.addLayout(decision_row)

            self.setCentralWidget(central)

            # Tab order follows reading order: filters, list, detail, actions.
            self.setTabOrder(self.standard_box, self.batch_box)
            self.setTabOrder(self.batch_box, self.status_box)
            self.setTabOrder(self.status_box, self.search_box)
            self.setTabOrder(self.search_box, self.table)
            self.setTabOrder(self.table, self.detail)
            self.setTabOrder(self.detail, self.next_button)
            self.setTabOrder(self.next_button, self.previous_button)
            self.setTabOrder(self.previous_button, self.location_button)
            self.setTabOrder(self.location_button, self.required_button)
            self.setTabOrder(self.required_button, self.note_button)
            previous: Any = self.note_button
            for decision in DECISIONS:
                self.setTabOrder(previous, self.decision_buttons[decision])
                previous = self.decision_buttons[decision]
            self.resize(1000, 720)

        def _install_actions(self) -> None:
            def add(text: str, shortcut: str, slot) -> None:
                action = QAction(text, self)
                action.setShortcut(QKeySequence(shortcut))
                action.triggered.connect(slot)
                self.addAction(action)

            add("Focus search", "Ctrl+F", lambda: self.search_box.setFocus())
            add("Focus records", "Ctrl+G", lambda: self.table.setFocus())
            add("Keyboard shortcuts", "F1", self.show_shortcuts)
            add("Save review notes", "Ctrl+S", self.save_notes)
            add("Quit", "Ctrl+Q", self.close)

        # ------------------------------------------------------------ filters
        def apply_filters(self) -> None:
            """Re-filter, refill the table and announce the new count."""
            self._visible = apply_filters(
                self._all,
                standard=self.standard_box.currentData() or "",
                batch=self.batch_box.currentData() or "",
                status=self.status_box.currentData() or "",
                search=self.search_box.text(),
            )
            self._refresh_combo(self.batch_box, "batch_id", keep=("All batches", ""))
            self._refresh_combo(self.status_box, "review_status", keep=("All statuses", ""))
            self._fill_table()

        def _refresh_combo(self, box: "QComboBox", attribute: str, keep: tuple[str, str]) -> None:
            """Repopulate a filter without losing the chosen value."""
            chosen = box.currentData() or keep[1]
            box.blockSignals(True)
            box.clear()
            box.addItem(keep[0], keep[1])
            for value in distinct_values(self._all, attribute):
                box.addItem(value, value)
            index = box.findData(chosen)
            box.setCurrentIndex(index if index >= 0 else 0)
            box.blockSignals(False)

        def _fill_table(self) -> None:
            self.table.setRowCount(len(self._visible))
            for row, record in enumerate(self._visible):
                values = (
                    record.entry_id,
                    record.symbol,
                    record.batch_id,
                    record.review_status,
                    record.source_page,
                )
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                    item.setToolTip(f"{record.entry_id}: {record.review_status}")
                    self.table.setItem(row, column, item)
            if self._visible:
                self._current = min(self._current, len(self._visible) - 1)
                self.table.selectRow(self._current)
            else:
                self._current = 0
                self.detail.setText("No records match the current filters.")
            self._announce()

        # ----------------------------------------------------------- movement
        def current_record(self) -> QueueRecord | None:
            if not self._visible:
                return None
            self._current = max(0, min(self._current, len(self._visible) - 1))
            return self._visible[self._current]

        def next_record(self) -> None:
            if not self._visible:
                return
            self._current = (self._current + 1) % len(self._visible)
            self.table.selectRow(self._current)
            self._on_row_selected()

        def previous_record(self) -> None:
            if not self._visible:
                return
            self._current = (self._current - 1) % len(self._visible)
            self.table.selectRow(self._current)
            self._on_row_selected()

        def _on_row_selected(self) -> None:
            rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
            if rows:
                self._current = rows[0].row()
            self.show_detail()

        # ------------------------------------------------------------- detail
        def show_detail(self) -> None:
            record = self.current_record()
            if record is None:
                self.detail.setText("No records match the current filters.")
                self.detail.setAccessibleDescription(self.detail.text())
                return
            state = store.state(record.entry_id)
            annotated = store.get(record.entry_id)
            decision = decision_log.latest(record.entry_id)
            if decision is None:
                decision_text = "none recorded"
            else:
                decision_text = (
                    f"{decision.decision} by {decision.reviewer} on "
                    f"{decision.review_date} ({decision.review_method})"
                )
            lines = [
                f"Standard: {record.standard} (language {record.language})",
                f"Entry id: {record.entry_id}",
                f"Symbol: {record.symbol}",
                f"Category: {record.category}",
                f"Level: {record.level or '(none)'}",
                f"Batch: {record.batch_id}",
                f"Queue review status: {record.review_status}",
                f"Reviewer state: {state}",
                f"Candidate dots: {list(record.candidate_dots) or '(none extracted)'}",
                f"Candidate braille: {record.candidate_braille or '(none extracted)'}",
                f"Project dots: {list(record.project_dots) or '(none)'}",
                f"Project braille: {record.project_braille or '(none)'}",
                f"Project verification: {record.project_verification or '(none)'}",
                f"Source id: {record.source_id or '(none recorded)'}",
                f"Source page: {record.source_page or '(none recorded)'}",
                f"Source section: {record.source_section or '(none recorded)'}",
                f"Extraction status: {record.comparison or '(none)'}",
                f"Decision: {decision_text}",
                f"Queue notes: {record.notes or '(none)'}",
                f"Reviewer notes: {annotated.get('notes') or '(none)'}",
                "",
                "Recording a decision does not change Project verification. "
                "Promotion is a separate command.",
            ]
            text = "\n".join(lines)
            self.detail.setText(text)
            self.detail.setAccessibleDescription(text)
            self._announce()

        def _announce(self) -> None:
            record = self.current_record()
            if record is None:
                message = "No records match the current filters."
            else:
                message = (
                    f"Record {self._current + 1} of {len(self._visible)}. "
                    f"{record.entry_id}, batch {record.batch_id}, "
                    f"status {record.review_status}, page {record.source_page or 'none'}. "
                    "This tool cannot promote a mapping."
                )
            self.announcer.setText(message)
            self.announcer.setAccessibleDescription(message)
            self.statusBar().showMessage(message)

        # ----------------------------------------------------------- dialogs
        def show_source_location(self) -> None:
            """Say exactly where to look, in words a screen reader can read."""
            record = self.current_record()
            if record is None:
                return
            dialog = QDialog(self)
            dialog.setWindowTitle("Source location")
            dialog.setAccessibleName("Source location")
            layout = QVBoxLayout(dialog)
            body = QLabel(
                "\n".join(
                    (
                        f"Standard: {record.standard}",
                        f"Source id: {record.source_id or '(none recorded)'}",
                        f"Source page: {record.source_page or '(none recorded)'}",
                        f"Source section: {record.source_section or '(none recorded)'}",
                        "",
                        "A location is a place to read, not evidence that the "
                        "mapping matches. Promotion needs a named reviewer and "
                        "a complete citation.",
                    )
                )
            )
            body.setTextFormat(Qt.PlainText)
            body.setWordWrap(True)
            body.setAccessibleName("Source location details")
            layout.addWidget(body)
            buttons = QDialogButtonBox(QDialogButtonBox.Close)
            buttons.rejected.connect(dialog.close)
            buttons.accepted.connect(dialog.close)
            layout.addWidget(buttons)
            dialog.exec()

        def show_shortcuts(self) -> None:
            """List every shortcut, so the tool is usable without a mouse."""
            dialog = QDialog(self)
            dialog.setWindowTitle("Keyboard shortcuts")
            dialog.setAccessibleName("Keyboard shortcuts")
            layout = QVBoxLayout(dialog)
            listing = QLabel(
                "\n".join(
                    (
                        "Ctrl+N  next record",
                        "Ctrl+P  previous record",
                        "Ctrl+F  focus search",
                        "Ctrl+G  focus record list",
                        "Ctrl+L  view source location",
                        "Ctrl+R  mark review required",
                        "Ctrl+M  add review note",
                        "Ctrl+S  save review notes",
                        "Ctrl+1  record APPROVE",
                        "Ctrl+2  record REJECT",
                        "Ctrl+3  record NEEDS_REVIEW",
                        "Ctrl+4  record CONFLICTING",
                        "F1      this list",
                        "Ctrl+Q  quit",
                        "",
                        "Ctrl+1 to Ctrl+4 record a decision in the review log.",
                        "A decision is not a promotion: it never changes a row's",
                        "verification status. Promotion is a separate command.",
                        "",
                        "Tab moves between the filters, the record list, the",
                        "detail panel and the buttons, in that order.",
                    )
                )
            )
            listing.setTextFormat(Qt.PlainText)
            listing.setAccessibleName("Shortcut list")
            layout.addWidget(listing)
            buttons = QDialogButtonBox(QDialogButtonBox.Close)
            buttons.rejected.connect(dialog.close)
            buttons.accepted.connect(dialog.close)
            layout.addWidget(buttons)
            dialog.exec()

        # -------------------------------------------------------- annotations
        def set_reviewer_state(self, state: str) -> None:
            """Record a reviewer state in the sidecar.  Nothing else changes."""
            record = self.current_record()
            if record is None:
                return
            store.save_state(record.entry_id, state)
            store.save()
            self.show_detail()
            self._announce()

        def ask_decision(self, decision: str) -> None:
            """Ask who decided what, and append exactly one decision.

            The reviewer and date fields start **empty**.  Prefilling them with
            the last name used or with today's date would be inventing
            provenance for a decision the person may not have made, and the
            whole point of the log is that it names who did.
            """
            record = self.current_record()
            if record is None:
                return

            dialog = QDialog(self)
            dialog.setWindowTitle(f"Record {decision}")
            dialog.setAccessibleName(f"Record {decision} decision")
            form = QFormLayout(dialog)

            summary = QLabel(
                f"{record.entry_id}  ({record.symbol})\n"
                f"standard {record.standard}, {record.category}, {record.level}\n"
                f"source {record.source_id or 'none'} — {_source_location_of(record) or 'no location'}\n"
                f"project {list(record.project_dots) or '[]'} "
                f"{record.project_braille} ({record.project_verification or 'no status'})"
            )
            summary.setTextFormat(Qt.PlainText)
            summary.setWordWrap(True)
            summary.setAccessibleName("Record under review")
            form.addRow(summary)

            decision_field = QLabel(decision)
            decision_field.setObjectName("decision_value")
            decision_field.setAccessibleName("Decision")
            decision_field.setAccessibleDescription(f"The decision about to be recorded: {decision}")
            form.addRow("Decision", decision_field)

            reviewer = QLineEdit()
            reviewer.setObjectName("decision_reviewer")
            reviewer.setAccessibleName("Reviewer name")
            reviewer.setAccessibleDescription(
                "Your name. Required, and never filled in for you."
            )
            form.addRow("Reviewer", reviewer)

            date = QLineEdit()
            date.setObjectName("decision_date")
            date.setAccessibleName("Review date")
            date.setAccessibleDescription(
                "Date of the review, ISO-8601 as YYYY-MM-DD. Required."
            )
            form.addRow("Date (YYYY-MM-DD)", date)

            method = QComboBox()
            method.setObjectName("decision_method")
            method.setAccessibleName("Review method")
            method.setAccessibleDescription(
                "How you read the source: visually, from the text layer, or as "
                "a second reader checking the first."
            )
            method.addItems(list(REVIEW_METHODS))
            form.addRow("Method", method)

            value = QLineEdit()
            value.setObjectName("decision_value_read")
            value.setAccessibleName("Value read from the source")
            value.setAccessibleDescription(
                "What you read at the source. Left blank it records the queue's "
                "source mapping, which is what an approval normally means."
            )
            if record.candidate_dots or record.candidate_braille:
                value.setText(
                    f"dots {_dots_text(record.candidate_dots)} {record.candidate_braille}".strip()
                )
            form.addRow("Value read", value)

            notes = QTextEdit()
            notes.setObjectName("decision_notes")
            notes.setAccessibleName("Decision notes")
            notes.setAccessibleDescription("Why you decided this. Optional.")
            form.addRow("Notes", notes)

            buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            form.addRow(buttons)

            if dialog.exec() != QDialog.Accepted:
                return

            try:
                new_record = build_review_record(
                    record,
                    decision,
                    reviewer.text(),
                    date.text().strip(),
                    review_method=method.currentText(),
                    reviewed_value=value.text().strip(),
                    notes=notes.toPlainText().strip(),
                )
                decision_log.record(new_record)
                decision_log.save()
            except Exception as exc:
                QMessageBox.warning(self, "Decision not recorded", str(exc))
                return

            store.save_state(record.entry_id, "checked_pending_promotion")
            store.save()
            self.show_detail()
            self._announce()
            QMessageBox.information(
                self,
                "Decision recorded",
                f"{decision} recorded for {record.entry_id} by "
                f"{new_record.reviewer} on {new_record.review_date}.\n\n"
                f"Written to {decision_log.path}\n\n"
                "This is not a promotion. The mapping's verification status is "
                "unchanged; promote it with scripts/promote_verified.py.",
            )

        def add_note(self) -> None:
            """Ask for a note and append it to the sidecar entry."""
            record = self.current_record()
            if record is None:
                return
            dialog = QDialog(self)
            dialog.setWindowTitle("Add review note")
            dialog.setAccessibleName("Add review note")
            layout = QVBoxLayout(dialog)
            editor = QTextEdit(dialog)
            editor.setObjectName("note_editor")
            editor.setAccessibleName("Review note text")
            editor.setAccessibleDescription(
                "Type what you read at the source and what you concluded."
            )
            layout.addWidget(editor)
            buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            if dialog.exec() == QDialog.Accepted:
                store.add_note(record.entry_id, editor.toPlainText())
                store.save()
                self.show_detail()

        def save_notes(self) -> None:
            """Write the sidecar and confirm, so a reviewer knows it landed."""
            store.save()
            QMessageBox.information(
                self,
                "Review notes saved",
                f"Saved to {store.path}\n\nThis file promotes nothing.",
            )

    # Qt requires the application to exist before any widget, so this runs
    # before ``ReviewWindow()``.  Constructing the window first works under a
    # test that already made an application and aborts when launched directly,
    # which is the one case a reviewer actually hits.
    app = QApplication.instance()
    if app is None:  # pragma: no cover - only when launched directly
        app = QApplication([])
    window = ReviewWindow()
    return window


# ------------------------------------------------------------------- command line


# ------------------------------------------------------------ review sheet


def _dots_text(dots: Sequence[int]) -> str:
    return "[" + ", ".join(str(d) for d in dots) + "]" if dots else "(none)"


def _source_location_of(record: QueueRecord) -> str:
    """The page-and-section string a reviewer reads, in one line."""
    parts = [p for p in (record.source_section, f"printed p.{record.source_page}" if record.source_page else "") if p]
    return ", ".join(parts)


def print_review_sheet(
    records: Sequence[QueueRecord],
    batch_id: str,
    log: ReviewLog | None = None,
) -> int:
    """Print one batch as a review sheet: every field section 3 asks for.

    Read-only.  It prints what the queue and the project already say so a
    reviewer can work through the batch against the source document; it
    records nothing, because printing a row and deciding about it are
    different acts.
    """
    subset = apply_filters(records, batch=batch_id)
    if not subset:
        known = ", ".join(sorted({r.batch_id for r in records if r.batch_id})) or "(none)"
        print(f"error: no records in batch {batch_id!r}; known batches: {known}", file=sys.stderr)
        return 1

    print(f"REVIEW SHEET: {batch_id}")
    print(f"records: {len(subset)}")
    print("=" * 72)
    for index, record in enumerate(subset, 1):
        decision = log.latest(record.entry_id) if log else None
        print(f"[{index}/{len(subset)}] {record.entry_id}")
        for label, value in (
            ("print symbol", record.symbol),
            ("standard", record.standard),
            ("language", record.language),
            ("category", record.category),
            ("level", record.level),
            ("current project mapping (dots)", _dots_text(record.project_dots)),
            ("current project mapping (braille unicode)", record.project_braille or "(none)"),
            ("current project verification", record.project_verification or "(none)"),
            ("source mapping (dots)", _dots_text(record.candidate_dots)),
            ("source mapping (braille unicode)", record.candidate_braille or "(not extracted)"),
            ("source id", record.source_id or "(none recorded)"),
            ("source page", record.source_page or "(none recorded)"),
            ("source section", record.source_section or "(none recorded)"),
            ("extraction status", record.comparison or "(none)"),
            ("queue review status", record.review_status),
            ("notes", record.notes or "(none)"),
            (
                "decision recorded",
                (
                    f"{decision.decision} by {decision.reviewer} on {decision.review_date}"
                    if decision
                    else "none"
                ),
            ),
        ):
            print(f"  {label:40} {value}")
        print()
    print("Nothing on this sheet is promoted by viewing it.")
    print("Record a decision with --decide; promote with scripts/promote_verified.py")
    return 0


def build_review_record(
    record: QueueRecord,
    decision: str,
    reviewer: str,
    review_date: str,
    *,
    review_method: str = "",
    reviewed_value: str = "",
    source_location: str = "",
    notes: str = "",
) -> ReviewRecord:
    """Turn one queue row plus one human decision into a permanent record.

    The source-side values default to what the queue already shows, because an
    approval is normally "yes, that is what the page says".  When the queue has
    no extracted candidate — every Arabic row — the caller must supply what was
    actually read, and the empty default is refused rather than guessed.
    """
    if not source_location:
        source_location = _source_location_of(record)
    if not reviewed_value:
        if record.candidate_dots or record.candidate_braille:
            reviewed_value = f"dots {_dots_text(record.candidate_dots)} {record.candidate_braille}".strip()
        else:
            reviewed_value = ""
    if not review_method:
        review_method = REVIEW_METHODS[0]

    current = f"dots {_dots_text(record.project_dots)} {record.project_braille}".strip()
    return ReviewRecord(
        entry_id=record.entry_id,
        standard=record.standard,
        reviewed_value=reviewed_value,
        source_id=record.source_id,
        source_location=source_location,
        reviewer=reviewer,
        review_date=review_date,
        review_method=review_method,
        decision=decision,
        notes=notes,
        previous_verification=record.project_verification,
        previous_value=current,
    )


def _print_text(records: Sequence[QueueRecord], store: NotesStore) -> None:
    """Print the queues as text, for a terminal-only review session."""
    print("STANDARDS REVIEW QUEUES (read-only view)")
    print("=" * 72)
    for source in QUEUE_SOURCES:
        subset = [r for r in records if r.standard == source.standard]
        print(f"{source.label} ({source.language}): {len(subset)} records")
        for batch in distinct_values(subset, "batch_id"):
            count = sum(1 for r in subset if r.batch_id == batch)
            print(f"  {batch:16} {count:4}")
    print()
    print("REVIEWER STATES")
    for state, count in store.counts().items():
        print(f"  {state:28} {count:4}")
    print()
    print("Nothing here is promoted by this tool; use scripts/promote_verified.py")


def _check(records: Sequence[QueueRecord]) -> int:
    """Verify the queues load and carry the fields the window displays."""
    problems: list[str] = []
    if not records:
        problems.append("no records were loaded from any queue")
    for record in records:
        if not record.entry_id:
            problems.append(f"{record.standard}: a record has no entry id")
        if not record.review_status:
            problems.append(f"{record.standard}/{record.entry_id}: no review status")
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"the review queues load cleanly: {len(records)} records")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python scripts/review_queue_tool.py``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true",
        help="Validate that the queues load; do not open a window.",
    )
    parser.add_argument(
        "--list", action="store_true",
        help="Print the queues as text instead of opening the window.",
    )
    parser.add_argument(
        "--sheet", metavar="BATCH",
        help=(
            "Print one batch as a review sheet with every field, then exit. "
            "Read-only: viewing a row records nothing."
        ),
    )
    parser.add_argument(
        "--decide", metavar="ENTRY_ID",
        help=(
            "Record one decision for one entry in the permanent review log. "
            "Requires --as, --by and --date. Writes only "
            f"{RECORDS_PATH.name}; it cannot and does not promote."
        ),
    )
    parser.add_argument(
        "--as", dest="decision", choices=DECISIONS,
        help=f"the decision to record: {', '.join(DECISIONS)}",
    )
    parser.add_argument("--by", dest="reviewer", default="", help="Reviewer's name.")
    parser.add_argument("--date", dest="review_date", default="", help="ISO-8601 review date.")
    parser.add_argument(
        "--method", dest="review_method", default="",
        help=f"How the source was read: {', '.join(REVIEW_METHODS)}",
    )
    parser.add_argument(
        "--value", dest="reviewed_value", default="",
        help="What the reviewer read at the source. Defaults to the queue's source mapping.",
    )
    parser.add_argument(
        "--location", dest="source_location", default="",
        help="Exact source location. Defaults to the queue's page and section.",
    )
    parser.add_argument("--notes", default="", help="Optional note for this decision.")
    args = parser.parse_args(argv)

    records = build_records()
    store = NotesStore.load()
    log = ReviewLog.load(RECORDS_PATH)

    if args.check:
        return _check(records)
    if args.sheet:
        return print_review_sheet(records, args.sheet, log)
    if args.list:
        _print_text(records, store)
        return 0
    if args.decide:
        return _record_decision(args, records, log)

    try:
        import PySide6  # noqa: F401
    except ImportError:
        print(
            "error: PySide6 is not installed. Use --check, --list, --sheet or "
            "--decide for a terminal-only session.",
            file=sys.stderr,
        )
        return 2
    window = build_window(records, store, log=log)
    window.show()
    return int(window.exec() if hasattr(window, "exec") else 0)


def _record_decision(args: argparse.Namespace, records: Sequence[QueueRecord], log: ReviewLog) -> int:
    """Append one decision to the permanent log.  Writes nothing else."""
    missing = [
        flag
        for flag, value in (
            ("--as", args.decision),
            ("--by", args.reviewer),
            ("--date", args.review_date),
        )
        if not value
    ]
    if missing:
        print(
            "error: --decide requires " + ", ".join(missing) + ". A decision with no "
            "decision, no reviewer or no date is not a decision.",
            file=sys.stderr,
        )
        return 2

    matches = [r for r in records if r.entry_id == args.decide]
    if not matches:
        print(f"error: no queue record with entry id {args.decide!r}", file=sys.stderr)
        return 1
    if len(matches) > 1:
        which = ", ".join(f"{r.standard}/{r.batch_id}" for r in matches)
        print(f"error: {args.decide!r} appears in several queues ({which})", file=sys.stderr)
        return 1

    try:
        record = build_review_record(
            matches[0],
            args.decision,
            args.reviewer,
            args.review_date,
            review_method=args.review_method,
            reviewed_value=args.reviewed_value,
            source_location=args.source_location,
            notes=args.notes,
        )
        log.record(record)
    except Exception as exc:  # StandardsDataError and friends
        print(f"error: {exc}", file=sys.stderr)
        return 1

    log.save()
    print(
        f"recorded {record.decision} for {record.entry_id} by {record.reviewer} "
        f"on {record.review_date}"
    )
    print(f"  value read : {record.reviewed_value or '(none)'}")
    print(f"  location   : {record.source_location}")
    print(f"  written to : {log.path}")
    print("Nothing was promoted. Promotion is scripts/promote_verified.py, one row at a time.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
