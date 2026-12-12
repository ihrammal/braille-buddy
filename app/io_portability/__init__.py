"""Moving the learner's data between this application and the outside world.

Both the progress snapshot and a learner's own standards data are plain JSON
with a ``schema`` field, so a file from another version is recognised and
refused instead of being half-read.  The module has no Qt dependency, so the
headless tools in ``scripts/`` can use it too.
"""

from __future__ import annotations

from app.io_portability.portability import (
    PROGRESS_SCHEMA,
    STANDARDS_SCHEMA,
    export_progress,
    import_progress,
    read_json_file,
    summarise_payload,
    write_json_file,
)

__all__ = [
    "PROGRESS_SCHEMA",
    "STANDARDS_SCHEMA",
    "export_progress",
    "import_progress",
    "read_json_file",
    "summarise_payload",
    "write_json_file",
]
