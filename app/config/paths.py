"""Filesystem layout resolution.

The application must run from three different places without reconfiguration:

1. a source checkout (``python -m app.main``);
2. a PyInstaller one-folder build (``sys._MEIPASS``);
3. installed via ``pip`` (package data resolved next to the package).

Data written by the learner always goes to a per-user location so the install
directory can stay read-only.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.utils.errors import ConfigurationError
from app.utils.logging_setup import get_logger

__all__ = ["AppPaths", "get_paths", "reset_paths_cache"]

_LOG = get_logger("config.paths")

#: Environment variable used by tests and by teachers to redirect user data.
_DATA_DIR_ENV = "BRAILLEBUDDY_DATA_DIR"

#: Environment variable pointing at a bundle of read-only resources.  This is
#: what makes a portable copy - the folder unzipped anywhere and run from a
#: shortcut - work without the resources being next to the executable.
_RESOURCE_DIR_ENV = "BRAILLEBUDDY_RESOURCE_ROOT"

#: A directory is only accepted as the resource root if it holds all of these.
#: Checking for one directory is not enough: an installed package can sit next
#: to a ``locales`` folder belonging to something else, and the application
#: would then start and fail later, on the first lesson.
_REQUIRED_RESOURCES = ("locales", "standards", "content")


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _looks_like_resource_root(candidate: Path) -> bool:
    return all((candidate / name).is_dir() for name in _REQUIRED_RESOURCES)


def _resource_candidates() -> list[Path]:
    """Every place the read-only resources might be, best first."""
    override = os.environ.get(_RESOURCE_DIR_ENV)
    if override:
        return [Path(override).expanduser().resolve()]

    package_dir = Path(__file__).resolve().parent.parent
    candidates = []
    if _is_frozen():
        candidates.append(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)))
    # A source checkout: the package sits in ``<root>/app``.
    candidates.append(package_dir.parent)
    # A wheel install: the package sits in ``site-packages``, and the resources
    # ship beside it in the same directory.
    candidates.extend([package_dir.parent, Path(sys.prefix), Path(sys.base_prefix)])
    seen: dict[Path, None] = {}
    for candidate in candidates:
        seen.setdefault(candidate, None)
    return list(seen)


def _resource_root() -> Path:
    """Directory that contains the bundled read-only resources.

    The first candidate that actually holds the resources wins.  If none does,
    the best guess is returned anyway so the caller reports one clear
    "cannot find content" error rather than a different failure per screen.
    """
    candidates = _resource_candidates()
    for candidate in candidates:
        if _looks_like_resource_root(candidate):
            return candidate
    return candidates[0]


def _user_data_root() -> Path:
    override = os.environ.get(_DATA_DIR_ENV)
    if override:
        return Path(override).expanduser().resolve()
    if _is_frozen():
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "BrailleBuddy"
    return Path.home() / "Documents" / "BrailleBuddy"


@dataclass(frozen=True)
class AppPaths:
    """Resolved locations for resources and user data."""

    resource_root: Path
    data_root: Path

    # ------------------------------------------------------------------ read only
    @property
    def standards_dir(self) -> Path:
        return self.resource_root / "standards"

    @property
    def content_dir(self) -> Path:
        return self.resource_root / "content"

    @property
    def locales_dir(self) -> Path:
        return self.resource_root / "locales"

    @property
    def assets_dir(self) -> Path:
        return self.resource_root / "assets"

    @property
    def icons_dir(self) -> Path:
        return self.assets_dir / "icons"

    @property
    def docs_dir(self) -> Path:
        return self.resource_root / "docs"

    @property
    def help_dir(self) -> Path:
        return self.resource_root / "content" / "help"

    @property
    def schemas_dir(self) -> Path:
        return self.resource_root / "content" / "schema"

    @property
    def sources_dir(self) -> Path:
        """The source registry, shipped as metadata.

        Only ``registry.json`` lives here.  The documents it names stay in
        ``source_material/``, which is development-only and never bundled, so
        this directory is safe to ship even though it describes sources that
        are not present.
        """
        return self.resource_root / "sources"

    @property
    def source_registry_file(self) -> Path:
        return self.sources_dir / "registry.json"

    # ---------------------------------------------------------------- writable
    @property
    def database_dir(self) -> Path:
        return self.data_root / "database"

    @property
    def database_file(self) -> Path:
        return self.database_dir / "braillebuddy.sqlite3"

    @property
    def backups_dir(self) -> Path:
        return self.data_root / "backups"

    @property
    def exports_dir(self) -> Path:
        return self.data_root / "exports"

    @property
    def logs_dir(self) -> Path:
        return self.data_root / "logs"

    @property
    def log_file(self) -> Path:
        return self.logs_dir / "braillebuddy.log"

    @property
    def user_standards_dir(self) -> Path:
        """Standards overrides installed by the user (see ``scripts/import_standards.py``)."""
        return self.data_root / "standards"

    def ensure_writable_dirs(self) -> None:
        """Create every writable directory.  Safe to call repeatedly."""
        for directory in (
            self.data_root,
            self.database_dir,
            self.backups_dir,
            self.exports_dir,
            self.logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def describe(self) -> dict[str, str]:
        """Return a log-friendly map of the important paths."""
        return {
            "resource_root": str(self.resource_root),
            "data_root": str(self.data_root),
            "standards": str(self.standards_dir),
            "content": str(self.content_dir),
            "database": str(self.database_file),
            "logs": str(self.logs_dir),
        }

    def missing_resources(self) -> list[str]:
        """Names of the resource directories that are not where they should be.

        Reported at start-up rather than on first use: a missing ``locales``
        folder otherwise shows up as a window full of ``[some.key]``, and a
        missing ``content`` folder as an empty lesson list, neither of which
        says what is actually wrong.
        """
        return [name for name in _REQUIRED_RESOURCES if not (self.resource_root / name).is_dir()]

    def check_resources(self) -> None:
        """Raise when the read-only resources are not present.

        Raises:
            ConfigurationError: naming the directories that are missing.
        """
        missing = self.missing_resources()
        if missing:
            raise ConfigurationError(
                "The application resources could not be found",
                message_key="error.resourcesMissing",
                detail=f"{self.resource_root}: missing {', '.join(missing)}",
            )


@lru_cache(maxsize=1)
def get_paths() -> AppPaths:
    """Return the process-wide path table."""
    paths = AppPaths(resource_root=_resource_root(), data_root=_user_data_root())
    paths.ensure_writable_dirs()
    return paths


def reset_paths_cache() -> None:
    """Clear the memoised paths (used by tests that redirect ``BRAILLEBUDDY_DATA_DIR``)."""
    get_paths.cache_clear()
