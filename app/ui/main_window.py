"""The main window.

One navigation list drives a stack of screens.  The list is a real list widget
rather than a toolbar so that tab order, focus and the screen reader's landmark
navigation all work without custom key handling.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.accessibility.announcer import Announcer
from app.ui.screens import SCREEN_CLASSES, ScreenContext
from app.ui.theme import apply_theme

__all__ = ["MainWindow"]

_ROLE = Qt.ItemDataRole.UserRole

#: Number keys that jump straight to a screen, so a learner who knows the layout
#: never has to step through the list.  The order matches ``SCREEN_CLASSES``.
_NAV_SHORTCUTS = ("1", "2", "3", "4", "5", "6", "7", "8", "9")

#: Where learners reach the developer.
CONTACT_EMAIL = "iman.rammal@gmail.com"

#: The About links: (label key, address, what is shown beside the label).
ABOUT_LINKS = (
    ("about.github", "https://github.com/ihrammal/braille-buddy",
     "github.com/ihrammal/braille-buddy"),
    ("about.email", f"mailto:{CONTACT_EMAIL}", CONTACT_EMAIL),
    ("about.youtube", "https://www.youtube.com/@ihrammal", "youtube.com/@ihrammal"),
    ("about.telegram", "https://t.me/ihrammal", "t.me/ihrammal"),
    ("about.facebook", "https://www.facebook.com/sawaaccess", "facebook.com/sawaaccess"),
    ("about.x", "https://x.com/ihrammal", "x.com/ihrammal"),
    ("about.tiktok", "https://www.tiktok.com/@ihrammal", "tiktok.com/@ihrammal"),
)

#: The translation key of each screen's name, for the Go to menu.
_SCREEN_TITLE_KEYS = {
    "home": "nav.home",
    "lesson": "nav.lessons",
    "practice": "nav.practice",
    "progress": "nav.progress",
    "reference": "nav.reference",
    "help": "nav.help",
    "exams": "exam.title",
}


class MainWindow(QMainWindow):
    """Hosts every screen and routes navigation, announcements and language."""

    def __init__(self, context: ScreenContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self._screens: dict[str, object] = {}
        self._building = False
        self._last_language = ""
        self._installing_language = False
        self._closing = False

        self.announcer = Announcer(self)
        self.setWindowTitle(context.tr("app.title"))
        self._build_menu()
        self._build_ui()
        apply_theme(_application(), context.settings)
        self._install_language(context.settings.get("ui_language", "en"))

    def show_welcome(self) -> None:
        """Offer interface-language selection before starting the lesson."""
        from app.ui.lifecycle import LifecycleDialog
        if not self.context.settings.get("show_welcome_message", True):
            return
        dialog = LifecycleDialog(self.context, "welcome", self)
        dialog.exec()
        self.context.settings.set("show_welcome_message", dialog.show_again.isChecked())
        self.context.settings.set("first_run_complete", True)
        self._nav.setFocus(Qt.FocusReason.OtherFocusReason)

    # ---------------------------------------------------------------- licence
    def check_license(self) -> None:
        """At start-up: open the licence dialog when the trial has ended, and
        remind the learner once a day during the last week of the trial."""
        manager = self.context.license
        if manager is None or not self.isVisible():
            return
        status = manager.status()
        if not status.unlocked:
            self.show_license("license.ended")
        elif manager.should_remind_today():
            self.show_license("license.reminder")
        self._update_title()

    def show_license(self, reason: str = "") -> None:
        """Show trial status, how to buy, and the licence-key box."""
        from app.ui.license_dialog import LicenseDialog
        if self.context.license is None:
            return
        dialog = LicenseDialog(self.context, self, reason=reason if isinstance(reason, str) else "")
        dialog.exec()
        self._update_title()
        home = self._screens.get("home")
        if home is not None and hasattr(home, "refresh_license"):
            home.refresh_license()

    def _update_title(self) -> None:
        """Keep the trial state in the window title, where NVDA reads it with
        Insert+T, so the learner can check it from anywhere."""
        title = self.context.tr("app.title")
        manager = self.context.license
        if manager is not None:
            from app.licensing import STATE_LICENSED, STATE_TRIAL
            status = manager.status()
            if status.state == STATE_TRIAL:
                title += " - " + self.context.tr("license.titleTrial", days=status["days_left"])
            elif status.state != STATE_LICENSED:
                title += " - " + self.context.tr("license.titleEnded")
        self.setWindowTitle(title)

    def _toggle_auto_updates(self, checked: bool = False) -> None:
        self.context.settings.set("check_updates_automatically", bool(checked))
        key = "updates.autoOn" if checked else "updates.autoOff"
        self.announcer.announce(self.context.tr(key))

    def check_for_updates(self, manual: bool = False) -> None:
        """Look for a newer release on GitHub, outside the UI thread.

        At startup this runs only when the learner keeps automatic checks on
        (Help menu or Settings). Help, Check for updates (Ctrl+U) always runs
        and always answers: a newer version, up to date, or not reachable.
        """
        from app.updates import API_URL, RELEASES_URL, UpdateCheck
        if not API_URL or not RELEASES_URL or not self.isVisible():
            return
        if not manual and not self.context.settings.get("check_updates_automatically", True):
            return
        running = getattr(self, "_update_check", None)
        # The automatic check runs once a session; a requested one waits only for a running check.
        if running is not None and (not manual or running.isRunning()):
            return
        self._update_check = UpdateCheck(self.context.config.version, self)
        self._update_check.update_found.connect(self._offer_update)
        if manual:
            self.announcer.announce(self.context.tr("updates.checking"))
            self._update_check.up_to_date.connect(lambda: self._update_result("updates.upToDate"))
            self._update_check.failed.connect(lambda: self._update_result("updates.failed"))
        _application().aboutToQuit.connect(self._update_check.wait)
        self._update_check.start()

    def _update_result(self, key: str) -> None:
        """Answer a check the learner asked for, in a message a screen reader reads."""
        if not self.isVisible():
            return
        tr = self.context.tr
        text = tr(key, version=str(getattr(self.context.config, "version", "") or ""))
        box = QMessageBox(self)
        box.setWindowTitle(tr("updates.title"))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        box.setAccessibleName(tr("updates.title"))
        box.setAccessibleDescription(text)
        box.exec()

    def _offer_update(self, update) -> None:
        from pathlib import Path
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from app.config.paths import get_paths
        from app.updates import RELEASES_URL, UpdateDownload, UpdateInfo
        if not self.isVisible():
            return
        tr = self.context.tr
        info = update if isinstance(update, UpdateInfo) else UpdateInfo(
            tag=str(update), version=str(update).lstrip("vV"), page_url=RELEASES_URL
        )
        box = QMessageBox(self)
        box.setWindowTitle(tr("updates.title"))
        if info.can_verify:
            box.setText(tr("updates.availableVerified", version=info.tag))
            download = box.addButton(tr("updates.downloadInstall"), QMessageBox.ButtonRole.AcceptRole)
        else:
            box.setText(tr("updates.available", version=info.tag))
            download = box.addButton(tr("updates.download"), QMessageBox.ButtonRole.AcceptRole)
        box.setAccessibleName(tr("updates.title"))
        box.setAccessibleDescription(box.text())
        box.setTextFormat(Qt.TextFormat.PlainText)
        later = box.addButton(tr("updates.later"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(later)
        box.exec()
        if box.clickedButton() is not download:
            return
        if not info.can_verify:
            QDesktopServices.openUrl(QUrl(info.page_url or RELEASES_URL))
            return
        target = Path(get_paths().data_root) / "updates" / f"BrailleBuddy-Setup-{info.version}.exe"
        self.announcer.announce(tr("updates.downloading", version=info.tag))
        self._update_download = UpdateDownload(info, target, self)
        self._update_download.downloaded.connect(self._install_downloaded_update)
        self._update_download.failed.connect(lambda _err: self._update_result("updates.downloadFailed"))
        _application().aboutToQuit.connect(self._update_download.wait)
        self._update_download.start()

    def _install_downloaded_update(self, path_str: str) -> None:
        from pathlib import Path
        from app.updates import launch_installer
        if not self.isVisible():
            return
        tr = self.context.tr
        box = QMessageBox(self)
        box.setWindowTitle(tr("updates.readyTitle"))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(tr("updates.readyBody"))
        box.setAccessibleName(tr("updates.readyTitle"))
        box.setAccessibleDescription(box.text())
        install = box.addButton(tr("updates.runInstaller"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("updates.later"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(install)
        box.exec()
        if box.clickedButton() is install:
            try:
                launch_installer(Path(path_str))
            except Exception:
                self._update_result("updates.launchFailed")

    def closeEvent(self, event) -> None:
        """Keep lesson data and exit feedback available until exit is accepted."""
        from app.ui.lifecycle import LifecycleDialog
        if self._closing:
            event.ignore()
            return
        current = self._current_screen()
        if hasattr(current, "leave") and not self._confirm_leave(current):
            event.ignore()
            return
        self._closing = True
        try:
            if self.context.settings.get("show_exit_message", True) and self.isVisible():
                dialog = LifecycleDialog(self.context, "exit", self)
                if dialog.exec() != dialog.DialogCode.Accepted:
                    event.ignore()
                    return
                self.context.settings.set("show_exit_message", dialog.show_again.isChecked())
            if hasattr(current, "leave"):
                current.leave()
            self.context.speech.stop()
            event.accept()
        finally:
            self._closing = False

    # ------------------------------------------------------------------- menus
    def _build_menu(self) -> None:
        """The menu bar: every action in the application, in one place.

        A menu bar is a landmark a screen reader can jump to directly, and the
        platform already lets Alt or F10 reach it.  Every keyboard shortcut in
        the application is also an item here, with its keys shown beside it, so
        a learner who has not memorised a shortcut can still find the action by
        reading the menus.
        """
        bar = QMenuBar(self)
        bar.setObjectName("mainMenuBar")
        self.setMenuBar(bar)
        self._menus: list[tuple[QMenu, str]] = []
        self._menu_texts: list[tuple[QAction, str]] = []

        application_menu = self._add_menu(bar, "applicationMenu", "menu.file")
        self._menu_settings = self._add_action(
            application_menu, "menu.settings", "Alt+S", self._go_to_settings
        )
        self._add_action(application_menu, "settings.exportProgress", "", self._export_progress)
        self._add_action(application_menu, "settings.importProgress", "", self._import_progress)
        application_menu.addSeparator()
        self._menu_exit = self._add_action(application_menu, "menu.exit", "Ctrl+Q", self.close)

        # Go to: every screen, plus next / previous screen.  Ctrl+Tab is the
        # Windows convention for moving between the pages of a window, which
        # is what the screen list is.
        navigate_menu = self._add_menu(bar, "navigateMenu", "menu.navigate")
        self._nav_actions: list[QAction] = []
        for key, screen_class in zip(_NAV_SHORTCUTS, SCREEN_CLASSES, strict=False):
            screen_id = screen_class.screen_id
            action = self._add_action(
                navigate_menu,
                _SCREEN_TITLE_KEYS.get(screen_id, "nav.home"),
                f"Alt+{key}",
                lambda _c=False, target=screen_id: self.navigate(target),
            )
            action.setObjectName(f"navShortcut_{screen_id}")
            self._nav_actions.append(action)
        navigate_menu.addSeparator()
        self._add_action(navigate_menu, "menu.nextScreen", "Ctrl+Tab", lambda: self._step_screen(1))
        self._add_action(
            navigate_menu, "menu.previousScreen", "Ctrl+Shift+Tab", lambda: self._step_screen(-1)
        )

        # Lessons: start, choose and work through a lesson from the menu bar.
        # The level and lesson lists are filled each time the menu opens, so
        # they always match the current learning language and level.
        lessons_menu = self._add_menu(bar, "lessonsMenu", "nav.lessons")
        self._add_action(lessons_menu, "menu.continueLesson", "Ctrl+L", self._continue_lesson)
        self._level_menu = self._add_menu(lessons_menu, "levelMenu", "menu.level")
        self._level_menu.aboutToShow.connect(self._fill_level_menu)
        self._lesson_menu = self._add_menu(lessons_menu, "openLessonMenu", "menu.openLesson")
        self._lesson_menu.aboutToShow.connect(self._fill_lesson_menu)
        lessons_menu.addSeparator()
        self._add_action(lessons_menu, "home.learnEnglish", "", lambda: self._learn("en"))
        self._add_action(lessons_menu, "home.learnArabic", "", lambda: self._learn("ar"))
        self._add_action(lessons_menu, "home.learnNemeth", "", lambda: self._learn("nemeth"))
        lessons_menu.addSeparator()
        self._add_action(
            lessons_menu, "menu.previousStep", "Ctrl+PgUp", lambda: self._lesson_do("previous_step")
        )
        self._add_action(
            lessons_menu, "menu.nextStep", "Ctrl+PgDown", lambda: self._lesson_do("next_step")
        )
        self._add_action(lessons_menu, "lesson.hint", "Ctrl+H", lambda: self._lesson_do("hint"))
        self._add_action(lessons_menu, "lesson.listen", "Ctrl+R", lambda: self._lesson_do("listen"))

        # Help, in the same order as the other apps: guides, then problems,
        # then the licence and About.
        help_menu = self._add_menu(bar, "helpMenu", "nav.help")
        self._menu_help = self._add_action(
            help_menu, "menu.helpTopics", "F1", lambda: self.open_help_page("__contents__")
        )
        self._menu_shortcuts = self._add_action(
            help_menu, "help.shortcuts", "Ctrl+Shift+K", self._show_shortcuts
        )
        self._add_action(
            help_menu, "menu.findingLessons", "", lambda: self._show_help_topic("finding-lessons")
        )
        self._add_action(
            help_menu, "menu.accessibilityGuide", "", lambda: self._show_help_topic("keyboard-navigation")
        )
        self._add_action(help_menu, "menu.repeat", "Ctrl+Shift+R", self.announcer.repeat)
        help_menu.addSeparator()
        self._add_action(help_menu, "menu.reportProblem", "", self._report_problem)
        # The same shortcut as TextBridge and Accessible Media Transcriber.
        self._add_action(help_menu, "menu.contact", "Ctrl+Alt+C",
                         lambda: self._show_help_topic("about-contact"))
        help_menu.addSeparator()
        self._add_action(help_menu, "menu.checkUpdates", "Ctrl+U",
                         lambda: self.check_for_updates(manual=True))
        self._menu_auto_updates = self._add_action(
            help_menu, "menu.autoUpdates", "", self._toggle_auto_updates
        )
        self._menu_auto_updates.setCheckable(True)
        self._menu_auto_updates.setChecked(
            bool(self.context.settings.get("check_updates_automatically", True))
        )
        help_menu.addSeparator()
        self._menu_license = self._add_action(
            help_menu, "license.menu", "Ctrl+F12", self.show_license
        )
        self._add_action(help_menu, "menu.about", "", self._show_about)

        # Access letters, as in TextBridge: Alt+F, Alt+G, Alt+L, Alt+H, then one letter per item.
        from app.ui.access_keys import assign_menu_bar
        bar.setAccessibleName(self.context.tr("nav.menuBar"))
        assign_menu_bar(bar)

    def _add_menu(self, parent, object_name: str, key: str) -> QMenu:
        menu = parent.addMenu(self.context.tr(key))
        menu.setObjectName(object_name)
        self._menus.append((menu, key))
        return menu

    def open_help_page(self, topic_id: str) -> bool:
        """Open one help topic as a web page, like TextBridge's Help menu.

        When no browser can be started, the Help screen opens at that topic
        instead, so the help is always reachable.  Returns True when the
        browser was started.
        """
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from app.config.i18n import get_translator
        from app.config.paths import get_paths
        from app.ui.help_pages import write_help_pages

        try:
            pages = write_help_pages(get_paths().data_root / "help", get_translator().language)
        except OSError:
            pages = {}
        page = pages.get(topic_id) or pages.get("__contents__")
        if page is not None and QDesktopServices.openUrl(QUrl.fromLocalFile(str(page))):
            self.announcer.announce(self.context.tr("help.openingPage"))
            return True
        if topic_id == "__shortcuts__":
            self.navigate("help")
            screen = self._screens.get("help")
            if screen is not None:
                screen.show_shortcuts()
        elif topic_id == "__contents__":
            self.navigate("help")
        else:
            self._show_help_topic_in_app(topic_id)
        return False

    def _show_help_topic(self, topic_id: str) -> None:
        """Help menu items: the topic's web page, or the Help screen."""
        self.open_help_page(topic_id)

    def _show_help_topic_in_app(self, topic_id: str) -> None:
        """Open the Help screen at one topic, with focus on its text."""
        self.navigate("help")
        screen = self._screens.get("help")
        if screen is not None:
            screen.show_topic(topic_id)

    def _report_problem(self) -> None:
        """Open an email draft to the developer; nothing is attached."""
        from urllib.parse import quote

        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        version = str(getattr(self.context.config, "version", "") or "")
        subject = quote(f"BrailleBuddy {version} problem report")
        QDesktopServices.openUrl(QUrl(f"mailto:{CONTACT_EMAIL}?subject={subject}"))

    def _show_shortcuts(self) -> None:
        """Ctrl+Shift+K: the shortcut tables as a web page."""
        self.open_help_page("__shortcuts__")

    def _add_action(self, menu: QMenu, key: str, shortcut: str, handler) -> QAction:
        """Add an action with its translated label and a keyboard shortcut."""
        action = QAction(self.context.tr(key), self)
        action.setObjectName(f"{menu.objectName()}Action_{key.replace('.', '_')}")
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
            # The shortcut is a convenience, not the only route: the action
            # stays in the menu, so a learner who cannot use the key
            # combination can still reach it by opening the menu.
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        action.triggered.connect(handler)
        menu.addAction(action)
        self._menu_texts.append((action, key))
        return action

    def settings_dialog(self, tab: str = "general"):
        """A Settings window for this window, not yet shown."""
        from app.ui.settings_dialog import SettingsDialog

        dialog = SettingsDialog(self.context, self, tab=tab)
        dialog.applied.connect(self._settings_applied)
        return dialog

    def _go_to_settings(self, _checked: bool = False, tab: str = "general") -> None:
        """Open the Settings window; focus comes back where it was."""
        focused = _application().focusWidget()
        dialog = self.settings_dialog(tab)
        dialog.exec()
        dialog.deleteLater()
        if focused is not None:
            try:
                focused.setFocus(Qt.FocusReason.OtherFocusReason)
            except RuntimeError:  # rebuilt in another language meanwhile
                self._focus_screens()

    def _settings_applied(self, keys: list) -> None:
        """Make saved settings take effect: theme, language, every screen."""
        apply_theme(_application(), self.context.settings)
        self.announcer.enabled = bool(self.context.settings.get("screen_reader_compat", True))
        if "check_updates_automatically" in keys or not keys:
            self._menu_auto_updates.setChecked(
                bool(self.context.settings.get("check_updates_automatically", True)))
        self._on_screen_changed()

    def _export_progress(self) -> None:
        dialog = self.settings_dialog("data")
        dialog._export_progress()
        dialog.deleteLater()

    def _import_progress(self) -> None:
        dialog = self.settings_dialog("data")
        dialog._import_progress()
        dialog.deleteLater()

    def _step_screen(self, delta: int) -> None:
        """Move to the next or previous screen, wrapping at either end."""
        ids = list(self._screens)
        current = getattr(self._current_screen(), "screen_id", ids[0])
        index = ids.index(current) if current in ids else 0
        self.navigate(ids[(index + delta) % len(ids)])

    def _continue_lesson(self) -> None:
        engine = self.context.lesson_engine
        entry = engine.continue_target(self.context.language, self.context.category)
        if entry is None:
            self.announce(self.context.tr("track.empty"), True)
            return
        self.open_lesson(entry.lesson_id)

    def _learn(self, language: str) -> None:
        self.navigate("home")
        self._screens["home"]._learn(language)

    def _lesson_do(self, name: str) -> None:
        """Run a lesson command, or say why there is nothing to run it on."""
        lesson = self._screens.get("lesson")
        if lesson is None or not lesson.has_session():
            self.announce(self.context.tr("lesson.noLessonOpen"), True)
            return
        if self._current_screen() is not lesson:
            self.navigate("lesson")
        getattr(lesson, name)()

    def _fill_level_menu(self) -> None:
        """One checkable item per level of the current learning language."""
        menu = self._level_menu
        menu.clear()
        for category in self.context.lesson_engine.categories(self.context.language):
            action = menu.addAction(_track_name(self.context.tr, category))
            action.setCheckable(True)
            action.setChecked(category == self.context.category)
            action.triggered.connect(lambda _c=False, value=category: self._choose_level(value))
        from app.ui.access_keys import assign_menu
        assign_menu(menu)

    def _choose_level(self, category: str) -> None:
        self.context.settings.set("learning_category", category)
        self.navigate("home")
        home = self._screens["home"]
        home.became_active()
        home._list.setFocus(Qt.FocusReason.OtherFocusReason)
        self.announce(_track_name(self.context.tr, category))

    def _fill_lesson_menu(self) -> None:
        """Every lesson of the current track, with its status in the name."""
        menu = self._lesson_menu
        menu.clear()
        tr = self.context.tr
        engine = self.context.lesson_engine
        language, category = self.context.language, self.context.category
        try:
            entries = [
                entry for entry in engine.lessons(language, category)
                if engine.safety_for(entry.lesson_id).is_safe
            ]
        except Exception:
            entries = []
        if not entries:
            empty = menu.addAction(tr("menu.noLessons"))
            empty.setEnabled(False)
            return
        statuses = self.context.tracker.lesson_statuses(engine.track_id(language, category))
        status_keys = {"completed": "lesson.completed", "in_progress": "lesson.inProgress"}
        for index, entry in enumerate(entries, start=1):
            record = statuses.get(entry.lesson_id)
            label = f"{index}. {entry.title}"
            if record is not None and record.status in status_keys:
                label += f" ({tr(status_keys[record.status])})"
            # A literal "&" in a lesson title must not become an access letter.
            action = menu.addAction(label.replace("&", "&&"))
            action.triggered.connect(lambda _c=False, value=entry.lesson_id: self.open_lesson(value))

    def _show_about(self) -> None:
        """About BrailleBuddy: version, author, edition and working links.

        The text is in a read-only browser so a screen reader reads it line by
        line, headings can be jumped to, and every link opens with Enter.
        """
        import html

        from PySide6.QtWidgets import QDialog, QPushButton, QTextBrowser, QVBoxLayout

        tr = self.context.tr
        version = str(getattr(self.context.config, "version", "") or "")
        edition = ""
        if self.context.license is not None:
            from app.ui.license_dialog import status_text

            edition = status_text(tr, self.context.license.status())
        links = "".join(
            f'<li><a href="{url}">{html.escape(tr(key))}</a>: {html.escape(shown)}</li>'
            for key, url, shown in ABOUT_LINKS
        )
        page = (
            f"<h1>{html.escape(tr('menu.about'))}</h1>"
            f"<p>{html.escape(tr('menu.aboutText', version=version))}</p>"
            + (f"<p>{html.escape(edition)}</p>" if edition else "")
            + f"<h2>{html.escape(tr('about.links'))}</h2><ul>{links}</ul>"
        )
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("menu.about"))
        dialog.setAccessibleName(tr("menu.about"))
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser(dialog)
        browser.setObjectName("aboutText")
        browser.setOpenExternalLinks(True)
        browser.setHtml(page)
        browser.setAccessibleName(tr("menu.about"))
        layout.addWidget(browser, 1)
        close = QPushButton(tr("common.close"), dialog)
        close.setDefault(True)
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.resize(640, 480)
        browser.setFocus()
        dialog.exec()

    # --------------------------------------------------------------------- ui
    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._nav = QListWidget(central)
        self._nav.setObjectName("mainNavigation")
        self._nav.setFixedWidth(200)
        # "Screens", not "menu": the menu bar is a different control, and one
        # shared name made a screen reader mix the two up.
        self._nav.setAccessibleName(self.context.tr("nav.screens"))
        self._nav.setAccessibleDescription(self.context.tr("nav.screensHint"))
        # Arrows only move through the list; Enter (or a click) opens the
        # screen and puts focus inside it.  Opening a screen on every arrow
        # press made the screen reader read the list and the new screen at
        # once, and left focus in the list, where Enter did nothing.
        self._nav.itemActivated.connect(self._on_nav_activated)
        self._nav.itemClicked.connect(self._on_nav_activated)
        layout.addWidget(self._nav)

        right = QWidget(central)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self._stack = QStackedWidget(right)
        right_layout.addWidget(self._stack, 1)

        self.announcer.region.setParent(right)
        right_layout.addWidget(self.announcer.region)

        layout.addWidget(right, 1)
        self.setCentralWidget(central)

        for screen_class in SCREEN_CLASSES:
            screen = self._make_screen(screen_class)
            self._screens[screen.screen_id] = screen
            self._stack.addWidget(screen)
        self._fill_nav()

    def _make_screen(self, screen_class):
        screen = screen_class(self.context, self._stack)
        screen.navigate.connect(self.navigate)
        screen.open_lesson.connect(self.open_lesson)
        screen.announce.connect(self.announce)
        screen.changed.connect(self._on_screen_changed)
        screen.back.connect(self._focus_screens)
        return screen

    def _rebuild_screens_in_new_language(self) -> None:
        """Build each screen again so every label, list and name is in the new language.

        A screen's own retranslate() only refreshes some of its text, which left
        English labels inside an Arabic window after a language switch. Kept as
        they are: Settings (the switch is made there, and it rebuilds its own
        form) and a lesson or practice session in progress, so no work is lost.
        """
        current = self._current_screen()
        current_id = getattr(current, "screen_id", None)
        for index, screen_class in enumerate(SCREEN_CLASSES):
            old = self._screens.get(screen_class.screen_id)
            if old is None:
                continue
            if getattr(old, "_session", None) is not None:
                old.retranslate()
                continue
            fresh = self._make_screen(screen_class)
            position = self._stack.indexOf(old)
            self._stack.insertWidget(position, fresh)
            self._stack.removeWidget(old)
            old.deleteLater()
            self._screens[screen_class.screen_id] = fresh
            if screen_class.screen_id == current_id:
                self._stack.setCurrentWidget(fresh)
                fresh.became_active()

    def open_lesson(self, lesson_id: str) -> None:
        """Start *lesson_id* in the lesson screen and show it."""
        lesson = self._screens.get("lesson")
        if lesson is None:
            return
        if not self.context.is_unlocked():
            self.show_license("license.locked")
            return
        lesson.start(lesson_id)
        self.navigate("lesson")

    def _fill_nav(self) -> None:
        self._nav.blockSignals(True)
        self._nav.clear()
        for screen in self._screens.values():
            item = QListWidgetItem(screen.title())
            item.setData(_ROLE, screen.screen_id)
            self._nav.addItem(item)
        self._nav.blockSignals(False)
        # Refilling empties the list.  Without putting the current screen back
        # the list has no current item, and a screen reader on it reads nothing.
        current = self._current_screen() if hasattr(self, "_stack") else None
        if current is not None:
            self._select_nav(current.screen_id)

    # -------------------------------------------------------------- navigation
    def navigate(self, screen_id: str) -> None:
        """Show the screen with *screen_id*, with focus inside it."""
        if screen_id == "license":
            self.show_license("license.locked")
            return
        if screen_id == "settings":
            self._go_to_settings()
            return
        if screen_id not in self._screens:
            return
        index = self._index_of(screen_id)
        if index < 0:
            return
        current = self._current_screen()
        if current is not self._screens[screen_id] and hasattr(current, "leave"):
            if not self._confirm_leave(current):
                return
            current.leave()
        self._stack.setCurrentIndex(index)
        self._select_nav(screen_id)
        self._announce_screen(self._screens[screen_id])

    def _on_nav_activated(self, current: QListWidgetItem) -> None:
        """Enter or a click on a screen's name: open it, focus inside it."""
        screen_id = current.data(_ROLE) if current is not None else None
        if not screen_id:
            return
        if self._current_screen() is self._screens.get(screen_id):
            self._announce_screen(self._screens[screen_id])
        else:
            self.navigate(screen_id)

    def _focus_screens(self) -> None:
        """Escape on a screen: back to the Screens list, on that screen's name."""
        current = self._current_screen()
        if current is not None:
            self._select_nav(current.screen_id)
        self._nav.setFocus(Qt.FocusReason.OtherFocusReason)

    def _index_of(self, screen_id: str) -> int:
        for index in range(self._stack.count()):
            if self._stack.widget(index).screen_id == screen_id:
                return index
        return -1

    def _select_nav(self, screen_id: str) -> None:
        for row in range(self._nav.count()):
            if self._nav.item(row).data(_ROLE) == screen_id:
                self._nav.blockSignals(True)
                self._nav.setCurrentRow(row)
                self._nav.blockSignals(False)
                return

    def _current_screen(self):
        return self._stack.currentWidget()

    def _confirm_leave(self, screen) -> bool:
        """Ask before abandoning work, but only when there is work to abandon."""
        if not self.context.settings.get("confirm_leave_lesson", True):
            return True
        if not screen.is_in_progress():
            return True
        answer = QMessageBox.question(
            self,
            self.context.tr("lesson.exitTitle"),
            self.context.tr("lesson.exitBody"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ------------------------------------------------------------- announcements
    def announce(self, message: str, visible: bool = False) -> None:
        """Send *message* to the screen reader."""
        self.announcer.enabled = bool(self.context.settings.get("screen_reader_compat", True))
        self.announcer.announce(message, visible=visible)

    def _announce_screen(self, screen) -> None:
        screen.became_active()
        self.announce(screen.title())
        if self.context.settings.get("focus_on_screen_change", True):
            screen.focus_first()

    def _on_screen_changed(self) -> None:
        self._fill_nav()
        wanted = str(self.context.settings.get("ui_language", self._last_language))
        # While a language is being installed every screen rebuilds, and a
        # rebuild can write a setting and emit ``changed`` again.  Acting on
        # that here would read the setting the screen just wrote and undo the
        # language the user is in the middle of switching to.
        if not self._installing_language and wanted != self._last_language:
            self._install_language(wanted)
        self._current_screen().became_active()

    # ---------------------------------------------------------------- language
    def _install_language(self, language: str) -> None:
        from app.config.i18n import set_translator
        from app.ui.localization import configure_qt_language

        code = str(language or "en")
        if code == self._last_language:
            return
        self._last_language = code
        self._installing_language = True
        try:
            translator = set_translator(code)
            self.context.translator = translator
            configure_qt_language(translator.language)
            self.setLayoutDirection(
                Qt.LayoutDirection.RightToLeft if translator.is_rtl else Qt.LayoutDirection.LeftToRight
            )
            self._update_title()
            self.setAccessibleName(translator.tr("app.title"))
            self._nav.setAccessibleName(translator.tr("nav.screens"))
            self._nav.setAccessibleDescription(translator.tr("nav.screensHint"))
            self.announcer.region.setAccessibleName(translator.tr("status"))
            self.announcer.clear()
            apply_theme(_application(), self.context.settings)
            self._retranslate_menu()
            self._rebuild_screens_in_new_language()
        finally:
            self._installing_language = False
        self._fill_nav()

    def _retranslate_menu(self) -> None:
        """Put the menu labels in the new language.

        A ``QMenuBar`` does not retranslate itself when the layout direction
        changes, so a menu left in the previous language would read as English
        inside an otherwise Arabic window.
        """
        translator = self.context.translator
        for action, key in self._menu_texts:
            action.setText(translator.tr(key))
        for menu, key in self._menus:
            menu.setTitle(translator.tr(key))
        self.menuBar().setAccessibleName(translator.tr("nav.menuBar"))
        from app.ui.access_keys import assign_menu_bar
        assign_menu_bar(self.menuBar())


def _track_name(tr, category: str) -> str:
    """The translated name of a level, or its id when there is no translation."""
    key = f"track.{category}"
    label = tr(key)
    return category if label == key else label


def _application():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance()
