"""Import and export of the learner's own data.

Two things travel out of this application: progress, and a learner's own
standards data.  Both are plain JSON carrying a ``schema`` field, so a file
written by one version is recognised and refused rather than half-read by
another.  Importing is deliberately conservative: anything unexpected in the
file is skipped with a log line, and the rest of the import still completes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.utils.errors import ExportError, ImportError_
from app.utils.logging_setup import get_logger

__all__ = [
    "PROGRESS_SCHEMA",
    "STANDARDS_SCHEMA",
    "export_progress",
    "import_progress",
    "read_json_file",
    "write_json_file",
    "summarise_payload",
]

_LOG = get_logger("io")

#: Written into every progress export so a future version can refuse it.
PROGRESS_SCHEMA = "braillebuddy.progress/1"

#: Written when a learner exports their own standards data.
STANDARDS_SCHEMA = "braillebuddy.standards/1"


def read_json_file(path: Path) -> dict[str, Any]:
    """Read a JSON object from *path*.

    Raises:
        ImportError_: when the file is missing, unreadable, not JSON, or does
            not hold a JSON object.
    """
    if not path.exists():
        raise ImportError_(
            f"File not found: {path.name}",
            message_key="error.importFailed",
            detail=str(path),
        )
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ImportError_(
            f"Could not read {path.name}",
            message_key="error.importFailed",
            detail=str(exc),
        ) from exc
    if not isinstance(payload, dict):
        raise ImportError_(
            f"{path.name} does not contain a JSON object",
            message_key="error.importFailed",
            detail=type(payload).__name__,
        )
    return payload


def write_json_file(path: Path, payload: dict[str, Any]) -> Path:
    """Write *payload* to *path* as indented UTF-8 JSON.

    The file is written beside its destination and then moved into place, so an
    export interrupted by a full disk cannot destroy an earlier backup.

    Raises:
        ExportError: when the destination cannot be written.
    """
    temporary = path.with_name(path.name + ".partial")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        temporary.replace(path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best effort cleanup
            _LOG.debug("Could not remove the partial export %s", temporary)
        raise ExportError(
            f"Could not write {path.name}",
            message_key="error.exportFailed",
            detail=str(exc),
        ) from exc
    return path


def summarise_payload(payload: dict[str, Any]) -> dict[str, int]:
    """Count what an export contains, for showing before it is imported."""
    return {
        "tracks": len(_as_list(payload, "tracks")),
        "lessons": len(_as_list(payload, "lessons")),
        "review_queue": len(_as_list(payload, "review_queue")),
    }


def export_progress(tracker, destination: Path) -> Path:
    """Write the learner's progress to *destination*."""
    payload = tracker.export_payload()
    written = write_json_file(destination, payload)
    _LOG.info("progress exported to %s", destination.name)
    return written


def import_progress(tracker, source: Path, *, replace: bool = False) -> dict[str, Any]:
    """Apply the progress in *source* to *tracker*.

    Args:
        replace: Discard existing progress first.  Without it the records are
            written over the existing ones, which is what restoring a backup
            into a database that has moved on needs.

    Returns:
        A summary naming how many lesson and review records were applied.

    Raises:
        ImportError_: when the file is not a progress export of a version this
            application understands.
    """
    payload = read_json_file(source)
    schema = payload.get("schema")
    if schema != PROGRESS_SCHEMA:
        raise ImportError_(
            f"Unexpected export schema {schema!r}",
            message_key="error.importFailed",
            detail=f"expected {PROGRESS_SCHEMA}",
        )

    if replace:
        tracker.reset_everything()

    lessons = 0
    for record in _as_list(payload, "lessons"):
        if not isinstance(record, dict):
            continue
        try:
            if tracker.apply_imported_lesson(record):
                lessons += 1
        except Exception:  # one unreadable record must not abandon the import
            _LOG.warning("Skipping an unreadable lesson record", exc_info=True)

    reviews = 0
    for record in _as_list(payload, "review_queue"):
        if not isinstance(record, dict):
            continue
        try:
            if tracker.apply_imported_review(record):
                reviews += 1
        except Exception:
            _LOG.warning("Skipping an unreadable review record", exc_info=True)

    tracks = tracker.refresh_rollups()
    summary = {
        "schema": schema,
        "source": source.name,
        "lessons": lessons,
        "review_queue": reviews,
        "tracks": tracks,
    }
    _LOG.info(
        "progress imported from %s: %d lesson(s), %d review item(s), %d track(s)",
        source.name,
        lessons,
        reviews,
        tracks,
    )
    return summary


def _as_list(payload: dict[str, Any], key: str) -> list[Any]:
    """Return ``payload[key]`` when it is a list, and an empty one otherwise."""
    value = payload.get(key)
    return value if isinstance(value, list) else []
