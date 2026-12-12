"""Shared pytest fixtures.

Every test runs against a temporary database and the repository's real
``standards/`` and ``content/`` directories, so the suite checks the data a
user actually ships rather than a hand-made fixture that can drift from it.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.braille.engine import BrailleEngine  # noqa: E402
from app.database.connection import Database  # noqa: E402
from app.database.repositories import (  # noqa: E402
    AttemptRepository,
    LessonRepository,
    ReviewRepository,
    SettingsRepository,
)
from app.lessons.engine import LessonEngine  # noqa: E402
from app.lessons.loader import ContentLibrary  # noqa: E402
from app.progress.review import ReviewEngine  # noqa: E402
from app.progress.tracker import ProgressTracker  # noqa: E402
from app.settings.settings import SettingsManager  # noqa: E402
from app.standards.registry import StandardRegistry  # noqa: E402


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def standards_root(repo_root: Path) -> Path:
    return repo_root / "standards"


@pytest.fixture(scope="session")
def content_root(repo_root: Path) -> Path:
    return repo_root / "content"


@pytest.fixture(scope="session")
def registry(standards_root: Path) -> StandardRegistry:
    return StandardRegistry(standards_root)


@pytest.fixture(scope="session")
def content(content_root: Path) -> ContentLibrary:
    return ContentLibrary(content_root)


@pytest.fixture(scope="session")
def ueb(registry: StandardRegistry) -> BrailleEngine:
    return BrailleEngine(registry.standard_for("en"))


@pytest.fixture(scope="session")
def arabic(registry: StandardRegistry) -> BrailleEngine:
    return BrailleEngine(registry.standard_for("ar"))


@pytest.fixture()
def database(tmp_path: Path) -> Database:
    db = Database(tmp_path / "test.db")
    yield db
    db.close()


@pytest.fixture()
def repositories(database: Database) -> dict[str, object]:
    return {
        "lessons": LessonRepository(database),
        "attempts": AttemptRepository(database),
        "reviews": ReviewRepository(database),
        "settings": SettingsRepository(database),
    }


@pytest.fixture()
def tracker(repositories: dict[str, object], settings_manager: SettingsManager) -> ProgressTracker:
    """A tracker wired to a real ``SettingsManager``.

    The application passes the manager, and it exposes the internal-storage
    helpers the tracker uses to cache each lesson's symbol list.  Since 4B the
    ``SettingsRepository`` exposes the same helpers, so the bare repository
    works too; the manager is kept because it is what the application wires.
    """
    return ProgressTracker(
        repositories["lessons"],  # type: ignore[arg-type]
        repositories["attempts"],  # type: ignore[arg-type]
        repositories["reviews"],  # type: ignore[arg-type]
        settings_manager,
    )


@pytest.fixture()
def settings_manager(repositories: dict[str, object]) -> SettingsManager:
    """A settings manager over the test database."""
    return SettingsManager(repositories["settings"])  # type: ignore[arg-type]


@pytest.fixture()
def review_engine(repositories: dict[str, object]) -> ReviewEngine:
    return ReviewEngine(repositories["reviews"])  # type: ignore[arg-type]


@pytest.fixture()
def lesson_engine(content: ContentLibrary, registry: StandardRegistry, tracker: ProgressTracker) -> LessonEngine:
    """A lesson engine with the whole catalogue registered in the database.

    Registration matters: ``lesson_progress.lesson_id`` is a foreign key onto
    ``lessons``, so recording an answer for a lesson that was never registered
    fails with an integrity error rather than a useful message.
    """
    engine = LessonEngine(content, registry, tracker)
    engine.register_all()
    return engine


@pytest.fixture(scope="session")
def qapp():
    """A real ``QApplication`` for widget tests.

    ``pytest-qt`` is not installed, so the application is created here instead.
    The offscreen platform plugin lets widgets be built and exercised on a
    machine with no usable display, which is what a build agent has.
    """
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _no_real_browser(monkeypatch):
    """Help pages and links never open a real browser during the tests."""
    from PySide6.QtGui import QDesktopServices

    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: True))
