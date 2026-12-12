"""Exception hierarchy for BrailleBuddy.

Every user-visible failure path raises one of these.  The UI layer converts
them into readable, translated dialogs; the raw traceback is only ever written
to the rotating log file.

No exception in this module embeds learner data.
"""

from __future__ import annotations

__all__ = [
    "BrailleBuddyError",
    "ConfigurationError",
    "StandardsError",
    "StandardsDataError",
    "ContentError",
    "ContentValidationError",
    "StorageError",
    "ImportError_",
    "ExportError",
    "SpeechError",
    "InputError",
]


class BrailleBuddyError(Exception):
    """Base class for all application errors.

    Parameters
    ----------
    message_key:
        Translation key resolved by :mod:`app.config.i18n` when the error is
        shown to a learner.  Falls back to :attr:`message` when absent.
    detail:
        Optional technical detail.  Written to the log, never shown verbatim
        in a dialog.
    """

    def __init__(
        self,
        message: str = "",
        *,
        message_key: str | None = None,
        detail: str = "",
    ) -> None:
        self.message = message or self.__class__.__doc__ or "Unexpected error."
        self.message_key = message_key
        self.detail = detail
        super().__init__(self.message)

    def technical_text(self) -> str:
        """Return the log-only representation of the failure."""
        return f"{self.__class__.__name__}: {self.message}" + (
            f" | {self.detail}" if self.detail else ""
        )


class ConfigurationError(BrailleBuddyError):
    """A configuration file or setting is missing or invalid."""


class StandardsError(BrailleBuddyError):
    """The Braille standards layer could not be used."""


class StandardsDataError(StandardsError):
    """A standards data file is missing, malformed or unverified in a blocking way."""


class ContentError(BrailleBuddyError):
    """Lesson content could not be loaded."""


class ContentValidationError(ContentError):
    """Lesson content is structurally invalid."""

    def __init__(
        self,
        message: str = "",
        *,
        source: str = "",
        problems: list[str] | None = None,
        message_key: str | None = None,
        detail: str = "",
    ) -> None:
        self.source = source
        self.problems = list(problems or [])
        if not detail:
            detail = source + ((" :: " + "; ".join(self.problems)) if self.problems else "")
        super().__init__(message, message_key=message_key, detail=detail)


class StorageError(BrailleBuddyError):
    """The local database could not be read or written."""


class ImportError_(BrailleBuddyError):
    """An import operation failed validation or could not be completed."""


class ExportError(BrailleBuddyError):
    """An export operation could not be completed."""


class SpeechError(BrailleBuddyError):
    """The optional speech engine is unavailable or failed."""


class InputError(BrailleBuddyError):
    """User supplied Braille input could not be interpreted."""
