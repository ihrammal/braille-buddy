"""SQLite connection management.

One connection per process, guarded by a lock, opened with the pragmas the
application depends on:

``foreign_keys``     referential integrity is enforced;
``journal_mode``     WAL keeps the UI responsive during long writes;
``synchronous``      NORMAL is the safe setting for a local desktop app;
``busy_timeout``     a slow disk must not raise ``database is locked`` at the user.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Final

from app.utils.errors import StorageError
from app.utils.logging_setup import get_logger

__all__ = ["Database", "get_database", "reset_database"]

_LOG = get_logger("database.connection")

SCHEMA_FILE: Final = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION: Final = 1
_BUSY_TIMEOUT_MS: Final = 5000


class Database:
    """A thin, well-behaved wrapper around :mod:`sqlite3`."""

    def __init__(self, path: Path, *, create: bool = True) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None
        if create:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        elif not self._path.exists():
            raise StorageError(
                f"Database file not found: {self._path.name}",
                message_key="error.databaseMissing",
                detail=str(self._path),
            )

    # ------------------------------------------------------------------ setup
    @property
    def path(self) -> Path:
        """Filesystem location of the database."""
        return self._path

    def connect(self) -> sqlite3.Connection:
        """Open (once) and return the shared connection."""
        with self._lock:
            if self._connection is None:
                try:
                    connection = sqlite3.connect(
                        self._path,
                        timeout=_BUSY_TIMEOUT_MS / 1000,
                        isolation_level=None,
                        check_same_thread=False,
                    )
                except sqlite3.Error as exc:
                    raise StorageError(
                        "Could not open the local database",
                        message_key="error.databaseOpen",
                        detail=f"{self._path}: {exc}",
                    ) from exc
                connection.row_factory = sqlite3.Row
                self._apply_pragmas(connection)
                self._connection = connection
                self._ensure_schema(connection)
            return self._connection

    @staticmethod
    def _apply_pragmas(connection: sqlite3.Connection) -> None:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
        except sqlite3.Error as exc:  # pragma: no cover - filesystem dependent
            _LOG.warning("Could not apply all SQLite pragmas: %s", exc)

    @staticmethod
    def _ensure_schema(connection: sqlite3.Connection) -> None:
        if not SCHEMA_FILE.exists():  # pragma: no cover - packaging error
            raise StorageError(
                "The database schema file is missing from the installation",
                message_key="error.databaseSchema",
                detail=str(SCHEMA_FILE),
            )
        try:
            connection.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
            connection.execute(
                "INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,)
            )
        except sqlite3.Error as exc:
            raise StorageError(
                "The local database could not be prepared",
                message_key="error.databaseSchema",
                detail=str(exc),
            ) from exc

    def close(self) -> None:
        """Close the connection.  Safe to call more than once."""
        with self._lock:
            if self._connection is not None:
                try:
                    self._connection.close()
                finally:
                    self._connection = None

    # ------------------------------------------------------------ operations
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block inside an immediate transaction, rolling back on error."""
        connection = self.connect()
        with self._lock:
            try:
                connection.execute("BEGIN IMMEDIATE")
            except sqlite3.Error as exc:
                raise StorageError(
                    "Could not start a database transaction",
                    message_key="error.databaseWrite",
                    detail=str(exc),
                ) from exc
            try:
                yield connection
            except Exception:
                try:
                    connection.execute("ROLLBACK")
                except sqlite3.Error:  # pragma: no cover - defensive
                    _LOG.exception("Rollback failed")
                raise
            else:
                try:
                    connection.execute("COMMIT")
                except sqlite3.Error as exc:
                    raise StorageError(
                        "Could not save to the local database",
                        message_key="error.databaseWrite",
                        detail=str(exc),
                    ) from exc

    def execute(self, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> sqlite3.Cursor:
        """Run one statement."""
        with self._lock:
            try:
                return self.connect().execute(sql, params)
            except sqlite3.Error as exc:
                raise StorageError(
                    "A database operation failed",
                    message_key="error.databaseQuery",
                    detail=f"{exc}",
                ) from exc

    def query_all(self, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> list[sqlite3.Row]:
        """Run a query and return every row."""
        return list(self.execute(sql, params).fetchall())

    def query_one(self, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> sqlite3.Row | None:
        """Run a query and return the first row, or ``None``."""
        return self.execute(sql, params).fetchone()

    def query_value(self, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> Any:
        """Run a query and return the first column of the first row."""
        row = self.query_one(sql, params)
        return None if row is None else row[0]

    def executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
        """Run one statement for many parameter tuples inside a transaction."""
        with self.transaction() as connection:
            connection.executemany(sql, rows)

    # ------------------------------------------------------------ maintenance
    def vacuum(self) -> None:
        """Compact the database file (called after a large reset)."""
        with self._lock:
            try:
                self.connect().execute("VACUUM")
            except sqlite3.Error as exc:  # pragma: no cover - filesystem dependent
                _LOG.warning("VACUUM failed: %s", exc)

    def export_to(self, destination: Path) -> None:
        """Write a consistent snapshot to *destination* using SQLite's backup API."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            target = sqlite3.connect(destination)
            try:
                self.connect().backup(target)
            finally:
                target.close()
        except sqlite3.Error as exc:
            raise StorageError(
                "Could not write the database backup",
                message_key="error.exportFailed",
                detail=f"{destination}: {exc}",
            ) from exc

    def import_from(self, source: Path) -> None:
        """Replace the current database with the snapshot at *source*."""
        source = Path(source)
        if not source.exists():
            raise StorageError(
                f"Backup file not found: {source.name}",
                message_key="error.importFailed",
                detail=str(source),
            )
        self.close()
        temporary = self._path.with_suffix(".incoming")
        try:
            temporary.unlink(missing_ok=True)
            temporary.write_bytes(source.read_bytes())
        except OSError as exc:
            raise StorageError(
                "Could not read the backup file",
                message_key="error.importFailed",
                detail=str(exc),
            ) from exc
        try:
            backup = self._path.with_suffix(".outgoing")
            if self._path.exists():
                self._path.replace(backup)
            temporary.replace(self._path)
            backup.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(
                "Could not install the backup file",
                message_key="error.importFailed",
                detail=str(exc),
            ) from exc
        self.connect()


_INSTANCE: Database | None = None
_INSTANCE_LOCK = threading.Lock()


def get_database(path: Path | None = None) -> Database:
    """Return the process-wide database, creating it from resolved paths if needed."""
    global _INSTANCE
    with _INSTANCE_LOCK:
        if _INSTANCE is None or (path is not None and _INSTANCE.path != Path(path)):
            if path is None:
                from app.config.paths import get_paths

                path = get_paths().database_file
            _INSTANCE = Database(path)
        return _INSTANCE


def reset_database() -> None:
    """Close and forget the process-wide database (used by tests)."""
    global _INSTANCE
    with _INSTANCE_LOCK:
        if _INSTANCE is not None:
            _INSTANCE.close()
        _INSTANCE = None
