"""Build the machine-readable inventory of ``braille references/``.

Writes ``sources/document_inventory.json``: every file, its real format,
checksum, extractability, class, and the evidence behind that class.

Run after adding or removing anything in ``braille references/``.  The inventory
is what the source registry is checked against, so a file that exists but is not
registered -- or a source with no file behind it -- is visible rather than
silently ignored.

The reference folder is only ever *read*.  Nothing in this script writes to it.

Usage::

    python scripts/build_document_inventory.py
    python scripts/build_document_inventory.py --json      # summary only
    python scripts/build_document_inventory.py --check     # fail if stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.document_index import REFERENCE_ROOT, SOURCE_SUMMARY, classify
from app.standards.documents import (
    HIERARCHY,
    DocumentClass,
    ExtractionStatus,
    inventory_tree,
    may_verify,
)

INVENTORY_PATH = REPO_ROOT / "sources" / "document_inventory.json"


def build_inventory() -> dict:
    root = REPO_ROOT / REFERENCE_ROOT
    if not root.is_dir():
        raise SystemExit(f"error: {REFERENCE_ROOT}/ not found at {root}")

    records = inventory_tree(root, classifier=classify)

    by_format: dict[str, int] = {}
    by_class: dict[str, int] = {}
    by_extraction: dict[str, int] = {}
    for record in records:
        by_format[record.detected_format] = by_format.get(record.detected_format, 0) + 1
        by_class[record.document_class] = by_class.get(record.document_class, 0) + 1
        key = record.extraction or ExtractionStatus.NOT_APPLICABLE.value
        by_extraction[key] = by_extraction.get(key, 0) + 1

    families: dict[str, dict] = {}
    for record in records:
        entry = families.setdefault(
            record.source_id or "unclassified",
            {"files": 0, "bytes": 0, "document_class": record.document_class},
        )
        entry["files"] += 1
        entry["bytes"] += record.size_bytes

    return {
        "generated_by": "scripts/build_document_inventory.py",
        "reference_root": REFERENCE_ROOT,
        "file_count": len(records),
        "total_bytes": sum(r.size_bytes for r in records),
        "by_format": dict(sorted(by_format.items())),
        "by_document_class": dict(sorted(by_class.items())),
        "by_extraction": dict(sorted(by_extraction.items())),
        "hierarchy": [c.value for c in HIERARCHY],
        "may_verify_classes": [c.value for c in HIERARCHY if may_verify(c)],
        "source_families": dict(sorted(families.items())),
        "source_summary": [dict(s) for s in SOURCE_SUMMARY],
        "documents": [r.to_dict() for r in records],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="Print the summary as JSON.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the inventory on disk differs from a fresh build.",
    )
    args = parser.parse_args(argv)

    inventory = build_inventory()

    payload = json.dumps(inventory, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if not INVENTORY_PATH.is_file():
            print(f"error: {INVENTORY_PATH} does not exist", file=sys.stderr)
            return 1
        if INVENTORY_PATH.read_text(encoding="utf-8") != payload:
            print(
                f"error: {INVENTORY_PATH} is stale; run scripts/build_document_inventory.py",
                file=sys.stderr,
            )
            return 1
        print("the document inventory is current")
        return 0

    INVENTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    INVENTORY_PATH.write_text(payload, encoding="utf-8")

    if args.json:
        print(json.dumps(
            {k: v for k, v in inventory.items() if k != "documents"},
            ensure_ascii=False, indent=2,
        ))
        return 0

    print(f"INVENTORY: {REFERENCE_ROOT}/")
    print("=" * 72)
    print(f"  files:       {inventory['file_count']}")
    print(f"  total size:  {inventory['total_bytes'] / 1024 / 1024:.1f} MB")
    print()
    print("  by real format (detected from content, not extension):")
    for name, count in inventory["by_format"].items():
        print(f"    {name:<24} {count}")
    print()
    print("  by extraction status:")
    for name, count in inventory["by_extraction"].items():
        print(f"    {name:<24} {count}")
    print()
    print("  by document class:")
    for name, count in inventory["by_document_class"].items():
        flag = " <- may verify mappings" if may_verify(DocumentClass(name)) else ""
        print(f"    {name:<30} {count}{flag}")
    print()
    print("  source families:")
    for source_id, info in inventory["source_families"].items():
        print(
            f"    {source_id:<32} {info['files']:>3} files  "
            f"{info['bytes'] / 1024 / 1024:>6.1f} MB  {info['document_class']}"
        )
    print()
    unreadable = [
        d["relative_path"]
        for d in inventory["documents"]
        if d["extraction"] in (ExtractionStatus.IMAGE_ONLY.value, ExtractionStatus.ENCRYPTED.value)
    ]
    if unreadable:
        print(f"  REQUIRES MANUAL INSPECTION ({len(unreadable)}):")
        for path in unreadable:
            print(f"    - {path}")
        print()
        print("  These cannot be machine-read. They are NOT usable as evidence until a")
        print("  human transcribes them, and they are not classified as primary.")
    print(f"wrote {INVENTORY_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())