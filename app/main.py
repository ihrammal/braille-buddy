"""Application entry point.

``main()`` is what ``pyproject.toml`` points at.  It wires the real services
together in a fixed order: paths, logging, the database, settings, the
standards registry, the content library, progress, and only then Qt.  Building
Qt last means a failure in the data layer is reported as a message rather than
as a window that opens empty.
"""

from __future__ import annotations

import sys
from typing import Sequence

__all__ = ["main", "build_context", "run"]

EXIT_OK = 0
EXIT_ERROR = 1


def _report_startup_failure(message: str, detail: str = "") -> None:
    """Tell the learner, and whoever is holding their hand, why nothing opened.

    A windowed build has no console, so writing to ``stderr`` sends the only
    description of the failure into a stream that does not exist.  The message
    is shown in a dialog instead, with the technical detail in the log.
    """
    import logging

    logging.getLogger("braillebuddy.main").critical("startup failed: %s | %s", message, detail)
    if sys.stderr is not None:
        print(f"BrailleBuddy could not start: {message}", file=sys.stderr)
        if detail:
            print(detail, file=sys.stderr)
        return

    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance() or QApplication(sys.argv[:1])
        box = QMessageBox(QMessageBox.Icon.Critical, "BrailleBuddy", message)
        box.setAccessibleName("BrailleBuddy could not start")
        box.setAccessibleDescription(f"{message}. The technical detail is in the log file.")
        box.setText(message)
        box.exec()
        del app
    except Exception:  # noqa: BLE001 - reporting must never raise
        # Qt itself is what failed.  There is nowhere left to report to, and a
        # traceback on a stream that does not exist helps nobody, so the exit
        # code is the only signal.
        pass


def _fatal(message: str, detail: str = "") -> int:
    _report_startup_failure(message, detail)
    return EXIT_ERROR


def build_context():
    """Create every service the window needs.

    Returns:
        A populated :class:`~app.ui.screens.base.ScreenContext`.

    Raises:
        BrailleBuddyError: if the data layer cannot be prepared.
    """
    from app.config.app_config import get_config
    from app.config.i18n import set_translator
    from app.config.paths import get_paths
    from app.database.connection import get_database
    from app.database.repositories import (
        AttemptRepository,
        LessonRepository,
        ReviewRepository,
        SettingsRepository,
    )
    from app.lessons.engine import LessonEngine
    from app.lessons.loader import ContentLibrary
    from app.progress.review import ReviewEngine
    from app.progress.tracker import ProgressTracker
    from app.settings.settings import SettingsManager
    from app.speech.speech_service import SpeechService
    from app.standards.registry import StandardRegistry
    from app.ui.screens.base import ScreenContext

    paths = get_paths()
    paths.ensure_writable_dirs()
    paths.check_resources()

    database = get_database(paths.database_file)
    settings = SettingsManager(SettingsRepository(database))
    translator = set_translator(str(settings.get("ui_language", "en")))

    registry = StandardRegistry(paths.standards_dir, paths.user_standards_dir)
    content = ContentLibrary(paths.content_dir)
    tracker = ProgressTracker(
        LessonRepository(database),
        AttemptRepository(database),
        ReviewRepository(database),
        settings,
    )
    lesson_engine = LessonEngine(content, registry, tracker)
    lesson_engine.register_all()

    review_engine = ReviewEngine(ReviewRepository(database))
    speech = SpeechService(settings)
    from app.progress.exams import ExamService
    from app.licensing import LicenseManager
    license_manager = LicenseManager(paths.data_root)
    license_manager.ensure_trial_started()
    exams = ExamService(database, lesson_engine, tracker, paths.resource_root / 'assets/exam_policy.json')
    if settings.get("speech_enabled", False):
        speech.use_default_backend()

    return ScreenContext(
        translator=translator,
        settings=settings,
        lesson_engine=lesson_engine,
        tracker=tracker,
        review_engine=review_engine,
        speech=speech,
        registry=registry,
        config=get_config(),
        exams=exams,
        license=license_manager,
    )


def run(argv: Sequence[str] | None = None) -> int:
    """Start the application and return its exit code."""
    from app.utils.logging_setup import configure_logging

    configure_logging()

    try:
        context = build_context()
    except Exception as exc:
        from app.utils.errors import BrailleBuddyError

        detail = exc.technical_text() if isinstance(exc, BrailleBuddyError) else str(exc)
        return _fatal(str(exc), detail)

    from PySide6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow
    from app.ui.theme import apply_theme

    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("BrailleBuddy")
    app.setOrganizationName("BrailleBuddy")
    apply_theme(app, context.settings)

    window = MainWindow(context)
    window.show()
    from PySide6.QtCore import QTimer
    def startup_messages():
        window.show_welcome()
        window.check_license()
        window.check_for_updates()

    QTimer.singleShot(0, startup_messages)
    return app.exec()


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point."""
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
