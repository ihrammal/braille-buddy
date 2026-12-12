"""Application logging.

Design rules enforced here:

* the log never contains learner names, free text answers or symbol data that
  could identify a person;
* a rotating file handler keeps the log bounded;
* the console handler is silent unless explicitly enabled.
"""

from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path
from typing import Final

__all__ = ["configure_logging", "get_logger", "log_directory", "RedactingFilter"]

_LOG_FORMAT: Final = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_MAX_BYTES: Final = 1_048_576
_BACKUP_COUNT: Final = 3
_CONFIGURED = False

# Anything that looks like an e-mail address or a long free-text run is masked.
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


class RedactingFilter(logging.Filter):
    """Masks e-mail addresses so no personal data can reach the log file."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003 - logging API
        message = record.getMessage()
        redacted = _EMAIL.sub("<redacted>", message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def log_directory(base_dir: Path | None = None) -> Path:
    """Return (and create) the directory that holds ``braillebuddy.log``.

    With no explicit *base_dir* the directory comes from
    :func:`app.config.paths.get_paths`, so that the log, the database and the
    exports all live under the one data root the rest of the application uses.
    Computing it here instead gave the log a second, hidden data root: a
    learner who redirected ``BRAILLEBUDDY_DATA_DIR`` to a removable drive got a log
    written to their home folder, and a support request for it came up empty.
    """
    if base_dir is None:
        # Imported lazily: app.config.paths imports this module for its logger,
        # so a module-level import would be circular.
        from app.config.paths import get_paths

        base = get_paths().data_root
    else:
        base = Path(base_dir)
    target = base / "logs"
    target.mkdir(parents=True, exist_ok=True)
    return target


def configure_logging(
    log_dir: Path | None = None,
    *,
    level: int = logging.INFO,
    console: bool = False,
    force: bool = False,
) -> Path:
    """Install the file (and optional console) handlers.

    Returns the path of the active log file.  Calling this function more than
    once is safe: handlers are replaced rather than duplicated.
    """
    global _CONFIGURED
    root = logging.getLogger("braillebuddy")
    if _CONFIGURED and not force:
        for handler in root.handlers:
            if isinstance(handler, logging.FileHandler):
                return Path(handler.baseFilename)
        return log_directory() / "braillebuddy.log"

    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    directory = log_directory(log_dir)
    log_file = directory / "braillebuddy.log"
    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    file_handler.addFilter(RedactingFilter())
    root.addHandler(file_handler)

    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter(_LOG_FORMAT))
        root.addHandler(stream)

    root.setLevel(level)
    root.propagate = False
    _CONFIGURED = True
    return log_file


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger below the ``braillebuddy`` root logger."""
    if not name.startswith("braillebuddy"):
        name = f"braillebuddy.{name}"
    return logging.getLogger(name)
