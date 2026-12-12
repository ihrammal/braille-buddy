"""The settings screen, generated from the settings table.

Building the screen from :data:`app.settings.settings.SETTINGS` means a new
setting appears here automatically and cannot be reachable in the database but
missing from the interface, which is the usual way the two drift apart.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import accessible_label_for
from app.config.i18n import available_languages
from app.config.paths import get_paths
from app.io_portability.portability import export_progress, import_progress
from app.settings.settings import SETTINGS, SettingSpec
from app.ui.screens.base import Screen
from app.utils.errors import BrailleBuddyError

__all__ = ["SettingsScreen"]

_LANGUAGE_NAMES = {"en": "English", "ar": "العربية"}

#: Sections in the order a learner looks for them.
_SECTION_ORDER = ("interface", "learning", "input", "speech", "accessibility", "data")

#: Values that are not shown: internal ones, and stored settings that no part
#: of the program acts on yet.  A control that changes nothing is worse than
#: no control, so each comes back here only once it does something.
_HIDDEN_SETTINGS = {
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


class SettingsScreen(Screen):
    """Every setting, grouped into the sections the table declares."""

    screen_id = "settings"

    def __init__(self, context, parent: QWidget | None = None) -> None:
        super().__init__(context, parent)
        self._editors: dict[str, QWidget] = {}
        self._loading = False
        self.build()

    def title(self) -> str:
        return self.tr("settings.title")

    def build(self) -> None:
        # Screen.__init__ already installed a layout, and retranslate() empties
        # it rather than replacing it, so the same layout is reused here.  A
        # second QVBoxLayout(self) would be adopted by the widget and the
        # original left behind, and Qt warns about that on every language
        # change.
        outer = self.layout()
        assert outer is not None
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)

        scroll = QScrollArea(self)
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 12, 12, 12)
        scroll.setWidget(container)

        for section in self._sections():
            specs = [
                spec for spec in SETTINGS
                if spec.section == section
                and spec.key not in _HIDDEN_SETTINGS and spec.kind != "json"
            ]
            if not specs:
                continue
            box = QGroupBox(self.tr(f"settings.section.{section}"), container)
            form = QFormLayout(box)
            form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
            for spec in specs:
                if spec.key in _HIDDEN_SETTINGS or spec.kind == "json":
                    continue
                editor = self._build_editor(spec, box)
                if editor is None:
                    continue
                self._editors[spec.key] = editor
                name = self.tr(spec.label_key)
                hint = self.tr(spec.help_key) if spec.help_key else ""
                # Every control carries its own spoken name and help, so a
                # screen reader never reads a bare "On" or an unnamed box.
                accessible_label_for(editor, name, hint)
                if isinstance(editor, QCheckBox):
                    form.addRow(editor)
                else:
                    label = QLabel(name, box)
                    label.setWordWrap(True)
                    label.setBuddy(editor)
                    form.addRow(label, editor)
                if hint:
                    help_label = QLabel(hint, box)
                    help_label.setWordWrap(True)
                    form.addRow("", help_label)
            layout.addWidget(box)

        layout.addStretch(1)

        layout.addWidget(self._build_data_section(container))

        buttons = QHBoxLayout()
        self._reset = QPushButton(self.tr("settings.resetAll"), container)
        self._reset.setObjectName("resetSettingsButton")
        self._reset.clicked.connect(self._reset_all)
        buttons.addWidget(self._reset)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self._load_values()

    def _build_data_section(self, parent: QWidget) -> QGroupBox:
        """The import and export controls, in their own group.

        These sit outside the generated setting rows because they act rather
        than store a value, and because they must stay put when a new setting
        is added to the table.
        """
        box = QGroupBox(self.tr("settings.section.data"), parent)
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        help_label = QLabel(self.tr("settings.dataHelp"), box)
        help_label.setWordWrap(True)
        form.addRow("", help_label)

        export = QPushButton(self.tr("settings.exportProgress"), box)
        export.setObjectName("exportProgressButton")
        export.setAccessibleName(self.tr("settings.exportProgress"))
        export.clicked.connect(self._export_progress)
        form.addRow("", export)

        import_button = QPushButton(self.tr("settings.importProgress"), box)
        import_button.setObjectName("importProgressButton")
        import_button.setAccessibleName(self.tr("settings.importProgress"))
        import_button.clicked.connect(self._import_progress)
        form.addRow("", import_button)

        self._data_status = QLabel("", box)
        self._data_status.setObjectName("dataStatusLabel")
        self._data_status.setWordWrap(True)
        self._data_status.setAccessibleName(self.tr("settings.dataStatus"))
        form.addRow("", self._data_status)
        return box

    def _sections(self) -> list[str]:
        """The section names in reading order: the everyday ones first."""
        present = {spec.section for spec in SETTINGS}
        ordered = [name for name in _SECTION_ORDER if name in present]
        return ordered + sorted(present - set(ordered))

    # ----------------------------------------------------------------- editors
    def _build_editor(self, spec: SettingSpec, parent: QWidget) -> QWidget | None:
        if spec.kind == "bool":
            # The setting's name is the check box text; "On" alone said nothing.
            editor = QCheckBox(self.tr(spec.label_key), parent)
            editor.toggled.connect(lambda value, key=spec.key: self._set(key, value))
            return editor
        if spec.kind == "choice":
            editor = QComboBox(parent)
            for value, text in self._choices(spec):
                editor.addItem(text, value)
            editor.currentIndexChanged.connect(
                lambda _i, key=spec.key, box=editor: self._set(key, box.currentData())
            )
            return editor
        if spec.kind in {"int", "float"}:
            # A spin box says its exact number and takes typed values; a
            # slider only gave a position.
            editor = QSpinBox(parent)
            editor.setMinimum(int(spec.minimum) if spec.minimum is not None else 0)
            editor.setMaximum(int(spec.maximum) if spec.maximum is not None else 9999)
            editor.valueChanged.connect(lambda v, key=spec.key: self._set(key, v))
            return editor
        if spec.kind == "json":
            editor = QLabel(self.tr("common.none"), parent)
            return editor
        editor = QComboBox(parent)
        editor.setEditable(True)
        editor.currentTextChanged.connect(lambda text, key=spec.key: self._set(key, text))
        return editor

    def _choices(self, spec: SettingSpec) -> list[tuple[object, str]]:
        if spec.key == "ui_language":
            # Named in the interface language ("الإنجليزية" in an Arabic window), as in TextBridge.
            return [(code, self._language_name(code)) for code in available_languages()]
        if spec.key == "learning_language":
            from app.ui.screens.base import learning_language_choices
            return learning_language_choices(self.context.registry)
        if spec.key == "learning_category":
            categories = self.context.lesson_engine.categories(self.context.language)
            return [(name, self._category_name(name)) for name in categories]
        if spec.choices:
            return [(value, self._value_label(spec, str(value))) for value in spec.choices]
        return [(spec.default, self._value_label(spec, str(spec.default)))]

    def _value_label(self, spec: SettingSpec, value: str) -> str:
        if value in {"on", "true", "yes"}:
            return self._on_off()
        if value in {"off", "false", "no"}:
            return self._off()
        key = f"settings.value.{value}"
        text = self.tr(key)
        return self._sentence(value) if text == key else text

    def _category_name(self, category: str) -> str:
        key = f"track.{category}"
        text = self.tr(key)
        return category if text == key else text

    def _sentence(self, value: str) -> str:
        return value.replace("_", " ").capitalize()

    def _on_off(self) -> str:
        return self.tr("settings.on")

    def _off(self) -> str:
        return self.tr("settings.off")

    # ------------------------------------------------------------------ values
    def _load_values(self) -> None:
        self._loading = True
        try:
            for spec in SETTINGS:
                editor = self._editors.get(spec.key)
                if editor is None:
                    continue
                value = self.context.settings.get(spec.key, spec.default)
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

    def _set(self, key: str, value: object) -> None:
        if self._loading:
            return
        try:
            self.context.settings.set(key, value)
        except Exception as exc:
            self.say(self.tr("error.badSetting"), visible=True)
            self._log(exc, key)
            self._load_values()
            return
        if key == "learning_language":
            self._refill_categories()
            self.changed.emit()
        if key == "ui_language":
            self.changed.emit()

    def _refill_categories(self) -> None:
        """The category list follows the learning language just chosen."""
        editor = self._editors.get("learning_category")
        if not isinstance(editor, QComboBox):
            return
        spec = next(s for s in SETTINGS if s.key == "learning_category")
        categories = self.context.lesson_engine.categories(self.context.language)
        if categories and self.context.category not in categories:
            self.context.settings.set("learning_category", categories[0])
        self._loading = True
        try:
            editor.clear()
            for value, text in self._choices(spec):
                editor.addItem(text, value)
        finally:
            self._loading = False
        self._load_values()

    def _reset_all(self) -> None:
        self.context.settings.reset_all_storage()
        self._load_values()
        self.say(self.tr("settings.resetAll"), visible=True)
        self.changed.emit()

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
            self.say(self.tr(exc.message_key), visible=True)
            self._log(exc, "export")
            return
        self._data_status.setText(self.tr("settings.exportDone", name=Path(chosen).name))
        self.say(self.tr("settings.exportDone", name=Path(chosen).name), visible=True)

    def _import_progress(self) -> None:
        """Read a progress backup back into the database."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self, self.tr("settings.importProgress"), str(self._default_export_path().parent), "JSON (*.json)"
        )
        if not chosen:
            return
        try:
            summary = import_progress(self.context.tracker, Path(chosen))
        except BrailleBuddyError as exc:
            self._data_status.setText(self.tr(exc.message_key))
            self.say(self.tr(exc.message_key), visible=True)
            self._log(exc, "import")
            return
        message = self.tr(
            "settings.importDone", lessons=summary["lessons"], reviews=summary["review_queue"]
        )
        self._data_status.setText(message)
        self.say(message, visible=True)
        self.changed.emit()

    def _default_export_path(self) -> Path:
        """Where an export is suggested, named for the day it was taken."""
        paths = get_paths()
        stamp = date.today().isoformat()
        return paths.exports_dir / f"braille-progress-{stamp}.json"

    def _log(self, exc: Exception, key: str) -> None:
        from app.utils.logging_setup import get_logger

        get_logger("ui").error("Setting %s was rejected", key, exc_info=exc)

    def became_active(self) -> None:
        self._load_values()

    def _language_name(self, code: str) -> str:
        name = self.tr(f"language.{code}")
        return _LANGUAGE_NAMES.get(code, code) if name.startswith("[") else name

    def retranslate(self) -> None:
        """Rebuild the form in the new language.

        The old widgets are deleted rather than left in the layout: they keep
        their signal connections, so a leftover checkbox would still write to
        the settings table after the form appeared to be rebuilt.
        """
        layout = self.layout()
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._editors.clear()
        self.build()
