"""Trial status, how to buy, and licence-key activation, in one dialog.

Every control has a visible label and an accessible name, the status text is
focusable so a screen reader can read it again, Enter in the key box
activates, and "Paste key and activate" pastes the clipboard and activates in
one step, so a pasted email works without finding the key box first.  The dialog never closes by itself, so the learner can read the
contact details at their own pace.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.licensing import (
    CONTACT_EMAIL,
    CONTACT_NAME,
    STATE_LICENSED,
    STATE_TRIAL,
    TRIAL_DAYS,
)
from app.licensing.keys import LicenseError

__all__ = ["LicenseDialog", "status_text"]


def status_text(tr, status) -> str:
    """One sentence describing *status* in the interface language."""
    if status.state == STATE_LICENSED:
        if status["expires"] is not None:
            return tr("license.statusLicensedUntil", name=status["name"],
                      date=status["expires"].isoformat())
        return tr("license.statusLicensed", name=status["name"])
    if status.state == STATE_TRIAL:
        return tr("license.statusTrial", days=status["days_left"], total=TRIAL_DAYS)
    return tr("license.statusEnded")


class _EnterActivates(QObject):
    """Enter in the multi-line key box activates instead of adding a line."""

    def __init__(self, dialog: "LicenseDialog") -> None:
        super().__init__(dialog)
        self.dialog = dialog

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API name
        if (event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.dialog.activate()
            return True
        return False


class LicenseDialog(QDialog):
    def __init__(self, context, parent: QWidget | None = None, *, reason: str = "") -> None:
        super().__init__(parent)
        self.context = context
        self.manager = context.license
        self.reason = reason
        self.setObjectName("licenseDialog")
        self.setMinimumWidth(560)
        tr = context.tr
        rtl = context.translator.is_rtl
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("license.title"))
        self.setAccessibleName(tr("license.title"))

        layout = QVBoxLayout(self)
        self.status = QLabel(self)
        self.status.setObjectName("licenseStatus")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByKeyboard
                                            | Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)

        self.contact = QLabel(self)
        self.contact.setObjectName("licenseContact")
        self.contact.setWordWrap(True)
        self.contact.setTextFormat(Qt.TextFormat.PlainText)
        self.contact.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.contact.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByKeyboard
                                             | Qt.TextInteractionFlag.TextSelectableByMouse)
        self.contact.setText(tr("license.contact", name=CONTACT_NAME, email=CONTACT_EMAIL))
        self.contact.setAccessibleName(self.contact.text())
        layout.addWidget(self.contact)

        contact_row = QHBoxLayout()
        self.email_button = QPushButton(tr("license.emailButton"), self)
        self.email_button.setObjectName("licenseEmail")
        self.email_button.setAccessibleName(tr("license.emailButton"))
        self.email_button.clicked.connect(self._email)
        self.copy_button = QPushButton(tr("license.copyEmail"), self)
        self.copy_button.setObjectName("licenseCopyEmail")
        self.copy_button.setAccessibleName(tr("license.copyEmail"))
        self.copy_button.clicked.connect(self._copy_email)
        contact_row.addWidget(self.email_button)
        contact_row.addWidget(self.copy_button)
        layout.addLayout(contact_row)

        self.key_label = QLabel(tr("license.keyLabel"), self)
        self.key = QPlainTextEdit(self)
        self.key.setObjectName("licenseKey")
        self.key.setTabChangesFocus(True)
        self.key.setFixedHeight(90)
        self.key.setAccessibleName(tr("license.keyLabel").replace("&", ""))
        self.key.setAccessibleDescription(tr("license.keyHint"))
        self.key_label.setBuddy(self.key)
        self._enter_filter = _EnterActivates(self)
        self.key.installEventFilter(self._enter_filter)
        layout.addWidget(self.key_label)
        layout.addWidget(self.key)

        buttons = QHBoxLayout()
        self.paste_button = QPushButton(tr("license.pasteActivate"), self)
        self.paste_button.setObjectName("licensePasteActivate")
        self.paste_button.setAccessibleName(tr("license.pasteActivate").replace("&", ""))
        self.paste_button.setAccessibleDescription(tr("license.pasteHint"))
        self.paste_button.clicked.connect(self.paste_and_activate)
        buttons.addWidget(self.paste_button)
        self.activate_button = QPushButton(tr("license.activate"), self)
        self.activate_button.setObjectName("licenseActivate")
        self.activate_button.setAccessibleName(tr("license.activate").replace("&", ""))
        self.activate_button.clicked.connect(self.activate)
        self.close_button = QPushButton(tr("common.close"), self)
        self.close_button.setObjectName("licenseClose")
        self.close_button.setAccessibleName(tr("common.close"))
        self.close_button.clicked.connect(self.accept)
        buttons.addWidget(self.activate_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self.refresh()
        self.status.setFocus()

    def refresh(self) -> None:
        tr = self.context.tr
        state = self.manager.status()
        text = status_text(tr, state)
        if self.reason and state.state != STATE_LICENSED:
            text = tr(self.reason) + " " + text
        self.status.setText(text)
        self.status.setAccessibleName(text)
        licensed = state.state == STATE_LICENSED
        self.key.setEnabled(True)
        self.activate_button.setEnabled(True)
        self.paste_button.setEnabled(True)
        if licensed:
            hint = tr("license.keyHint")
            self.key.setAccessibleDescription(hint)

    def _email(self) -> None:
        QDesktopServices.openUrl(QUrl(self.manager.purchase_mailto(self.context.translator.language)))

    def _copy_email(self) -> None:
        QApplication.clipboard().setText(CONTACT_EMAIL)
        self._say(self.context.tr("license.copied"))

    def _say(self, text: str) -> None:
        parent = self.parentWidget()
        if parent is not None and hasattr(parent, "announce"):
            parent.announce(text)

    def paste_and_activate(self) -> bool:
        """Put the clipboard text in the key box and activate it in one step."""
        text = QApplication.clipboard().text().strip()
        if not text:
            message = self.context.tr("license.clipboardEmpty")
            self.status.setText(message)
            self.status.setAccessibleName(message)
            self._say(message)
            self.paste_button.setFocus()
            return False
        self.key.setPlainText(text)
        return self.activate()

    def activate(self) -> bool:
        tr = self.context.tr
        try:
            self.manager.activate(self.key.toPlainText())
        except LicenseError as exc:
            message = tr({
                "signature": "license.error.signature",
                "version": "license.error.version",
                "expired": "license.error.expired",
            }.get(exc.code, "license.error.format"))
            box = QMessageBox(QMessageBox.Icon.Warning, tr("license.title"), message,
                              QMessageBox.StandardButton.Ok, self)
            box.setAccessibleDescription(message)
            if not getattr(self, "quiet", False):
                box.exec()
            self.status.setText(message)
            self.status.setAccessibleName(message)
            self.key.setFocus()
            return False
        self.refresh()
        self._say(self.status.text())
        self.status.setFocus()
        return True
