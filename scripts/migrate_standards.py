"""Migrate the bundled standards datasets to the Phase 2 data model.

This script is deliberately conservative.  It exists because the pre-Phase-2
data made claims the project cannot support, and the fix is to *remove* those
claims rather than to restate them more confidently.

What it does, and why:

``requires_verification`` -> ``provisional``
    The legacy status meant "a mapping is recorded and a human still has to
    confirm this", which is precisely what ``provisional`` means now.  It does
    not mean the row is a stand-in, and treating it as one blocked real UEB
    mappings that the data genuinely records.

``verified`` -> ``provisional``
    Every UEB row that claimed ``verified`` cited the single string
    ``"Unified English Braille (UEB) rulebook, alphabetic and numeric
    cells"``.  That names no authority, no edition, no year, no section and
    no page, and the project has never held the ICEB 2024 rulebook.  A
    ``verified`` status is a claim that a named person checked a mapping
    against a specific publication; that check did not happen, so the status
    was false.  Downgrading is the honest correction, and it is reversible
    the moment someone does the work and records it.

Arabic Braille 2002 -> ``placeholder`` throughout
    ``standards/arabic_2002/`` documents itself as a deterministic stand-in:
    the Arabic alphabet in alphabetical order mapped onto the a-z cell
    inventory.  That is not an unverified *claim* about Arabic Braille, it is
    a known-fake stand-in, which is the definition of a placeholder.  Its
    ``metadata.json`` is written with ``is_sample: true``.

What it deliberately does **not** do
    It never invents a page number, an edition string, a reviewer name or a
    verification date.  Rows keep whatever legacy citation text they had, as
    a free-text note, and the validator reports them as missing structured
    metadata.  An invented citation would be worse than a missing one, because
    it would survive review.

The script is idempotent: running it twice changes nothing the second time.

Usage::

    python scripts/migrate_standards.py            # migrate in place
    python scripts/migrate_standards.py --check    # report, change nothing
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Final

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.models import Verification  # noqa: E402

__all__ = ["main", "migrate_dataset", "migrate_all", "DATASET_METADATA"]

#: Legacy status -> Phase 2 status.
#:
#: ``requires_verification`` -> ``placeholder``.
#: The legacy status meant "a human still has to confirm this", and checking
#: the data confirms the rows concerned are not recorded mappings at all: all
#: 24 of them carry ``cells: null`` and ``dot_numbers: []``, i.e. a shell with
#: no mapping in it.  ``placeholder`` describes exactly that.  Promoting them to
#: ``provisional`` on the strength of the old status string alone would assert
#: that a mapping exists, which is the error this migration exists to remove.
_STATUS_MAP: dict[str, str] = {
    Verification.VERIFIED: Verification.PROVISIONAL,
    Verification.PROVISIONAL: Verification.PROVISIONAL,
    Verification.REQUIRES_VERIFICATION: Verification.PLACEHOLDER,
}

#: Datasets whose every row is a declared stand-in rather than a claim.
#: These are forced to ``placeholder`` regardless of their legacy status.
_FORCE_PLACEHOLDER: frozenset[str] = frozenset({"arabic_2002"})

#: Provenance records written to ``standards/<id>/metadata.json``.
#:
#: Only facts the project can actually state appear here.  ``sources`` is
#: empty for both datasets because the project holds neither publication; the
#: validator reports that as incomplete evidence rather than pretending.
DATASET_METADATA: dict[str, dict[str, Any]] = {
    "ueb": {
        "standard": "ueb",
        "name": "Unified English Braille",
        "language": "en",
        "edition": "Rules of Unified English Braille, Third Edition (2024)",
        "authority": "International Council on English Braille (ICEB)",
        "dataset_version": "2.0.0",
        "last_verified": "",
        "is_sample": False,
        "verification": Verification.PROVISIONAL,
        "languages": ["en"],
        "sources": [],
        "notes": (
            "TARGET EDITION, NOT YET CHECKED. metadata.json names the edition this "
            "dataset is meant to converge on: ICEB, Rules of Unified English Braille, "
            "Third Edition (2024). No row has been checked against that publication - "
            "the project does not hold a copy - so every row is 'provisional' and the "
            "learner-safety policy keeps the material out of official instruction. "
            "Technical areas (mathematics, science, computer notation) additionally "
            "depend on separate ICEB guidance, which is tracked as its own future "
            "source and is not yet represented here. 'last_verified' stays empty until "
            "a reviewer records a real date."
        ),
    },
    "arabic_2002": {
        "standard": "arabic_2002",
        "name": "Arabic Braille 2002",
        "language": "ar",
        "edition": "Arabic Braille, 2002 (Arab League standard)",
        "authority": "Arab League",
        "dataset_version": "2.0.0",
        "last_verified": "",
        "is_sample": True,
        "verification": Verification.PLACEHOLDER,
        "languages": ["ar"],
        "sources": [],
        "notes": (
            "SAMPLE DATASET - STANDS IN FOR A STANDARD THE PROJECT DOES NOT HOLD. The "
            "2002 Arab League Arabic Braille table has never been supplied to this "
            "project. The rows here are a deterministic placeholder (the Arabic "
            "alphabet in alphabetical order mapped onto the a-z cell inventory) kept "
            "only so the application is runnable and so the pipeline is testable. "
            "Because the cells are a known stand-in rather than an unverified claim, "
            "every row is 'placeholder' and the learner-safety policy excludes all of "
            "them from teaching under every release class. Replacing this directory "
            "with the real table, and re-running this script, is the only supported "
            "route to teaching Arabic Braille."
        ),
    },
}


def _read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: Path, payload: Any) -> bool:
    """Write *payload* only if it differs from what is already there."""
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    return True


def _migrate_table(payload: dict[str, Any], *, force_placeholder: bool) -> tuple[dict[str, Any], Counter]:
    """Migrate one table payload, returning it and a status-change counter."""
    changes: Counter = Counter()
    rows = payload.get("symbols", [])
    migrated_rows: list[dict[str, Any]] = []

    for index, row in enumerate(rows):
        new_row = dict(row)
        legacy = str(row.get("verification", "")).strip()
        if force_placeholder:
            target = Verification.PLACEHOLDER
        else:
            target = _STATUS_MAP.get(legacy, legacy or Verification.PROVISIONAL)
        if target != legacy:
            changes[f"{legacy or '(unset)'}->{target}"] += 1
        new_row["verification"] = target

        # Give every row a stable id so a reviewer can cite it in review notes
        # and so duplicate detection has something to work with.
        if not new_row.get("id"):
            new_row["id"] = f"{payload.get('table', 'row')}-{index:03d}-{row.get('symbol', '')}"

        # The legacy free-text citation is retained as a note rather than being
        # promoted into a structured source record: a sentence is not a
        # citation, and turning it into one would be inventing provenance.
        legacy_sources = row.get("sources") or []
        structured = row.get("source")
        if not structured and legacy_sources:
            new_row["sources"] = list(legacy_sources)
            new_row["source_unparsed"] = list(legacy_sources)
            changes["source_unparsed"] += len(legacy_sources)

        migrated_rows.append(new_row)

    new_payload = dict(payload)
    new_payload["symbols"] = migrated_rows
    if payload.get("verification"):
        new_payload["verification"] = (
            Verification.PLACEHOLDER if force_placeholder
            else _STATUS_MAP.get(str(payload["verification"]), str(payload["verification"]))
        )
    return new_payload, changes


def migrate_dataset(root: Path, standard_id: str, *, check_only: bool = False) -> dict[str, Any]:
    """Migrate one dataset directory.  Returns a summary of what changed."""
    dataset_dir = root / standard_id
    if not dataset_dir.is_dir():
        return {"standard": standard_id, "changed": False, "reason": "directory not found"}

    force_placeholder = standard_id in _FORCE_PLACEHOLDER
    changes: Counter = Counter()
    changed_files: list[str] = []
    before: Counter = Counter()
    after: Counter = Counter()

    for table_path in sorted(dataset_dir.glob("*.json")):
        if table_path.name in {"standard.json", "metadata.json"}:
            continue
        payload = _read_json(table_path)
        if not isinstance(payload, dict):
            continue
        before.update(str(row.get("verification", "")) for row in payload.get("symbols", []))
        migrated, table_changes = _migrate_table(payload, force_placeholder=force_placeholder)
        after.update(str(row.get("verification", "")) for row in migrated.get("symbols", []))
        changes.update(table_changes)
        if not check_only and _write_json(table_path, migrated):
            changed_files.append(table_path.name)

    metadata_path = dataset_dir / "metadata.json"
    metadata = dict(DATASET_METADATA.get(standard_id, {}))
    if not check_only and metadata:
        # ``sources`` stays empty on purpose: the project holds no publication.
        if _write_json(metadata_path, metadata):
            changed_files.append("metadata.json")

    if standard_id in _STANDARD_NOTES and not check_only:
        if _reconcile_standard_json(dataset_dir, standard_id):
            changed_files.append("standard.json")

    return {
        "standard": standard_id,
        "changed": bool(changed_files),
        "files": changed_files,
        "status_before": dict(before),
        "status_after": dict(after),
        "changes": dict(changes),
        "force_placeholder": force_placeholder,
    }


#: Replacement ``version``/``notes`` for the legacy ``standard.json`` files.
#:
#: The old UEB file claimed the alphabetic and numeric cells were "marked
#: verified" and named a 2012/2018 edition.  Neither is true any more: the
#: citations were too vague to survive the source audit, so every row was
#: downgraded, and the edition this project intends to work from is the 2024
#: third edition, which is recorded in ``metadata.json`` and has not been
#: checked against.  A legacy file that still makes the old claim is worse than
#: no file at all, so the migration reconciles it rather than leaving it to rot.
_STANDARD_NOTES: Final[dict[str, dict[str, str]]] = {
    "ueb": {
        "version": "ICEB Rules of Unified English Braille, Third Edition (2024) - TARGET, NOT YET CHECKED",
        "notes": (
            "UNVERIFIED. No row in this dataset has been checked against the "
            "2024 third edition, so nothing may claim to be verified and nothing "
            "may be used for official transcription. Rows are provisional where a "
            "plausible mapping is recorded and placeholder where no source was "
            "available. Provenance lives in metadata.json; this file is kept only "
            "for backward compatibility and the two must be kept in step."
        ),
    },
    "arabic_2002": {
        "version": "Arabic Braille 2002 (Arab League) - NOT SUPPLIED, DATA IS A PLACEHOLDER",
        "notes": (
            "PLACEHOLDER DATASET. The 2002 Arab League Arabic Braille table has "
            "not been supplied to this project, so every row below is a "
            "deterministic stand-in that exists only so the interface can be "
            "exercised. None of it may be taught, transcribed from, or described "
            "as Arabic Braille. See metadata.json for the full statement."
        ),
    },
}


def _reconcile_standard_json(dataset_dir: Path, standard_id: str) -> bool:
    """Bring the legacy ``standard.json`` prose in line with the migration.

    Only ``version`` and ``notes`` are rewritten.  The tables index and the
    citation strings are left exactly as they are: the migration preserved them
    verbatim in ``source_unparsed`` so the original text stays auditable, and
    dropping them here would destroy that record.
    """
    path = dataset_dir / "standard.json"
    if not path.exists():
        return False
    payload = _read_json(path)
    if not isinstance(payload, dict):
        return False
    updates = _STANDARD_NOTES[standard_id]
    if all(payload.get(key) == value for key, value in updates.items()):
        return False
    payload.update(updates)
    return _write_json(path, payload)


def migrate_all(root: Path | None = None, *, check_only: bool = False) -> list[dict[str, Any]]:
    """Migrate every dataset under *root* (default: the bundled ``standards/``)."""
    standards_root = Path(root) if root else REPO_ROOT / "standards"
    if not standards_root.is_dir():
        raise SystemExit(f"error: no standards directory at {standards_root}")
    return [
        migrate_dataset(standards_root, child.name, check_only=check_only)
        for child in sorted(standards_root.iterdir())
        if child.is_dir()
    ]


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python scripts/migrate_standards.py``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="report what would change without writing anything",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="standards directory (default: the bundled standards/)",
    )
    args = parser.parse_args(argv)

    summaries = migrate_all(args.root, check_only=args.check)
    if not summaries:
        print("error: no datasets found", file=sys.stderr)
        return 1

    for summary in summaries:
        standard = summary["standard"]
        print(f"{standard}")
        if summary.get("reason"):
            print(f"  skipped: {summary['reason']}")
            continue
        before = summary["status_before"]
        after = summary["status_after"]
        total = sum(before.values())
        print(f"  entries : {total}")
        print(f"  before  : {_format_counts(before)}")
        print(f"  after   : {_format_counts(after)}")
        for label, count in sorted(summary["changes"].items()):
            print(f"  {label:32} {count}")
        if args.check:
            print("  (check mode: nothing written)")
        else:
            print(f"  files written: {', '.join(summary['files']) or 'none'}")
    return 0


def _format_counts(counts: dict[str, int]) -> str:
    if not counts:
        return "(none)"
    return ", ".join(f"{name or '(unset)'}={value}" for name, value in sorted(counts.items()))


if __name__ == "__main__":  # pragma: no cover - script entry point
    raise SystemExit(main())
