"""Approved reference cells preserve evidence and do not enable translation."""
import json
from pathlib import Path

from app.standards.registry import StandardRegistry
from app.standards.review_decisions import ReviewLog
from scripts.import_iman_remaining_review import SIGNED_FILES, parse_sheet

ROOT = Path(__file__).resolve().parent.parent


def test_signed_reference_cells_and_pending_item():
    standard = StandardRegistry(ROOT / "standards").standard_for("ar")
    entries = {e.entry_id: e for e in standard.iter_entries()}
    log = ReviewLog.load(ROOT / "source_material/review/review_records.json")
    counts = {"grade2": 0, "science": 0}
    for filename in SIGNED_FILES:
        if "rules" in filename:
            continue
        for item in parse_sheet(ROOT / "source_material/review_archive/iman-2026-10-22" / filename)["items"]:
            if item["decision"] != "approve":
                if item['review_id']=='arabic-contractions-review-005-012':
                    assert log.latest(item['review_id']).review_date=='2026-10-28'
                else:
                    assert item['review_id'] not in entries
                continue
            entry = entries[item["review_id"]]
            assert entry.symbol == item["title"]
            assert [list(c) for c in entry.cells] == item["cells"]
            assert entry.verification == "provisional"
            assert not entry.is_contraction
            record = [r for r in log.entries[entry.entry_id] if r.standard == "arabic_2002"][-1]
            assert record.decision == "APPROVE"
            assert json.loads(record.reviewed_value) == item["cells"]
            table = "science" if "chemical" in filename else "grade2"
            raw = json.loads((ROOT / f"standards/arabic_2002/{table}.json").read_text(encoding="utf-8"))
            row = next(r for r in raw["symbols"] if r["id"] == entry.entry_id)
            assert row["sources"][0]["source_location"] == record.source_location
            counts["science" if "chemical" in filename else "grade2"] += 1
    assert counts == {"grade2": 175, "science": 103}


def test_chemical_labels_do_not_replace_units():
    standard = StandardRegistry(ROOT / "standards").standard_for("ar")
    assert standard.find("N", table="science").entry_id == "science-001-N"
    assert standard.find("غير", table="grade2").cells == ((5,), (1,2,6))
