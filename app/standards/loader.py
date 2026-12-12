"""Loading and validating standards datasets from disk.

A dataset is a directory::

    standards/<id>/
        metadata.json        # provenance: edition, authority, dataset version
        standard.json        # language bindings + table index (optional)
        letters.json
        numbers.json
        punctuation.json
        indicators.json
        grade1.json          # optional: composition rules for Grade 1
        grade2.json          # contractions / abbreviations
        math.json
        science.json
        computer.json        # UEB only

``metadata.json`` is the Phase 2 provenance record and is required.  When it
is absent the dataset still loads - so an older user-supplied copy keeps
working - but :mod:`app.standards.validation` reports the missing version,
edition and authority rather than treating them as present.

User-installed overrides in ``<data>/standards/<id>/`` shadow the bundled copy,
which is how an official reference table can replace the shipped data without
reinstalling the application.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.standards.models import (
    TABLE_NAMES,
    Standard,
    StandardMetadata,
    StandardTable,
    SymbolEntry,
    Verification,
)
from app.utils.errors import StandardsDataError
from app.utils.logging_setup import get_logger

__all__ = ["StandardLoader", "load_standard", "load_standard_meta", "load_dataset_metadata"]

_LOG = get_logger("standards.loader")

_META_FILENAME = "standard.json"
#: Phase 2 provenance file.  ``standard.json`` is retained as the language and
#: table index so existing datasets keep their bindings.
_DATASET_FILENAME = "metadata.json"


def _read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise StandardsDataError(
            f"Standards file not found: {path.name}",
            message_key="error.missingStandardsFile",
            detail=str(path),
        ) from exc
    except json.JSONDecodeError as exc:
        raise StandardsDataError(
            f"Standards file is not valid JSON: {path.name}",
            message_key="error.badStandardsFile",
            detail=f"{path}: line {exc.lineno} column {exc.colno}: {exc.msg}",
        ) from exc
    except OSError as exc:
        raise StandardsDataError(
            f"Standards file could not be read: {path.name}",
            message_key="error.badStandardsFile",
            detail=str(exc),
        ) from exc


def _load_meta(meta_path: Path) -> dict[str, Any]:
    payload = _read_json(meta_path)
    if not isinstance(payload, dict):
        raise StandardsDataError(
            f"{meta_path.name} must contain a JSON object",
            message_key="error.badStandardsFile",
            detail=str(meta_path),
        )
    if not payload.get("id"):
        raise StandardsDataError(
            f"{meta_path.name} is missing the 'id' field",
            message_key="error.badStandardsFile",
            detail=str(meta_path),
        )
    return payload


def load_dataset_metadata(
    standard_id: str, standards_root: Path, user_root: Path | None = None
) -> StandardMetadata:
    """Read ``metadata.json`` for *standard_id*.

    A missing file is not an error at load time - an older dataset may not
    have one - but it yields a metadata record whose ``dataset_version`` is
    empty, which :mod:`app.standards.validation` then reports.  Separating the
    failure keeps "the dataset is unreadable" distinct from "the dataset is
    incomplete", which the report has to say differently.
    """
    base = _resolve_dataset_dir(standard_id, standards_root, user_root)
    path = base / _DATASET_FILENAME
    if not path.exists():
        _LOG.warning(
            "Standard %s has no %s; provenance will be reported as missing",
            standard_id,
            _DATASET_FILENAME,
        )
        return StandardMetadata(standard=standard_id)
    payload = _read_json(path)
    return StandardMetadata.from_json(payload, standard_id=standard_id)


def _load_table(standard_id: str, path: Path, meta: dict[str, Any]) -> StandardTable:
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise StandardsDataError(
            f"{path.name} must contain a JSON object",
            message_key="error.badStandardsFile",
            detail=str(path),
        )
    raw_symbols = payload.get("symbols")
    if not isinstance(raw_symbols, list):
        raise StandardsDataError(
            f"{path.name} has no 'symbols' array",
            message_key="error.badStandardsFile",
            detail=str(path),
        )
    defaults = {
        "language": payload.get("language", meta.get("language", "")),
        "level": payload.get("level", ""),
        "category": payload.get("category", path.stem),
    }
    # A table may cite the dataset's own publications so individual rows do
    # not have to repeat them.  A row's own ``source`` still wins.
    table_sources = payload.get("source") or payload.get("sources")
    if table_sources:
        defaults["source"] = table_sources
    entries: list[SymbolEntry] = []
    seen: set[str] = set()
    for index, row in enumerate(raw_symbols):
        if not isinstance(row, dict):
            raise StandardsDataError(
                f"{path.name}: symbols[{index}] is not an object",
                message_key="error.badStandardsEntry",
                detail=str(path),
            )
        if Verification.is_legacy(str(row.get("verification", ""))):
            _LOG.warning(
                "%s: symbols[%d] uses the legacy status %r; it is read as %r. "
                "Re-save the dataset to write the new name.",
                path.name,
                index,
                row.get("verification"),
                Verification.PLACEHOLDER,
            )
        try:
            entry = SymbolEntry.from_json(row, defaults=defaults)
        except StandardsDataError as exc:
            raise StandardsDataError(
                f"{path.name}: symbols[{index}] is invalid",
                message_key=exc.message_key or "error.badStandardsEntry",
                detail=exc.detail or str(path),
            ) from exc
        if not entry.symbol:
            raise StandardsDataError(
                f"{path.name}: symbols[{index}] has an empty 'symbol'",
                message_key="error.badStandardsEntry",
                detail=str(path),
            )
        if entry.key in seen:
            _LOG.warning("%s: duplicate row %r ignored", path.name, entry.key.replace("\u0000", "/"))
            continue
        seen.add(entry.key)
        entries.append(entry)

    table_verification = str(payload.get("verification") or defaults.get("verification") or Verification.PROVISIONAL)
    return StandardTable(
        name=str(payload.get("table") or path.stem),
        standard_id=standard_id,
        language=str(defaults["language"]),
        level=str(defaults["level"]),
        category=str(defaults["category"]),
        verification=table_verification,
        entries=tuple(entries),
        path=path,
        notes=str(payload.get("notes", "")),
        notation=str(payload.get("notation", "six_dot")),
    )


def _normalise_table_index(meta: dict[str, Any]) -> dict[str, str]:
    """Return ``{table_name: filename}`` for every declared table."""
    index: dict[str, str] = {}
    declared = meta.get("tables")
    if isinstance(declared, dict):
        for name, value in declared.items():
            index[str(name)] = str(value)
    for name in TABLE_NAMES:
        index.setdefault(name, f"{name}.json")
    return index


def _resolve_dataset_dir(standard_id: str, standards_root: Path, user_root: Path | None) -> Path:
    """Find the dataset directory, preferring a user-installed override.

    A directory qualifies as a dataset when it holds ``standard.json`` *or*
    ``metadata.json``, so a Phase 2 dataset that dropped the legacy index file
    is still discoverable.
    """

    def _is_dataset(path: Path) -> bool:
        return path.is_dir() and (
            (path / _META_FILENAME).exists() or (path / _DATASET_FILENAME).exists()
        )

    if user_root is not None:
        candidate = user_root / standard_id
        if _is_dataset(candidate):
            _LOG.info("Using user-installed standards dataset for %s", standard_id)
            return candidate
    candidate = standards_root / standard_id
    if not _is_dataset(candidate):
        raise StandardsDataError(
            f"No standards dataset for '{standard_id}'",
            message_key="error.missingStandard",
            detail=f"looked in {candidate}",
        )
    return candidate


def _table_file(base: Path, name: str, declared: str) -> Path | None:
    """Return the path of a table file, or ``None`` when it is legitimately absent.

    A table may declare ``null`` in ``standard.json`` when the standard has no
    such table; an undeclared but existing file is picked up automatically.
    """
    if declared.lower() in {"null", "none", ""}:
        return None
    path = base / declared
    if path.exists():
        return path
    fallback = base / f"{name}.json"
    if fallback.exists():
        _LOG.debug("Table %s declared as %s, falling back to %s", name, declared, fallback.name)
        return fallback
    return None


def load_standard_meta(standard_id: str, standards_root: Path, user_root: Path | None = None) -> dict[str, Any]:
    """Load only ``standard.json`` - cheap enough to call on every start-up.

    Falls back to ``metadata.json`` when the legacy index is absent, so a
    Phase 2 dataset without ``standard.json`` still resolves a language
    binding.
    """
    base = _resolve_dataset_dir(standard_id, standards_root, user_root)
    legacy = base / _META_FILENAME
    if legacy.exists():
        return _load_meta(legacy)
    dataset = base / _DATASET_FILENAME
    if not dataset.exists():
        raise StandardsDataError(
            f"Standards dataset for '{standard_id}' has no standard.json or metadata.json",
            message_key="error.missingStandardsFile",
            detail=str(base),
        )
    payload = _read_json(dataset)
    if not isinstance(payload, dict):
        raise StandardsDataError(
            "metadata.json must contain a JSON object",
            message_key="error.badStandardsFile",
            detail=str(dataset),
        )
    # Synthesise the legacy shape so callers need not know which file answered.
    return {
        "id": str(payload.get("standard", standard_id)),
        "name": str(payload.get("name", payload.get("standard", standard_id))),
        "language": str(payload.get("language", "")),
        "version": str(payload.get("edition", "")),
        "description": str(payload.get("description", "")),
        "notes": str(payload.get("notes", "")),
        "sources": payload.get("sources", []),
        "languages": payload.get("languages_map", {}),
        "tables": payload.get("tables", {}),
    }


def load_standard(standard_id: str, standards_root: Path, user_root: Path | None = None) -> Standard:
    """Load and validate one complete standards dataset.

    Raises:
        StandardsDataError: when metadata is missing or a declared table file
            cannot be read or parsed.
    """
    base = _resolve_dataset_dir(standard_id, standards_root, user_root)
    meta = _load_meta(base / _META_FILENAME)
    index = _normalise_table_index(meta)
    tables: dict[str, StandardTable] = {}
    for name, declared in index.items():
        path = _table_file(base, name, declared)
        if path is None:
            _LOG.info("Standard %s declares no %s table", standard_id, name)
            continue
        tables[name] = _load_table(standard_id, path, meta)
    if not tables:
        raise StandardsDataError(
            f"Standards dataset for '{standard_id}' contains no tables",
            message_key="error.missingStandard",
            detail=str(base),
        )
    _LOG.info("Loaded standard %s with %d tables", standard_id, len(tables))
    return Standard(
        id=str(meta["id"]),
        name=str(meta.get("name", standard_id)),
        language=str(meta.get("language", "")),
        version=str(meta.get("version", "")),
        notes=str(meta.get("notes", "")),
        tables=tables,
        sources=tuple(str(s) for s in meta.get("sources", []) if isinstance(s, str)),
        description=str(meta.get("description", "")),
        path=base,
        metadata=load_dataset_metadata(standard_id, standards_root, user_root),
    )


class StandardLoader:
    """Stateful loader with a per-instance cache.

    The cache is keyed by the resolved dataset directory, so a user override
    that appears at runtime is picked up after :meth:`invalidate`.
    """

    def __init__(self, standards_root: Path, user_root: Path | None = None) -> None:
        self._root = Path(standards_root)
        self._user_root = Path(user_root) if user_root else None
        self._cache: dict[str, Standard] = {}

    def available(self) -> list[str]:
        """Return every dataset id found on disk, bundled plus user copies."""
        ids: set[str] = set()
        for root in (self._root, self._user_root):
            if root and root.is_dir():
                ids.update(
                    child.name
                    for child in root.iterdir()
                    if child.is_dir()
                    and (
                        (child / _META_FILENAME).exists()
                        or (child / _DATASET_FILENAME).exists()
                    )
                )
        return sorted(ids)

    def load(self, standard_id: str) -> Standard:
        """Load *standard_id*, returning the cached instance when possible."""
        cached = self._cache.get(standard_id)
        if cached is not None:
            return cached
        standard = load_standard(standard_id, self._root, self._user_root)
        self._cache[standard_id] = standard
        return standard

    def try_load(self, standard_id: str) -> Standard | None:
        """Like :meth:`load` but returns ``None`` instead of raising."""
        try:
            return self.load(standard_id)
        except StandardsDataError as exc:
            _LOG.error("Could not load standard %s: %s", standard_id, exc.technical_text())
            return None

    def meta(self, standard_id: str) -> dict[str, Any]:
        """Load only the metadata of *standard_id*."""
        return load_standard_meta(standard_id, self._root, self._user_root)

    def invalidate(self, standard_id: str | None = None) -> None:
        """Drop cached datasets so the next load re-reads from disk."""
        if standard_id is None:
            self._cache.clear()
        else:
            self._cache.pop(standard_id, None)
