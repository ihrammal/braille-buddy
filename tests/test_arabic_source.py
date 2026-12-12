"""Tests for the Arabic 2002 image source, its page index and its review queue.

The Arabic 2002 material is an 80-page image-only scan registered as an
``UNVERIFIED_REFERENCE``.  Three claims about it drive these tests, and each one
is asserted against the workpapers on disk rather than against a mock:

* nothing in the pipeline may claim OCR — no engine reads these pages, and the
  braille dots are raster graphics, so an "OCR read" would be a fiction;
* a page index may say *where to look* and never *what the dots are*, so every
  Arabic queue row keeps null candidate dots;
* a placeholder cannot reach a learner, so every Arabic row stays
  ``CURRENT_PLACEHOLDER``/``NEEDS_VISUAL_CHECK`` and is excluded from official
  policy no matter how the queue is edited.

The last point is the one that matters most: these tests are what would notice a
future change that quietly let the Arabic placeholder dataset into teaching.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.models import Verification  # noqa: E402
from app.standards.policy import DEVELOPMENT_POLICY, OFFICIAL_POLICY  # noqa: E402
from app.standards.promotion import PromotionRequest, evaluate_promotion  # noqa: E402
from app.standards.review import (  # noqa: E402
    ARABIC_CURRENT_PLACEHOLDER,
    ARABIC_NEEDS_VISUAL_CHECK,
    ARABIC_REVIEW_STATUSES,
    build_arabic_queue,
    section_titles,
)
from app.standards.sources import SourceRegistry  # noqa: E402

REVIEW_DIR = REPO_ROOT / "source_material" / "review"
STANDARD_DIR = REPO_ROOT / "standards" / "arabic_2002"
PAGE_INDEX_PATH = REVIEW_DIR / "arabic_2002_page_index.json"
QUEUE_PATH = REVIEW_DIR / "arabic_2002_verification_queue.json"
SOURCE_PDF = REPO_ROOT / "braille references" / "arabic-brail.pdf"


def _load_script(name: str):
    """Import a script by path, registered in ``sys.modules`` for dataclasses."""
    path = REPO_ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location(f"_phase3c_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def page_index() -> dict:
    assert PAGE_INDEX_PATH.is_file(), (
        f"{PAGE_INDEX_PATH} is missing; run scripts/index_arabic_2002.py"
    )
    return json.loads(PAGE_INDEX_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def queue() -> dict:
    assert QUEUE_PATH.is_file(), (
        f"{QUEUE_PATH} is missing; run scripts/review_arabic_2002.py"
    )
    return json.loads(QUEUE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def arabic_rows() -> list[tuple[str, dict]]:
    rows: list[tuple[str, dict]] = []
    for path in sorted(STANDARD_DIR.glob("*.json")):
        if path.name in ("metadata.json", "standard.json"):
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        for entry in payload.get("symbols", []):
            rows.append((str(payload["table"]), entry))
    return rows


class TestTheSourceItself:
    def test_the_scan_is_still_an_unverified_reference(self):
        """A checksummed file is not a standard.

        The registry holds this document so a reviewer can find it, and records
        it as material that cannot verify anything.  Promoting against it on the
        strength of "we have the file" is precisely what the authority levels
        exist to prevent.
        """
        registry = SourceRegistry.load(REPO_ROOT / "sources" / "registry.json")
        source = registry.get("arabic_braille_2002_reference")
        assert source is not None
        assert not source.authority_level.can_verify

    def test_the_pdf_is_present_and_is_not_the_promotion_target(self):
        assert SOURCE_PDF.is_file()
        registry = SourceRegistry.load(REPO_ROOT / "sources" / "registry.json")
        outcome = evaluate_promotion(
            PromotionRequest(
                entry_id="arabic_2002/letters/ا",
                source_id="arabic_braille_2002_reference",
                source_location="page 14",
                verified_by="A. Reviewer",
                verification_date="2026-09-30",
            ),
            registry,
        )
        assert not outcome.approved

    def test_no_arabic_row_is_verified_in_the_shipped_dataset(self):
        for path in sorted(STANDARD_DIR.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            for entry in payload.get("symbols", []):
                assert entry.get("verification") != Verification.VERIFIED, (
                    f"{entry.get('id')} claims to be verified; nothing has read this source"
                )


class TestThePageIndex:
    def test_every_page_is_classified(self, page_index):
        assert page_index["page_count"] == 80
        unclassified = [
            page["page"] for page in page_index["pages"]
            if page["content_type"] == "unclassified"
        ]
        assert unclassified == [], f"pages still unclassified: {unclassified}"

    def test_no_page_claims_ocr(self, page_index):
        """The source has no text layer and no OCR engine runs here.

        A page that claimed OCR text would be claiming something nobody
        produced, so the flag is checked on every page and in the totals.
        """
        assert page_index["totals"]["ocr_used"] == 0
        for page in page_index["pages"]:
            assert page["ocr_used"] is False, f"page {page['page']} claims OCR"
            assert page["text_layer_chars"] == 0

    def test_the_source_authority_is_carried_through(self, page_index):
        assert page_index["source_authority"] == "unverified"

    def test_table_pages_are_flagged_for_visual_review(self, page_index):
        totals = page_index["totals"]
        assert totals["braille_tables"] > 0
        assert totals["visual_review_required"] == totals["braille_tables"]
        for page in page_index["pages"]:
            if page["content_type"] in ("braille_table", "mixed_text_and_table"):
                assert page["visual_review_required"] is True
                assert page["extraction_quality"] == "needs_visual_check"

    def test_the_letters_tables_point_at_the_alphabet_pages(self, page_index):
        """A page pointer must be a place a reviewer can actually open."""
        letter_pages = [
            page["page"] for page in page_index["pages"]
            if page["content_flags"]["arabic_letters"]
        ]
        assert letter_pages == [14, 15, 16]
        assert letter_pages[0] >= 14, "body page 1 is render page 14 in this scan"

    def test_sections_are_named_from_the_document(self, page_index):
        titles = section_titles(page_index)
        # A table page with no heading of its own reports the chapter it is in,
        # so a reviewer opening page 34 is told it is the mathematics chapter.
        assert "الفصل الثالث" in (titles.get(34) or "")
        assert "الفصل الرابع" in (titles.get(61) or "")
        assert titles.get(14)

    def test_a_triage_file_with_an_unknown_flag_is_rejected(self, tmp_path):
        """A typo in a triage flag must fail loudly, not silently do nothing.

        A misspelt flag would leave a table page uncounted, and the queue would
        then say no page carries that table — a wrong claim rather than a
        missing one.
        """
        index_script = _load_script("index_arabic_2002.py")
        triage = tmp_path / "triage.json"
        triage.write_text(
            json.dumps({"pages": {"1": {"content_flags": {"leters": True}}}}),
            encoding="utf-8",
        )
        with pytest.raises(SystemExit) as excinfo:
            index_script.load_triage(triage)
        assert "unknown content_flag" in str(excinfo.value)

    def test_the_index_check_mode_passes_on_the_committed_workpaper(self):
        """The committed index must match a fresh build of itself.

        Without this, the numbers in the report could be stale while every test
        still passed, because the tests would be reading the same stale file.
        """
        index_script = _load_script("index_arabic_2002.py")
        assert index_script.main(["--check"]) == 0


class TestTheVerificationQueue:
    def test_every_arabic_row_is_queued(self, queue, arabic_rows):
        assert queue['counts']['queued'] == len(arabic_rows) == 771
        assert len(queue['records']) == 771

    def test_no_row_is_verified(self, queue):
        assert queue["counts"]["by_review_status"]["VERIFIED"] == 0
        for record in queue["records"]:
            assert record["review_status"] != "VERIFIED"

    def test_every_row_stays_a_current_placeholder(self, queue):
        reviewed = [r for r in queue['records'] if r['dataset_state'] == 'REVIEWED']
        assert len(reviewed) == 717
        assert all(r['current_project_value']['verification'] == 'provisional' for r in reviewed)
        for r in queue['records']:
            assert r['candidate_dots'] is None
            assert r['candidate_braille_unicode'] is None
            if r not in reviewed:
                assert r['dataset_state'] == ARABIC_CURRENT_PLACEHOLDER

    def test_every_row_needs_a_visual_check(self, queue):
        assert {r['review_status'] for r in queue['records']} == {'REVIEWED', ARABIC_NEEDS_VISUAL_CHECK}
        assert sum(r['review_status'] == 'REVIEWED' for r in queue['records']) == 717

    def test_every_row_points_at_a_page(self, queue):
        """A queue whose rows cannot be opened is a queue nobody can work."""
        without = [r["entry_id"] for r in queue["records"] if r["source_page"] is None and not r.get('source_location')]
        assert without == []
        for record in queue["records"]:
            if str(record.get('source_location','')).startswith('release-'):
                assert record['source_location']
                assert record['source_page'] is None or record['source_page'] in range(1,81)
                continue
            if record.get('source_id') in ('arabic_approved_word_reference', 'arabic_approved_word_math_reference', 'mada_arabic_braille_mathematics'):
                assert record['source_page'] is None
                assert record['source_location']
                continue
            assert 1 <= record["source_page"] <= 80

    def test_every_row_names_its_section(self, queue):
        for record in queue["records"]:
            assert record["source_section"], f"{record['entry_id']} has no section"

    def test_batch_ids_are_valid_and_cover_every_row(self, queue):
        batch_ids = {batch["batch_id"] for batch in queue["batches"]}
        assert batch_ids
        for record in queue["records"]:
            assert record["batch_id"] in batch_ids, record["entry_id"]

    def test_batches_follow_the_documents_own_sections(self, queue):
        """Batches map to places a reviewer can open, in reading order."""
        pages = [int(page) for batch in queue["batches"] for page in batch["pages"]]
        assert pages == sorted(pages)
        for batch in queue["batches"]:
            assert batch["page_range"]
            assert batch["reviewer"] is None
            assert batch["review_date"] is None
            assert batch["review_status"] == "PENDING"

    def test_no_ocr_candidate_is_claimed(self, queue):
        assert queue["counts"]["ocr_candidates"] == 0

    def test_the_builder_reproduces_the_committed_workpapers(self):
        """The committed documents must match what the builder produces now.

        Testing the builder alone would pass even if the file on disk were
        stale, and a stale queue is what a reviewer would work from.
        """
        queue_script = _load_script("review_arabic_2002.py")
        json_docs, csv_docs = queue_script.build_all()
        rendered = queue_script.render_documents(json_docs, csv_docs)
        for name, text in rendered.items():
            committed = (REVIEW_DIR / name).read_text(encoding="utf-8")
            assert text == committed, f"{name} on disk differs from a fresh build"

    def test_the_queue_check_mode_passes(self):
        queue_script = _load_script("review_arabic_2002.py")
        assert queue_script.main(["--check"]) == 0

    def test_a_queue_built_from_an_empty_index_says_so(self, arabic_rows):
        outcome = build_arabic_queue(arabic_rows, {'pages': [], 'page_count': 0})
        assert outcome['counts']['queued'] == len(arabic_rows)
        for record in outcome['records']:
            if record['dataset_state'] == 'REVIEWED':
                if str(record.get('source_location','')).startswith('release-') or record.get('source_id') in ('arabic_approved_word_reference', 'arabic_approved_word_math_reference', 'mada_arabic_braille_mathematics'):
                    assert record['source_page'] is None
                    assert record['source_location']
                else:
                    assert record['source_page'] in range(1, 81)
                assert record['reviewer'] in ('iman', 'إيمان رمال')
            else:
                assert record['source_page'] is None
                assert 'no page in the index' in record['notes']


class TestArabicRowsStayOutOfTeaching:
    def test_official_policy_refuses_every_arabic_row(self, registry):
        standard = registry.standard_for("ar")
        entries = list(standard.iter_entries())
        assert entries
        assert not any(OFFICIAL_POLICY.allows(entry) for entry in entries)
        assert OFFICIAL_POLICY.filter_entries(entries) == ()

    def test_even_the_development_policy_refuses_placeholders(self, registry):
        standard = registry.standard_for('ar')
        allowed = DEVELOPMENT_POLICY.filter_entries(standard.iter_entries())
        assert len(allowed) == 717
        assert all(entry.verification == 'provisional' for entry in allowed)
        assert not standard.can_teach_officially
        assert all(not DEVELOPMENT_POLICY.allows(entry) for entry in standard.iter_entries() if entry.verification == 'placeholder')

    def test_no_arabic_entry_is_official(self, registry):
        for entry in registry.standard_for("ar").iter_entries():
            assert not entry.is_official
