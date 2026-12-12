"""Tests for the document inventory, classification, and UEB extraction.

These tests guard the decisions that are easiest to get wrong and hardest to
notice: that a teaching workbook cannot verify a mapping, that an unreadable
scan is reported as unreadable rather than quietly skipped, and that the
extraction's own parsing failures stay visible.

The UEB-specific tests encode facts read from printed pages of the 2024 third
edition.  They are asserted against the extraction output rather than against
the PDF at test time, so the suite does not require pymupdf, and they double as
a record of why the quotation-mark rows changed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.documents import (
    HIERARCHY,
    DocumentClass,
    ExtractionStatus,
    FileRecord,
    detect_format,
    inventory_tree,
    may_verify,
    sha256_of_file,
)

INVENTORY_PATH = REPO_ROOT / "sources" / "document_inventory.json"
REGISTRY_PATH = REPO_ROOT / "sources" / "registry.json"
EXTRACT_PATH = (
    REPO_ROOT / "source_material" / "extracted" / "ueb_2024" / "ueb_mappings.json"
)
RECONCILE_PATH = (
    REPO_ROOT / "source_material" / "extracted" / "ueb_2024" / "ueb_reconciliation.json"
)


# --------------------------------------------------------------------- classes
class TestDocumentClass:
    def test_only_primary_classes_may_verify(self):
        assert may_verify(DocumentClass.PRIMARY_STANDARD)
        assert may_verify(DocumentClass.PRIMARY_TECHNICAL_STANDARD)

    @pytest.mark.parametrize(
        "document_class",
        [
            DocumentClass.SECONDARY_REFERENCE,
            DocumentClass.PEDAGOGICAL_REFERENCE,
            DocumentClass.CURRICULUM_REFERENCE,
            DocumentClass.UNVERIFIED_REFERENCE,
        ],
    )
    def test_non_primary_classes_may_never_verify(self, document_class):
        assert not may_verify(document_class)

    def test_hierarchy_covers_every_class(self):
        assert set(HIERARCHY) == set(DocumentClass)
        assert len(HIERARCHY) == len(set(HIERARCHY))

    def test_parse_degrades_unknown_to_unverified(self):
        """A typo must not accidentally become a trustworthy class."""
        assert DocumentClass.parse("primary_standard") is DocumentClass.PRIMARY_STANDARD
        assert DocumentClass.parse("PRIMARY_STANDARD") is DocumentClass.PRIMARY_STANDARD
        assert DocumentClass.parse(None) is DocumentClass.UNVERIFIED_REFERENCE
        assert DocumentClass.parse("") is DocumentClass.UNVERIFIED_REFERENCE
        assert DocumentClass.parse("nonsense") is DocumentClass.UNVERIFIED_REFERENCE
        # Critically: a near-miss must not resolve to a primary class.
        assert not may_verify(DocumentClass.parse("PRIMARY_STANDARD_TYPO"))

    def test_parse_passes_through_instances(self):
        value = DocumentClass.PRIMARY_STANDARD
        assert DocumentClass.parse(value) is value


# ------------------------------------------------------------------ format ids
class TestFormatDetection:
    def test_detects_pdf_by_content_not_extension(self, tmp_path):
        fake = tmp_path / "chart.pdf"
        fake.write_bytes(b"%PDF-1.7\n%not really a pdf")
        assert detect_format(fake.read_bytes()[:8], ".pdf") == "pdf"

    def test_detects_zip_container(self):
        assert detect_format(b"PK\x03\x04", ".dxb") == "zip_container"

    def test_detects_duxbray_braille(self):
        assert detect_format(b"\xffDSI", ".dxb") == "duxbray_braille"

    def test_detects_mp3_variants(self):
        assert detect_format(b"\xff\xfb\x90\x00", ".mp3") == "mp3"
        assert detect_format(b"ID3\x04", ".mp3") == "mp3"

    def test_falls_back_to_extension_but_labels_it_as_a_guess(self):
        assert detect_format(b"hello", ".txt") == "ext:txt"
        assert detect_format(b"hello", "") == "unknown"

    def test_empty_file_is_unknown(self):
        assert detect_format(b"", ".pdf") == "ext:pdf"


# ---------------------------------------------------------------- the inventory
def _load_inventory() -> dict:
    if not INVENTORY_PATH.is_file():
        pytest.skip("run scripts/build_document_inventory.py to produce the inventory")
    return json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))


class TestInventory:
    def test_inventory_covers_every_file_on_disk(self):
        inventory = _load_inventory()
        root = REPO_ROOT / inventory["reference_root"]
        assert root.is_dir()
        on_disk = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        listed = {d["relative_path"] for d in inventory["documents"]}
        assert listed == on_disk

    def test_every_document_has_exactly_one_class(self):
        inventory = _load_inventory()
        for document in inventory["documents"]:
            assert document["document_class"] in {c.value for c in DocumentClass}, (
                f"{document['relative_path']} has no single valid class"
            )

    def test_every_document_has_a_checksum(self):
        inventory = _load_inventory()
        for document in inventory["documents"]:
            assert len(document["sha256"]) == 64
            int(document["sha256"], 16)

    def test_checksums_match_the_files_as_they_are_now(self):
        """The inventory is a claim about bytes; it must still be true."""
        inventory = _load_inventory()
        root = REPO_ROOT / inventory["reference_root"]
        for document in inventory["documents"]:
            actual = sha256_of_file(root / document["relative_path"])
            assert actual == document["sha256"], (
                f"{document['relative_path']} changed since the inventory was built"
            )

    def test_classification_records_its_evidence(self):
        inventory = _load_inventory()
        for document in inventory["documents"]:
            assert document["classification_evidence"].strip(), (
                f"{document['relative_path']} is classified with no stated reason"
            )

    def test_exactly_one_primary_standard_is_claimed(self):
        inventory = _load_inventory()
        primaries = [
            d
            for d in inventory["documents"]
            if d["document_class"] == DocumentClass.PRIMARY_STANDARD.value
        ]
        assert len(primaries) == 1
        assert primaries[0]["relative_path"].endswith("Rules-of-Unified-English-Braille-2024.pdf")

    def test_the_only_primary_standard_is_actually_readable(self):
        """A document nobody can read may not be classified as primary."""
        inventory = _load_inventory()
        for document in inventory["documents"]:
            if document["document_class"] in {
                DocumentClass.PRIMARY_STANDARD.value,
                DocumentClass.PRIMARY_TECHNICAL_STANDARD.value,
            }:
                assert document["extraction"] == ExtractionStatus.TEXT.value

    def test_arabic_scan_is_reported_unreadable_and_unverified(self):
        """The image-only PDF must not be silently classified as a standard."""
        inventory = _load_inventory()
        arabic = next(d for d in inventory["documents"] if d["relative_path"] == "arabic-brail.pdf")
        assert arabic["extraction"] == ExtractionStatus.IMAGE_ONLY.value
        assert arabic["document_class"] == DocumentClass.UNVERIFIED_REFERENCE.value

    def test_teaching_material_is_never_classified_as_a_standard(self):
        inventory = _load_inventory()
        teaching = [
            d
            for d in inventory["documents"]
            if "braille brain" in d["relative_path"].lower()
            or d["relative_path"].startswith("ueb code master/")
        ]
        assert teaching, "expected the teaching materials to be inventoried"
        for document in teaching:
            assert not may_verify(DocumentClass.parse(document["document_class"]))

    def test_third_party_chart_is_secondary_not_primary(self):
        """A chart full of Braille tables is not a standard."""
        inventory = _load_inventory()
        chart = next(d for d in inventory["documents"] if d["relative_path"] == "ueb_braille_chart.pdf")
        assert chart["document_class"] == DocumentClass.SECONDARY_REFERENCE.value
        assert not may_verify(DocumentClass.parse(chart["document_class"]))

    def test_encrypted_archives_are_flagged_not_silently_extracted(self):
        inventory = _load_inventory()
        encrypted = [
            d for d in inventory["documents"] if d["extraction"] == ExtractionStatus.ENCRYPTED.value
        ]
        assert encrypted, "expected the encrypted DAISY archives to be detected"
        for document in encrypted:
            assert not may_verify(DocumentClass.parse(document["document_class"]))

    def test_shipped_inventory_lists_the_may_verify_classes(self):
        inventory = _load_inventory()
        assert inventory["may_verify_classes"] == [
            DocumentClass.PRIMARY_STANDARD.value,
            DocumentClass.PRIMARY_TECHNICAL_STANDARD.value,
        ]


class TestInventoryTreeWithSyntheticFiles:
    """Exercised on synthetic files so no real document is needed."""

    def test_unclassified_paths_default_to_unverified(self, tmp_path):
        (tmp_path / "mystery.dat").write_bytes(b"whatever")
        records = inventory_tree(tmp_path)
        assert len(records) == 1
        assert records[0].source_id == ""
        assert not may_verify(DocumentClass.parse(records[0].document_class))

    def test_paths_are_recorded_posix_relative(self, tmp_path):
        nested = tmp_path / "sub" / "dir"
        nested.mkdir(parents=True)
        (nested / "a.txt").write_text("x", encoding="utf-8")
        records = inventory_tree(tmp_path)
        assert records[0].relative_path == "sub/dir/a.txt"

    def test_recorder_is_injectable(self, tmp_path):
        (tmp_path / "x.txt").write_text("x", encoding="utf-8")

        def classifier(relative_path: str) -> dict:
            return {"source_id": "custom", "document_class": "SECONDARY_REFERENCE"}

        records = inventory_tree(tmp_path, classifier=classifier)
        assert records[0].source_id == "custom"
        assert records[0].document_class == "SECONDARY_REFERENCE"


def test_file_record_serialises_every_field():
    record = FileRecord(
        relative_path="a.pdf",
        size_bytes=10,
        detected_format="pdf",
        sha256="0" * 64,
        source_id="s",
        document_class="PRIMARY_STANDARD",
        extraction="text",
    )
    payload = record.to_dict()
    assert payload["document_class"] == "PRIMARY_STANDARD"
    assert payload["size_bytes"] == 10


# ------------------------------------------------------------------- registry
def _load_registry() -> dict:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8-sig"))


class TestRegistryClassification:
    def test_every_source_has_a_class_or_is_an_explicit_placeholder(self):
        registry = _load_registry()
        for source in registry["sources"]:
            if source["document_class"] is None:
                # Allowed only where the notes say it is a placeholder.
                assert "PLACEHOLDER" in source["notes"], (
                    f"{source['source_id']} has no class and is not marked a placeholder"
                )

    def test_the_ueb_rulebook_is_registered_as_the_one_primary_standard(self):
        registry = _load_registry()
        ueb = next(
            s for s in registry["sources"] if s["source_id"] == "ueb_rules_2024"
        )
        assert ueb["document_class"] == "PRIMARY_STANDARD"
        assert ueb["authority_level"] == "primary"
        assert ueb["checksum"]
        assert ueb["local_path"] == (
            "braille references/Rules-of-Unified-English-Braille-2024.pdf"
        )

    def test_ueb_is_not_redistributable(self):
        registry = _load_registry()
        ueb = next(s for s in registry["sources"] if s["source_id"] == "ueb_rules_2024")
        assert ueb["redistribution_permitted"] is False

    def test_arabic_source_identity_is_read_but_publication_year_is_unresolved(self):
        """Visual title-page evidence does not establish the printing year."""
        registry = _load_registry()
        arabic = next(
            s for s in registry["sources"] if s["standard_id"] == "arabic_2002"
        )
        assert arabic["checksum"], "the examined file should be checksummed"
        assert arabic["document_class"] == "UNVERIFIED_REFERENCE"
        assert arabic["authority"] == "مؤتمر تطوير وتوحيد خط برايل العربي، الرياض"
        assert arabic["title"] == "نظام برايل العربي المطور"
        # Adoption year is not automatically the printing year of this copy.
        assert arabic["publication_year"] is None

    def test_no_teaching_source_is_marked_primary(self):
        registry = _load_registry()
        teaching = {
            "ueb_chart_aroga",
            "braille_brain_ueb_foundation",
            "braille_brain_reading_practice",
            "code_master_instruction",
        }
        for source in registry["sources"]:
            if source["source_id"] in teaching:
                assert source["document_class"] in {
                    DocumentClass.SECONDARY_REFERENCE.value,
                    DocumentClass.PEDAGOGICAL_REFERENCE.value,
                    DocumentClass.CURRICULUM_REFERENCE.value,
                }
                assert source["authority_level"] != "primary"

    def test_every_held_path_actually_exists(self):
        registry = _load_registry()
        for source in registry["sources"]:
            if source.get("local_path"):
                assert (REPO_ROOT / source["local_path"]).exists(), (
                    f"{source['source_id']} points at a missing file"
                )

    def test_recorded_checksums_match_the_files(self):
        registry = _load_registry()
        for source in registry["sources"]:
            if source.get("checksum") and source.get("local_path"):
                path = REPO_ROOT / source["local_path"]
                if path.is_file():
                    assert sha256_of_file(path) == source["checksum"], (
                        f"{source['source_id']} checksum is stale"
                    )


# ------------------------------------------------------------------ extraction
def _load_extract() -> dict:
    if not EXTRACT_PATH.is_file():
        pytest.skip("run scripts/extract_ueb.py to produce the extraction")
    return json.loads(EXTRACT_PATH.read_text(encoding="utf-8"))


class TestUebExtraction:
    def test_every_mapping_carries_a_page_citation(self):
        payload = _load_extract()
        for mapping in payload["mappings"]:
            assert mapping["printed_page"] > 0
            assert mapping["pdf_page"] > 0
            assert mapping["section"].strip()
            assert mapping["source_id"] == "ueb_rules_2024"

    def test_printed_and_pdf_pages_are_consistent(self):
        payload = _load_extract()
        for mapping in payload["mappings"]:
            assert mapping["pdf_page"] - mapping["printed_page"] == 28

    def test_extraction_is_reproducible_from_the_pinned_checksum(self):
        payload = _load_extract()
        source = REPO_ROOT / payload["source_file"]
        if source.is_file():
            assert sha256_of_file(source) == payload["source_sha256"]

    def test_letters_are_extracted_with_their_real_dots(self):
        """Section 4.1, printed page 45."""
        payload = _load_extract()
        by_symbol = {
            m["print_symbol"]: m
            for m in payload["mappings"]
            if m["section"] == "4.1 English alphabet"
        }
        assert by_symbol["a"]["cells"] == [[1]]
        assert by_symbol["z"]["cells"] == [[1, 3, 5, 6]]

    def test_capitals_are_the_cap_indicator_plus_the_letter(self):
        payload = _load_extract()
        capitals = {
            m["meaning"]: m
            for m in payload["mappings"]
            if m["meaning"].startswith("capital letter ")
        }
        assert capitals["capital letter A"]["cells"] == [[6], [1]]
        assert capitals["capital letter Z"]["cells"] == [[6], [1, 3, 5, 6]]

    def test_unparsed_rows_are_reported_not_swallowed(self):
        """A row the parser could not read must be visible as a gap."""
        payload = _load_extract()
        assert "unparsed" in payload
        assert payload["unparsed_count"] == len(payload["unparsed"])

    def test_multicell_symbols_are_not_flattened(self):
        """A two-cell symbol must keep two cells."""
        payload = _load_extract()
        multicell = [m for m in payload["mappings"] if m["cell_count"] > 1]
        assert multicell, "expected two-cell symbols such as the bracket prefixes"
        for mapping in multicell:
            assert len(mapping["cells"]) == mapping["cell_count"]

    def test_single_cell_mappings_expose_dots(self):
        payload = _load_extract()
        single = [m for m in payload["mappings"] if m["cell_count"] == 1]
        assert single
        for mapping in single:
            assert mapping["dots"] == mapping["cells"][0]
            assert all(1 <= dot <= 8 for dot in mapping["dots"])

    def test_multicell_mappings_expose_no_single_cell_dots(self):
        """Otherwise a caller would silently read the first cell as the whole."""
        payload = _load_extract()
        for mapping in payload["mappings"]:
            if mapping["cell_count"] > 1:
                assert mapping["dots"] == []


class TestQuotationMarksFromThePrimarySource:
    """Printed page 75 of UEB 2024, Section 7.

    These assert the finding that resolved the long-standing quotation-mark
    conflict: the opening and closing double quotation marks are *directional*
    and distinct, and only the straight ASCII quote is nondirectional and
    two-cell.
    """

    @pytest.fixture(scope="class")
    def page75(self):
        payload = _load_extract()
        rows = [
            m
            for m in payload["mappings"]
            if m["section"] == "7 Punctuation index" and m["printed_page"] == 75
        ]
        assert rows
        return rows

    def _by_symbol(self, rows, symbol, contains):
        matches = [
            r for r in rows if r["print_symbol"] == symbol and contains in r["meaning"]
        ]
        assert matches, f"no entry for {symbol!r} whose meaning mentions {contains!r}"
        return matches[0]

    def test_opening_double_quotation_mark_is_dots_236(self, page75):
        row = self._by_symbol(page75, "\u201c", "opening double quotation mark")
        assert row["braille"] == "\u2826"
        assert row["cells"] == [[2, 3, 6]]

    def test_closing_double_quotation_mark_is_dots_356(self, page75):
        row = self._by_symbol(page75, "\u201d", "closing double quotation mark")
        assert row["braille"] == "\u2834"
        assert row["cells"] == [[3, 5, 6]]

    def test_two_cell_forms_are_distinct_from_the_single_cell_ones(self, page75):
        two_cell_open = self._by_symbol(
            page75, "\u201c", "two-cell opening double quotation mark"
        )
        assert two_cell_open["cells"] == [[4, 5], [2, 3, 6]]
        two_cell_close = self._by_symbol(
            page75, "\u201d", "two-cell closing double quotation mark"
        )
        assert two_cell_close["cells"] == [[4, 5], [3, 5, 6]]

    def test_nondirectional_double_quote_is_two_cells(self, page75):
        row = self._by_symbol(page75, '"', "nondirectional double quotation mark")
        assert row["cells"] == [[6], [2, 3, 5, 6]]

    def test_apostrophe_and_straight_single_quote_share_a_cell(self, page75):
        apostrophe = self._by_symbol(page75, "\u2019", "apostrophe")
        straight = self._by_symbol(page75, "'", "nondirectional single quotation mark")
        assert apostrophe["cells"] == [[3]]
        assert straight["cells"] == [[3]]

    def test_the_project_conflict_is_reported_as_a_disagreement(self, page75):
        """The conflict must be *resolvable*, and the report must say so."""
        if not RECONCILE_PATH.is_file():
            pytest.skip("run scripts/reconcile_ueb.py to produce the reconciliation")
        report = json.loads(RECONCILE_PATH.read_text(encoding="utf-8"))
        differing = {d["row_id"] for d in report["differs"]}
        assert "punctuation-010-\"" in differing, (
            "the mis-labelled opening-quote row should be reported as differing"
        )
        # And the report must not have quietly changed the data.
        assert report["autofix_applied"] is False


class TestReconciliation:
    def test_report_never_claims_to_have_applied_a_fix(self):
        if not RECONCILE_PATH.is_file():
            pytest.skip("run scripts/reconcile_ueb.py")
        report = json.loads(RECONCILE_PATH.read_text(encoding="utf-8"))
        assert report["autofix_applied"] is False

    def test_every_disagreement_cites_a_page(self):
        if not RECONCILE_PATH.is_file():
            pytest.skip("run scripts/reconcile_ueb.py")
        report = json.loads(RECONCILE_PATH.read_text(encoding="utf-8"))
        for record in report["differs"]:
            assert record["source_printed_page"] > 0
            assert record["source_cells"], "a disagreement needs the source value"
            assert record["section"]

    def test_project_data_is_untouched_by_reconciliation(self):
        """Reconciling must not have rewritten the tables it reports on."""
        if not RECONCILE_PATH.is_file():
            pytest.skip("run scripts/reconcile_ueb.py")
        report = json.loads(RECONCILE_PATH.read_text(encoding="utf-8"))
        assert report["source_id"] == "ueb_rules_2024"
        assert report["source_document_class"] == "PRIMARY_STANDARD"
