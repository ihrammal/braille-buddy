"""Comparison between imported source records and project standard data.

This produces *discrepancies*, and deliberately stops there.  It does not
resolve them, and it has no notion of a winner.  A difference between an
imported record and a project row means somebody has to go to the source text
and decide; which side is right is a question about the rulebook, not about the
counts.

Three categories, kept separate because they call for different responses:

``cells_differ``
    The two disagree about which dots are raised.  Always a real disagreement;
    never cosmetic.
``name_differs``
    The dots agree and the labels do not.  Usually a translation or a naming
    convention, sometimes a subtle reading difference, occasionally nothing at
    all.  Grouped separately so a reviewer does not drown in cosmetic rows and
    miss the dot disagreements.
``only_in_source`` / ``only_in_project``
    Present on one side only.  ``only_in_source`` is where new mappings are
    found; ``only_in_project`` is where invented mappings surface, and is the
    more interesting of the two.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from app.standards.ingest import ImportedRecord
from app.standards.models import SymbolEntry, Verification

__all__ = [
    "Discrepancy",
    "ComparisonSummary",
    "compare_records",
    "write_reports",
]


#: Report column order, fixed so downstream diffs of the CSV stay readable.
COLUMNS: tuple[str, ...] = (
    "kind",
    "symbol",
    "project_cells",
    "source_cells",
    "project_name",
    "source_name",
    "project_verification",
    "source_id",
    "source_location",
    "detail",
)


@dataclass(frozen=True, slots=True)
class Discrepancy:
    """One difference between an imported record and a project row."""

    kind: str
    symbol: str
    project_cells: str = ""
    source_cells: str = ""
    project_name: str = ""
    source_name: str = ""
    project_verification: str = ""
    source_id: str = ""
    source_location: str = ""
    detail: str = ""

    def to_row(self) -> dict[str, str]:
        return {
            "kind": self.kind,
            "symbol": self.symbol,
            "project_cells": self.project_cells,
            "source_cells": self.source_cells,
            "project_name": self.project_name,
            "source_name": self.source_name,
            "project_verification": self.project_verification,
            "source_id": self.source_id,
            "source_location": self.source_location,
            "detail": self.detail,
        }

    def to_dict(self) -> dict[str, Any]:
        return self.to_row()


@dataclass(frozen=True, slots=True)
class ComparisonSummary:
    """Everything one comparison produced."""

    standard_id: str
    source_id: str
    table: str
    discrepancies: tuple[Discrepancy, ...] = ()
    compared: int = 0
    agreed: int = 0

    @property
    def by_kind(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.discrepancies:
            counts[item.kind] = counts.get(item.kind, 0) + 1
        return counts

    @property
    def blocking(self) -> tuple[Discrepancy, ...]:
        """Discrepancies that must be resolved before teaching.

        A naming difference is not one of them.  A dot disagreement, a mapping
        present in only one place, and a project row whose cells do not match
        the source are all questions about correctness.
        """
        cosmetic = {"name_differs"}
        return tuple(d for d in self.discrepancies if d.kind not in cosmetic)

    def describe(self) -> str:
        counts = ", ".join(f"{k}={v}" for k, v in sorted(self.by_kind.items()))
        return (
            f"{self.standard_id}/{self.table} vs {self.source_id}: compared {self.compared}, "
            f"agreed {self.agreed}, discrepancies {len(self.discrepancies)}"
            + (f" ({counts})" if counts else "")
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "standard_id": self.standard_id,
            "source_id": self.source_id,
            "table": self.table,
            "compared": self.compared,
            "agreed": self.agreed,
            "blocking_discrepancies": len(self.blocking),
            "by_kind": self.by_kind,
            "discrepancies": [d.to_dict() for d in self.discrepancies],
        }


def _format_cells(cells: Iterable[Iterable[int]]) -> str:
    return " ".join("".join(str(dot) for dot in cell) for cell in cells)


def _key(symbol: str, category: str = "") -> tuple[str, str]:
    """Identity for matching a record to a row.

    Keyed on category as well as symbol, because a symbol legitimately maps to
    different cells in different categories -- capital sign and letter, opener
    and closer of a paired punctuation mark.
    """
    return (symbol, category)


def _match(
    record: ImportedRecord,
    by_key: dict[tuple[str, str], SymbolEntry],
    by_symbol: dict[str, list[SymbolEntry]],
) -> tuple[SymbolEntry | None, bool]:
    """Find the project row a record refers to.

    Returns the row, and whether the match was ambiguous.  An import usually
    carries no category at all while project rows always do, so matching on
    symbol alone is the normal path; the category is used first only when the
    record supplies one.  When a symbol has several project rows and the record
    cannot say which, that is reported rather than resolved by picking the
    first, because picking the first would silently compare against whichever
    row happened to be loaded first.
    """
    if record.category:
        exact = by_key.get(_key(record.symbol, record.category))
        if exact is not None:
            return exact, False

    candidates = by_symbol.get(record.symbol, [])
    if not candidates:
        return None, False
    if len(candidates) > 1:
        return None, True
    return candidates[0], False


def compare_records(
    records: Iterable[ImportedRecord],
    entries: Iterable[SymbolEntry],
    *,
    standard_id: str = "",
    source_id: str = "",
    table: str = "",
) -> ComparisonSummary:
    """Compare imported records against project rows.

    Each project row is consumed by at most one record, tracked by identity
    rather than by key, so a symbol with several rows is not reported as one
    source record being inserted many times.
    """
    record_list = list(records)
    entry_list = list(entries)

    by_key: dict[tuple[str, str], SymbolEntry] = {}
    by_symbol: dict[str, list[SymbolEntry]] = {}
    for entry in entry_list:
        by_key.setdefault(_key(entry.symbol, entry.category or ""), entry)
        by_symbol.setdefault(entry.symbol, []).append(entry)

    found: list[Discrepancy] = []
    consumed: set[int] = set()
    agreed = 0
    compared = 0

    for record in record_list:
        compared += 1
        entry, ambiguous = _match(record, by_key, by_symbol)

        if ambiguous:
            found.append(
                Discrepancy(
                    kind="ambiguous_in_project",
                    symbol=record.symbol,
                    source_cells=_format_cells(record.cells),
                    source_name=record.name,
                    source_id=record.source_id,
                    source_location=record.source_location,
                    detail=(
                        f"the project has several rows for {record.symbol!r} and the record "
                        "names no category, so it cannot be matched to one of them"
                    ),
                )
            )
            continue

        if entry is None:
            found.append(
                Discrepancy(
                    kind="only_in_source",
                    symbol=record.symbol,
                    source_cells=_format_cells(record.cells),
                    source_name=record.name,
                    project_verification="",
                    source_id=record.source_id,
                    source_location=record.source_location,
                    detail=(
                        "the source has a mapping for this symbol but the project has none"
                    ),
                )
            )
            continue

        consumed.add(id(entry))

        project_cells = _format_cells(entry.cells)
        source_cells = _format_cells(record.cells)

        if project_cells != source_cells:
            found.append(
                Discrepancy(
                    kind="cells_differ",
                    symbol=record.symbol,
                    project_cells=project_cells,
                    source_cells=source_cells,
                    project_name=entry.name,
                    source_name=record.name,
                    project_verification=entry.verification,
                    source_id=record.source_id,
                    source_location=record.source_location,
                    detail=(
                        f"project has dots {project_cells!r}, the source has {source_cells!r}; "
                        "one of the two is misread"
                    ),
                )
            )
            continue

        agreed += 1
        if entry.name and record.name and entry.name.casefold() != record.name.casefold():
            found.append(
                Discrepancy(
                    kind="name_differs",
                    symbol=record.symbol,
                    project_cells=project_cells,
                    source_cells=source_cells,
                    project_name=entry.name,
                    source_name=record.name,
                    project_verification=entry.verification,
                    source_id=record.source_id,
                    source_location=record.source_location,
                    detail=(
                        "the dots agree, so this is a labelling or translation difference "
                        "rather than a mapping disagreement"
                    ),
                )
            )

    # Mappings the source says nothing about.  This is where invented mappings
    # surface, which is why it is reported rather than filtered out.
    for entry in entry_list:
        if id(entry) in consumed:
            continue
        found.append(
            Discrepancy(
                kind="only_in_project",
                symbol=entry.symbol,
                project_cells=_format_cells(entry.cells),
                project_name=entry.name,
                project_verification=entry.verification,
                source_id=source_id,
                detail=(
                    "the project has a mapping for this symbol but the imported source table "
                    "does not mention it. Absence from one table is not evidence against the "
                    "mapping; the source may cover it elsewhere"
                ),
            )
        )

    return ComparisonSummary(
        standard_id=standard_id,
        source_id=source_id,
        table=table,
        discrepancies=tuple(found),
        compared=compared,
        agreed=agreed,
    )


def write_reports(summary: ComparisonSummary, directory: Path) -> tuple[Path, Path]:
    """Write the CSV and JSON reports, and return both paths.

    CSV for reading in a spreadsheet during a review session, JSON for diffing
    between runs and for machines.  The two are written from the same
    ``ComparisonSummary`` so they cannot disagree.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{summary.standard_id or 'unknown'}-{summary.table or 'table'}"
    csv_path = directory / f"{stem}-discrepancies.csv"
    json_path = directory / f"{stem}-discrepancies.json"

    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS))
        writer.writeheader()
        for item in summary.discrepancies:
            writer.writerow(item.to_row())

    json_path.write_text(
        json.dumps(summary.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return csv_path, json_path