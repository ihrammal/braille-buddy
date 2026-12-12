"""Localized, keyboard-operable welcome and goodbye messages."""
from __future__ import annotations
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

class LifecycleDialog(QDialog):
    """Keep messages open until the learner has finished reading them."""
    def __init__(self, context, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self.kind = kind
        self.setObjectName(kind + "Dialog")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        self.language = QComboBox(self)
        self.language.addItem("English", "en")
        self.language.addItem("العربية", "ar")
        self.language.setCurrentIndex(1 if context.translator.language == "ar" else 0)
        self.language.setVisible(kind == "welcome")
        layout.addWidget(self.language)
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByKeyboard | Qt.TextInteractionFlag.TextSelectableByMouse)
        self.message.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout.addWidget(self.message)
        self.show_again = QCheckBox(self)
        self.show_again.setChecked(True)
        layout.addWidget(self.show_again)
        buttons = QHBoxLayout()
        self.cancel = QPushButton(self)
        self.cancel.setVisible(kind == "exit")
        self.cancel.clicked.connect(self.reject)
        buttons.addWidget(self.cancel)
        self.proceed = QPushButton(self)
        self.proceed.setDefault(True)
        self.proceed.clicked.connect(self.accept)
        buttons.addWidget(self.proceed)
        layout.addLayout(buttons)
        self.language.currentIndexChanged.connect(self._language_changed)
        self.retranslate()
        self.proceed.setFocus()

    def _language_changed(self) -> None:
        code = str(self.language.currentData())
        self.context.settings.set("ui_language", code)
        parent = self.parentWidget()
        if parent is not None:
            parent._install_language(code)
        self.retranslate()

    def retranslate(self) -> None:
        tr = self.context.tr
        title = tr("lifecycle.welcomeTitle" if self.kind == "welcome" else "lifecycle.exitTitle")
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self.context.translator.is_rtl else Qt.LayoutDirection.LeftToRight)
        self.message.setText(tr("lifecycle.welcomeBody" if self.kind == "welcome" else "lifecycle.exitBody"))
        self.message.setAccessibleName(self.message.text())
        self.language.setAccessibleName(tr("settings.uiLanguage"))
        self.show_again.setText(tr("lifecycle.showAgain"))
        self.show_again.setAccessibleName(self.show_again.text())
        self.proceed.setText(tr("common.continue" if self.kind == "welcome" else "menu.exit"))
        self.proceed.setAccessibleName(self.proceed.text())
        self.cancel.setText(tr("common.cancel"))
        self.cancel.setAccessibleName(self.cancel.text())
