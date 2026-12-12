"""The Settings window: tabbed pages with OK, Cancel and Apply.

Settings used to be a screen that saved every change the moment it was made,
in one long scrolling list.  A screen reader user had no way to back out of a
change, and no page structure to move through.  This is now a normal Windows
settings dialog:

* one tab per subject (General, Display, Learning, Speech, Accessibility,
  Your data); Ctrl+Tab and Ctrl+Shift+Tab move between the tabs;
* nothing is saved until OK or Apply is pressed; Cancel or Escape closes the
  window and leaves every setting as it was;
* every control is built from :data:`app.settings.settings.SETTINGS`, so a new
  setting appears here automatically.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for
from app.config.i18n import available_languages
from app.config.paths import get_paths
from app.io_portability.portability import export_progress, import_progress
from app.settings.settings import SETTINGS, SettingSpec
from app.utils.errors import BrailleBuddyError

__all__ = ["SettingsDialog", "HIDDEN_SETTINGS", "TABS"]

_LANGUAGE_NAMES = {"en": "English", "ar": "العربية"}

#: The tabs, in the order a learner looks for them, with the label key of each.
TABS = (
    ("general", "settings.tab.general"),
    ("display", "settings.tab.display"),
    ("learning", "settings.section.learning"),
    ("speech", "settings.section.speech"),
    ("accessibility", "settings.section.accessibility"),
    ("data", "settings.section.data"),
)

#: Which tab each setting is on.  A setting not listed goes to the tab of its
#: section (below), so a new setting is never left out.
_TAB_OF_SETTING = {
    "ui_language": "general",
    "show_welcome_message": "general",
    "show_exit_message": "general",
    "check_updates_automatically": "general",
    "font_size": "display",
    "high_contrast": "display",
    "theme": "display",
    "braille_font_size": "display",
    "reduced_motion": "display",
}
_TAB_OF_SECTION = {
    "interface": "general",
    "learning": "learning",
    "input": "learning",
    "speech": "speech",
    "accessibility": "accessibility",
    "data": "data",
}

#: Values that are not shown: internal ones, and stored settings that no part
#: of the program acts on yet.  A control that changes nothing is worse than
#: no control, so each comes back here only once it does something.
HIDDEN_SETTINGS = {
    "first_run_complete",
    "dot_key_map",
    "random_exercises",
    "auto_progression",
    "braille_input_mode",
    "input_separator",
    "speech_repeat_instruction",
    "announce_exercise_number",
    "show_dot_numbers",
}


def shown_settings() -> list[SettingSpec]:
    """Every setting that has a control in the window."""
    return [spec for spec in SETTINGS if spec.key not in HIDDEN_SETTINGS and spec.kind != "json"]


def tab_of(spec: SettingSpec) -> str:
    return _TAB_OF_SETTING.get(spec.key) or _TAB_OF_SECTION.get(spec.section, "general")


class SettingsDialog(QDialog):
    """Every setting, on tabbed pages, saved only with OK or Apply."""

    #: Emitted after settings were saved (OK, Apply or Reset), with the keys saved.
    applied = Signal(list)

    def __init__(self, context, parent: QWidget | None = None, *, tab: str = "general") -> None:
        super().__init__(parent)
        self.context = context
        self.setObjectName("settingsDialog")
        self._editors: dict[str, QWidget] = {}
        self._pending: dict[str, object] = {}
        self._loading = False
        self.setLayout(QVBoxLayout(self))
        self._build(tab)
        self.resize(720, 560)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Open on the tab row, so the screen reader says which page this is."""
        super().showEvent(event)
        self._tabs.tabBar().setFocus(Qt.FocusReason.OtherFocusReason)

    # ------------------------------------------------------------------ helpers
    def tr(self, key: str, /, **fields) -> str:  # noqa: D401 - Qt-style name
        return self.context.tr(key, **fields)

    def _say(self, message: str) -> None:
        parent = self.parent()
        if parent is not None and hasattr(parent, "announce"):
            parent.announce(message, True)

    # ------------------------------------------------------------------ layout
    def _build(self, tab: str) -> None:
        layout = self.layout()
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._editors.clear()

        self.setWindowTitle(self.tr("settings.title"))
        self.setAccessibleName(self.tr("settings.title"))

        self._tabs = QTabWidget(self)
        self._tabs.setObjectName("settingsTabs")
        self._tabs.setAccessibleName(self.tr("settings.tabsName"))
        # No scroll arrows in the tab row: they took a Tab stop each and read
        # as unnamed "Scroll Right" buttons.  The window is wide enough instead.
        self._tabs.setUsesScrollButtons(False)
        self._pages: dict[str, QWidget] = {}
        forms: dict[str, QFormLayout] = {}
        for tab_id, label_key in TABS:
            page = QWidget(self._tabs)
            page.setObjectName(f"settingsPage_{tab_id}")
            form = QFormLayout(page)
            form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            self._pages[tab_id] = page
            forms[tab_id] = form
            self._tabs.addTab(page, self.tr(label_key))

        for spec in shown_settings():
            form = forms[tab_of(spec)]
            page = self._pages[tab_of(spec)]
            editor = self._build_editor(spec, page)
            self._editors[spec.key] = editor
            name = self.tr(spec.label_key)
            hint = self.tr(spec.help_key) if spec.help_key else ""
            # Every control carries its own spoken name and help, so a
            # screen reader never reads a bare "On" or an unnamed box.
            accessible_label_for(editor, name, hint)
            if isinstance(editor, QCheckBox):
                form.addRow(editor)
            else:
                label = QLabel(name, page)
                label.setWordWrap(True)
                label.setBuddy(editor)
                form.addRow(label, editor)
            if hint:
                help_label = QLabel(hint, page)
                help_label.setWordWrap(True)
                form.addRow("", help_label)

        self._build_data_page(forms["data"], self._pages["data"])
        layout.addWidget(self._tabs, 1)

        buttons = QDialogButtonBox(self)
        buttons.setObjectName("settingsButtons")
        self._ok = buttons.addButton(self.tr("common.ok"), QDialogButtonBox.ButtonRole.AcceptRole)
        self._cancel = buttons.addButton(self.tr("common.cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        self._apply = buttons.addButton(self.tr("common.apply"), QDialogButtonBox.ButtonRole.ApplyRole)
        for button, name in ((self._ok, "settingsOk"), (self._cancel, "settingsCancel"),
                             (self._apply, "settingsApply")):
            button.setObjectName(name)
            button.setAccessibleName(button.text())
        self._ok.setDefault(True)
        self._ok.clicked.connect(self._on_ok)
        self._cancel.clicked.connect(self.reject)
        self._apply.clicked.connect(self.apply)
        layout.addWidget(buttons)

        self._load_values()
        self._apply.setEnabled(False)
        index = [tab_id for tab_id, _key in TABS].index(tab) if tab in dict(TABS) else 0
        self._tabs.setCurrentIndex(index)
        self._tabs.setFocus(Qt.FocusReason.OtherFocusReason)

    def _build_data_page(self, form: QFormLayout, page: QWidget) -> None:
        """Export, import and reset: these act at once, and say so."""
        help_label = QLabel(self.tr("settings.dataHelp"), page)
        help_label.setWordWrap(True)
        form.addRow(help_label)

        export = QPushButton(self.tr("settings.exportProgress"), page)
        export.setObjectName("exportProgressButton")
        export.setAccessibleName(self.tr("settings.exportProgress"))
        export.clicked.connect(self._export_progress)
        form.addRow(export)

        import_button = QPushButton(self.tr("settings.importProgress"), page)
        import_button.setObjectName("importProgressButton")
        import_button.setAccessibleName(self.tr("settings.importProgress"))
        import_button.clicked.connect(self._import_progress)
        form.addRow(import_button)

        self._reset = QPushButton(self.tr("settings.resetAll"), page)
        self._reset.setObjectName("resetSettingsButton")
        self._reset.setAccessibleName(self.tr("settings.resetAll"))
        self._reset.clicked.connect(self._reset_all)
        form.addRow(self._reset)

        self._data_status = QLabel("", page)
        self._data_status.setObjectName("dataStatusLabel")
        self._data_status.setWordWrap(True)
        self._data_status.setAccessibleName(self.tr("settings.dataStatus"))
        form.addRow(self._data_status)

    # ----------------------------------------------------------------- editors
    def _build_editor(self, spec: SettingSpec, parent: QWidget) -> QWidget:
        if spec.kind == "bool":
            editor = QCheckBox(self.tr(spec.label_key), parent)
            editor.toggled.connect(lambda value, key=spec.key: self._change(key, value))
            return editor
        if spec.kind == "choice":
            editor = QComboBox(parent)
            for value, text in self._choices(spec):
                editor.addItem(text, value)
            editor.currentIndexChanged.connect(
                lambda _i, key=spec.key, box=editor: self._change(key, box.currentData())
            )
            return editor
        if spec.kind in {"int", "float"}:
            # A spin box says its exact number and takes typed values.
            editor = QSpinBox(parent)
            editor.setMinimum(int(spec.minimum) if spec.minimum is not None else 0)
            editor.setMaximum(int(spec.maximum) if spec.maximum is not None else 9999)
            editor.valueChanged.connect(lambda v, key=spec.key: self._change(key, v))
            return editor
        editor = QComboBox(parent)
        editor.setEditable(True)
        editor.currentTextChanged.connect(lambda text, key=spec.key: self._change(key, text))
        return editor

    def _choices(self, spec: SettingSpec, language: str | None = None) -> list[tuple[object, str]]:
        if spec.key == "ui_language":
            return [(code, self._language_name(code)) for code in available_languages()]
        if spec.key == "learning_language":
            from app.ui.screens.base import learning_language_choices
            return learning_language_choices(self.context.registry)
        if spec.key == "learning_category":
            categories = self.context.lesson_engine.categories(language or self.context.language)
            return [(name, self._category_name(name)) for name in categories]
        if spec.choices:
            return [(value, self._value_label(str(value))) for value in spec.choices]
        return [(spec.default, self._value_label(str(spec.default)))]

    def _value_label(self, value: str) -> str:
        if value in {"on", "true", "yes"}:
            return self.tr("settings.on")
        if value in {"off", "false", "no"}:
            return self.tr("settings.off")
        key = f"settings.value.{value}"
        text = self.tr(key)
        return value.replace("_", " ").capitalize() if text == key else text

    def _category_name(self, category: str) -> str:
        key = f"track.{category}"
        text = self.tr(key)
        return category if text == key else text

    def _language_name(self, code: str) -> str:
        name = self.tr(f"language.{code}")
        return _LANGUAGE_NAMES.get(code, code) if name.startswith("[") else name

    # ------------------------------------------------------------------ values
    def value(self, key: str):
        """The value the window shows: the pending one, else the saved one."""
        if key in self._pending:
            return self._pending[key]
        spec = next((s for s in SETTINGS if s.key == key), None)
        return self.context.settings.get(key, spec.default if spec else None)

    def _load_values(self) -> None:
        self._loading = True
        try:
            for spec in SETTINGS:
                editor = self._editors.get(spec.key)
                if editor is None:
                    continue
                value = self.value(spec.key)
                if isinstance(editor, QCheckBox):
                    editor.setChecked(bool(value))
                elif isinstance(editor, QComboBox):
                    index = editor.findData(value)
                    if index >= 0:
                        editor.setCurrentIndex(index)
                    elif editor.isEditable():
                        editor.setCurrentText(str(value))
                elif isinstance(editor, QSpinBox):
                    editor.setValue(int(value))
        finally:
            self._loading = False

    def _change(self, key: str, value: object) -> None:
        """Remember a change; it is saved with OK or Apply."""
        if self._loading:
            return
        saved = self.context.settings.get(key)
        if value == saved:
            self._pending.pop(key, None)
        else:
            self._pending[key] = value
        if key == "learning_language":
            self._refill_categories(str(value))
        self._apply.setEnabled(bool(self._pending))

    def _refill_categories(self, language: str) -> None:
        """The level list follows the learning language chosen in this window."""
        editor = self._editors.get("learning_category")
        if not isinstance(editor, QComboBox):
            return
        spec = next(s for s in SETTINGS if s.key == "learning_category")
        choices = self._choices(spec, language)
        current = self.value("learning_category")
        self._loading = True
        try:
            editor.clear()
            for value, text in choices:
                editor.addItem(text, value)
        finally:
            self._loading = False
        values = [value for value, _text in choices]
        if values and current not in values:
            # The old level does not exist in the new language: take its first.
            self._change("learning_category", values[0])
        self._load_values()

    def has_changes(self) -> bool:
        return bool(self._pending)

    def apply(self) -> bool:
        """Save every pending change.  Returns False if one was refused."""
        if not self._pending:
            return True
        saved: list[str] = []
        # The learning language first, so its level is checked against it.
        order = sorted(self._pending, key=lambda key: key != "learning_language")
        for key in order:
            try:
                self.context.settings.set(key, self._pending[key])
            except Exception as exc:
                self._log(exc, key)
                QMessageBox.warning(self, self.tr("settings.title"), self.tr("error.badSetting"))
                self._pending.pop(key, None)
                self._load_values()
                continue
            saved.append(key)
        self._pending.clear()
        self._apply.setEnabled(False)
        if saved:
            self.applied.emit(saved)
            if "ui_language" in saved:
                # Show this window in the language just chosen, on the same tab.
                tab = TABS[self._tabs.currentIndex()][0]
                self._build(tab)
            self._say(self.tr("common.saved"))
        return True

    def _on_ok(self) -> None:
        if self.apply():
            self.accept()

    def _reset_all(self) -> None:
        answer = QMessageBox.question(
            self, self.tr("settings.resetAll"), self.tr("settings.resetConfirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.reset_all()

    def reset_all(self) -> None:
        """Put every setting back to its default, at once."""
        self.context.settings.reset_all_storage()
        self._pending.clear()
        self._apply.setEnabled(False)
        self._load_values()
        self._data_status.setText(self.tr("settings.resetDone"))
        self.applied.emit([spec.key for spec in SETTINGS])
        self._say(self.tr("settings.resetDone"))

    # -------------------------------------------------------------- data files
    def _export_progress(self) -> None:
        """Write a progress backup where the learner can find it."""
        suggested = self._default_export_path()
        chosen, _filter = QFileDialog.getSaveFileName(
            self, self.tr("settings.exportProgress"), str(suggested), "JSON (*.json)"
        )
        if not chosen:
            return
        try:
            export_progress(self.context.tracker, Path(chosen))
        except BrailleBuddyError as exc:
            self._data_status.setText(self.tr(exc.message_key))
            self._say(self.tr(exc.message_key))
            self._log(exc, "export")
            return
        self._data_status.setText(self.tr("settings.exportDone", name=Path(chosen).name))
        self._say(self.tr("settings.exportDone", name=Path(chosen).name))

    def _import_progress(self) -> None:
        """Read a progress backup back into the database."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self, self.tr("settings.importProgress"),
            str(self._default_export_path().parent), "JSON (*.json)"
        )
        if not chosen:
            return
        try:
            summary = import_progress(self.context.tracker, Path(chosen))
        except BrailleBuddyError as exc:
            self._data_status.setText(self.tr(exc.message_key))
            self._say(self.tr(exc.message_key))
            self._log(exc, "import")
            return
        message = self.tr(
            "settings.importDone", lessons=summary["lessons"], reviews=summary["review_queue"]
        )
        self._data_status.setText(message)
        self._say(message)
        self.applied.emit([])

    def _default_export_path(self) -> Path:
        paths = get_paths()
        return paths.exports_dir / f"braille-progress-{date.today().isoformat()}.json"

    def _log(self, exc: Exception, key: str) -> None:
        from app.utils.logging_setup import get_logger

        get_logger("ui").error("Setting %s was rejected", key, exc_info=exc)
