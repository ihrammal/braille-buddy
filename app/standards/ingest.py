"""Ingestion of source material into a reviewable intermediate form.

The gap between "a rulebook exists" and "a mapping is verified" is where most
Braille projects go wrong, because the step in between is usually a person
trusting their own eyes over a long afternoon.  This module makes that step
explicit and slow.

Importing a source produces :class:`ImportedRecord` objects.  Every one of them
is ``provisional``, always, regardless of how authoritative the document is.
That is not caution for its own sake: importing says only that a mapping was
*transcribed*, not that it was *checked against the text by a named reviewer*.
The two claims are different, and conflating them is how a plausible-looking
but wrong mapping becomes "verified".

Promotion happens later, in :mod:`app.standards.promotion`, and only one record
at a time, with a reviewer named.

The records deliberately keep the source location they came from.  A reviewer
needs to be able to turn to the page and check the reading, and a record that
cannot be traced to a location cannot be checked at all.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.standards.models import Verification
from app.standards.sources import RegisteredSource, SourceRegistry, TechnicalArea

__all__ = [
    "ImportedRecord",
    "ImportResult",
    "ImportRejection",
    "import_source_table",
    "load_imported_table",
    "write_imported_table",
]


#: The verification status every imported record is given.  Importing can never
#: produce a verified record; see the module docstring.
IMPORTED_STATUS = Verification.PROVISIONAL


@dataclass(frozen=True, slots=True)
class ImportRejection:
    """One row of an import that was refused, and why.

    Rejections are kept rather than raised so that a partially good import can
    still be reviewed.  A file that is 95% right is far more useful than no
    file, provided the 5% is visible.
    """

    symbol: str
    category: str
    code: str
    message: str
    index: int = -1

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return f"{self.symbol!r} ({self.category}): {self.message}"


@dataclass(frozen=True, slots=True)
class ImportedRecord:
    """One mapping read out of a registered source, not yet verified.

    ``source_location`` is the page, rule number or table cell the mapping was
    read from.  It is required: a reviewer cannot check a reading they cannot
    find, so a record without one is rejected at import rather than surfacing
    later as an unverifiable row.
    """

    symbol: str
    cells: tuple[tuple[int, ...], ...]
    source_id: str
    source_location: str
    category: str = ""
    level: str = ""
    name: str = ""
    variant: str = ""
    #: Always :attr:`Verification.PROVISIONAL`.  A record that claims otherwise
    #: from an import is corrupt and is rejected.
    verification: str = IMPORTED_STATUS
    notes: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "verification", Verification.canonical(self.verification))

    @property
    def dots(self) -> tuple[int, ...]:
        return tuple(dot for cell in self.cells for dot in cell)

    @property
    def is_verified(self) -> bool:
        """Always false.  Present so callers cannot forget the rule."""
        return self.verification == Verification.VERIFIED

    def source_record(self, source: RegisteredSource) -> Any:
        """Build the citation this import implies.

        Note what is *not* filled in: ``verified_by`` and ``verification_date``
        stay empty, because nobody has reviewed this yet.  A citation claiming a
        reviewer who did not read the text would be the exact fabrication this
        project exists to avoid.
        """
        from app.standards.models import SourceRecord

        return SourceRecord(
            source_id=source.source_id,
            source_title=source.title or "",
            source_authority=source.authority or "",
            source_version=source.edition or "",
            source_year=str(source.publication_year or ""),
            source_location=source.url or (str(source.local_path) if source.local_path else ""),
            page_or_section=self.source_location,
            verification_status=self.verification,
            verified_by="",
            verification_date="",
            notes=self.notes,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "cells": [list(cell) for cell in self.cells],
            "category": self.category,
            "level": self.level,
            "name": self.name,
            "variant": self.variant,
            "source_id": self.source_id,
            "source_location": self.source_location,
            "verification": self.verification,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ImportedRecord":
        cells = tuple(
            tuple(int(dot) for dot in cell) for cell in payload.get("cells", ()) or ()
        )
        return cls(
            symbol=str(payload.get("symbol", "")),
            cells=cells,
            category=str(payload.get("category", "")),
            level=str(payload.get("level", "")),
            name=str(payload.get("name", "")),
            variant=str(payload.get("variant", "")),
            source_id=str(payload.get("source_id", "")),
            source_location=str(payload.get("source_location", "")),
            verification=str(payload.get("verification", IMPORTED_STATUS)),
            notes=str(payload.get("notes", "")),
        )

    def matches_entry(self, entry: Any) -> bool:
        """Whether an imported record agrees with a project row.

        Compares cells, not text.  A name that differs is a *discrepancy to
        investigate*, not a disagreement about the mapping itself, and it is
        reported separately so a reviewer is not sent chasing a cosmetic
        difference.
        """
        return tuple(tuple(cell) for cell in self.cells) == tuple(
            tuple(cell) for cell in getattr(entry, "cells", ()) or ()
        )


@dataclass(frozen=True, slots=True)
class ImportResult:
    """What one import produced."""

    source_id: str
    standard_id: str
    #: Table the import was read from, so the provenance is a filename too.
    table: str
    records: tuple[ImportedRecord, ...] = ()
    rejections: tuple[ImportRejection, ...] = ()

    @property
    def imported(self) -> int:
        return len(self.records)

    @property
    def rejected(self) -> int:
        return len(self.rejections)

    @property
    def verified(self) -> int:
        """Always zero.  An import cannot verify anything."""
        return sum(1 for record in self.records if record.is_verified)

    def describe(self) -> str:
        return (
            f"{self.source_id}/{self.table}: imported {self.imported}, "
            f"rejected {self.rejected}, verified {self.verified}"
        )


def _normalise_cells(raw: Any) -> tuple[tuple[int, ...], ...]:
    """Read cells from either ``[[1,2],[5]]`` or a flat ``[1,2]``."""
    if not isinstance(raw, (list, tuple)):
        return ()
    if raw and all(isinstance(item, int) for item in raw):
        return (tuple(int(item) for item in raw),)
    cells: list[tuple[int, ...]] = []
    for cell in raw:
        if isinstance(cell, (list, tuple)):
            cells.append(tuple(int(dot) for dot in cell))
    return tuple(cells)


def import_source_table(
    payload: dict[str, Any],
    registry: SourceRegistry,
    *,
    source_id: str = "",
    table: str = "",
) -> ImportResult:
    """Turn one source table into provisional records.

    Args:
        payload: The table's JSON.  ``symbols`` holds the mappings; ``table``
            names the table.
        registry: The source registry, used to check the citation is real.
        source_id: Which registered source this was read from.  Required unless
            the payload names it.
        table: Table name, for the provenance record.

    The returned records are provisional.  A payload that claims otherwise is
    rejected row by row rather than honoured, because an import pipeline that
    can be talked into emitting verified rows is not a control at all.
    """
    table = str(table or payload.get("table") or "")
    source_id = str(source_id or payload.get("source_id") or "")
    standard_id = str(payload.get("standard_id") or "")

    source = registry.get(source_id) if source_id else None
    rejections: list[ImportRejection] = []
    records: list[ImportedRecord] = []

    if source is None:
        rejections.append(
            ImportRejection(
                symbol="",
                category=table,
                code="unknown_source",
                message=(
                    f"source_id {source_id!r} is not registered; a mapping read from an "
                    "unregistered document has no provenance"
                ),
            )
        )
        return ImportResult(source_id, standard_id, table, (), tuple(rejections))

    if not standard_id:
        standard_id = source.standard_id

    if not table:
        rejections.append(
            ImportRejection(
                symbol="",
                category="",
                code="missing_table_name",
                message="the payload names no table, so its provenance is ambiguous",
            )
        )

    rows = payload.get("symbols")
    if not isinstance(rows, list):
        rows = payload.get("entries") if isinstance(payload.get("entries"), list) else []

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            rejections.append(
                ImportRejection(
                    symbol="", category=table, code="malformed_row",
                    message=f"row {index} is not an object", index=index,
                )
            )
            continue

        symbol = str(row.get("symbol", ""))
        if not symbol.strip():
            rejections.append(
                ImportRejection(
                    symbol="", category=table, code="missing_symbol",
                    message=f"row {index} has no print symbol", index=index,
                )
            )
            continue

        cells = _normalise_cells(row.get("cells") or row.get("dots"))
        if not cells or not any(cells):
            rejections.append(
                ImportRejection(
                    symbol=symbol, category=table, code="missing_cells",
                    message="row has no usable cells; an empty import teaches nothing",
                    index=index,
                )
            )
            continue

        bad = sorted({dot for cell in cells for dot in cell if dot < 1 or dot > 8})
        if bad:
            rejections.append(
                ImportRejection(
                    symbol=symbol, category=table, code="invalid_dot_number",
                    message=f"uses dot(s) {bad}, which are not Braille dots",
                    index=index,
                )
            )
            continue

        location = str(row.get("source_location") or row.get("page_or_section") or "")
        if not location.strip():
            rejections.append(
                ImportRejection(
                    symbol=symbol, category=table, code="missing_source_location",
                    message=(
                        "row records no page, rule or table cell; a reviewer cannot "
                        "check a reading they cannot find"
                    ),
                    index=index,
                )
            )
            continue

        claimed = Verification.canonical(str(row.get("verification", IMPORTED_STATUS)))
        if claimed != IMPORTED_STATUS:
            rejections.append(
                ImportRejection(
                    symbol=symbol, category=table, code="import_cannot_verify",
                    message=(
                        f"row claims verification {claimed!r}; importing establishes that a "
                        "mapping was transcribed, not that it was checked, so the claim is "
                        "refused. Use promote_verified.py with a named reviewer"
                    ),
                    index=index,
                )
            )
            continue

        if source.technical_area is not TechnicalArea.LITERARY:
            area = source.technical_area.value
            category = str(row.get("category", "")) or area
            if category != area:
                rejections.append(
                    ImportRejection(
                        symbol=symbol, category=category, code="technical_area_mismatch",
                        message=(
                            f"imported from the {area} source but categorised {category!r}; "
                            "technical notation must be traceable to its own source"
                        ),
                        index=index,
                    )
                )
                continue

        records.append(
            ImportedRecord(
                symbol=symbol,
                cells=cells,
                category=str(row.get("category", "")),
                level=str(row.get("level", "")),
                name=str(row.get("name", "")),
                variant=str(row.get("variant", "")),
                source_id=source_id,
                source_location=location,
                notes=str(row.get("notes", "")),
            )
        )

    return ImportResult(source_id, standard_id, table, tuple(records), tuple(rejections))


def load_imported_table(path: Path) -> dict[str, Any]:
    """Read a stored import file.

    Uses :func:`app.standards.sources.read_json_file`, so a byte-order mark from
    Windows PowerShell does not read as a syntax error.
    """
    from app.standards.sources import read_json_file
    from app.utils.errors import StandardsDataError

    payload = read_json_file(path)
    if not isinstance(payload, dict):
        raise StandardsDataError(f"{path} must contain a JSON object")
    return payload


def write_imported_table(path: Path, payload: dict[str, Any]) -> None:
    """Write an import file, refusing to include any verified record.

    The refusal is at the write boundary rather than only at the parse
    boundary so that no code path can produce an on-disk import claiming to be
    verified.
    """
    from app.utils.errors import StandardsDataError

    rows = payload.get("symbols") or payload.get("records") or []
    for row in rows:
        if not isinstance(row, dict):
            continue
        status = Verification.canonical(str(row.get("verification", "")))
        if status == Verification.VERIFIED:
            raise StandardsDataError(
                f"refusing to write {path}: a record is marked 'verified'. Imports are "
                "provisional by construction; promote rows individually with "
                "scripts/promote_verified.py instead"
            )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )