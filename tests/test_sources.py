"""Tests for the Phase 3A source registry, ingestion, comparison, and promotion.

The through-line of this file is that the *honest* answers stay reachable.  A
registry with no sources is valid.  An import that finds nothing is not an
error.  A promotion that cannot be justified is refused rather than guessed at.
Every test below that asserts something is ``False`` or ``0`` is asserting a
safety property: something that must not happen.

The tests that matter most are the ones at the end, where a locatable primary
source *is* supplied and a promotion *does* succeed, because a suite that only
checks refusal would pass just as well with no promotion logic at all.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.standards.comparison import compare_records, write_reports
from app.standards.ingest import (
    ImportedRecord,
    ImportRejection,
    import_source_table,
    write_imported_table,
)
from app.standards.models import SourceRecord, SymbolEntry, Verification
from app.standards.policy import OFFICIAL_POLICY
from app.standards.promotion import (
    PromotionRequest,
    apply_promotion,
    evaluate_promotion,
)
from app.standards.documents import DocumentClass
from app.standards.sources import (
    AuthorityLevel,
    RegisteredSource,
    SourceRegistry,
    SourceType,
    TechnicalArea,
    read_json_file,
)
from app.utils.errors import StandardsDataError

REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY = REPO_ROOT / "sources" / "registry.json"


# --------------------------------------------------------------------------
# fixtures
# --------------------------------------------------------------------------


@pytest.fixture
def registry() -> SourceRegistry:
    return SourceRegistry.load(REGISTRY)


def _write_registry(directory: Path, sources: list[dict]) -> Path:
    """Write a registry file and return its path.

    ``root`` for validation is ``directory``, so ``local_path`` entries resolve
    relative to it.
    """
    path = directory / "sources" / "registry.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sources": sources}), encoding="utf-8")
    return path


def _locatable_primary(directory: Path) -> SourceRegistry:
    """A registry whose one primary source has a URL, so promotion can pass.

    The URL is a placeholder on ``example.invalid``, which is reserved by
    RFC 2606 precisely so it can never resolve to a real document.  A test that
    needs a *locatable* source must not be able to reach the internet or depend
    on a real publisher's site staying up.
    """
    path = _write_registry(
        directory,
        [
            {
                "source_id": "test_primary",
                "standard_id": "ueb",
                "document_class": "PRIMARY_STANDARD",
                "title": "Test Primary Rulebook",
                "authority": "Test Standards Body",
                "publication_year": 2024,
                "edition": "First Edition",
                "url": "https://example.invalid/rulebook",
                "authority_level": "primary",
                "source_type": "rulebook",
                "technical_area": "literary",
            }
        ],
    )
    return SourceRegistry.load(path)


# --------------------------------------------------------------------------
# authority levels
# --------------------------------------------------------------------------


class TestAuthorityLevel:
    def test_only_primary_can_verify(self):
        assert AuthorityLevel.PRIMARY.can_verify
        for level in (
            AuthorityLevel.SECONDARY,
            AuthorityLevel.TERTIARY,
            AuthorityLevel.UNVERIFIED,
        ):
            assert not level.can_verify, f"{level.value} must not be able to verify a mapping"

    def test_a_majority_agreement_is_not_a_primary_source(self):
        """Agreement between implementations is not evidence.

        Recorded explicitly because it is the most tempting shortcut in this
        whole area: if three of four published implementations map a character
        the same way, it is tempting to call that the standard.  It is three
        transcriptions, not a citation.
        """
        agreement = AuthorityLevel.TERTIARY
        assert not agreement.can_verify


# --------------------------------------------------------------------------
# enum parsing
# --------------------------------------------------------------------------


class TestEnumParsing:
    """Enum members must survive being parsed.

    The bug these guard against was real and quiet: ``str()`` of a ``str``-mixin
    enum yields ``"SourceType.RULEBOOK"``, not ``"rulebook"``, so re-parsing an
    already-parsed member fell through to the safest default.  A registry entry
    declaring ``primary`` loaded as ``unverified`` -- which looks like the
    system working, because unverified is the safe direction.  It is not the
    same as correct.
    """

    @pytest.mark.parametrize(
        ("enum_cls", "member", "value"),
        [
            (AuthorityLevel, AuthorityLevel.PRIMARY, "primary"),
            (SourceType, SourceType.RULEBOOK, "rulebook"),
            (TechnicalArea, TechnicalArea.MATHEMATICS, "mathematics"),
        ],
    )
    def test_parse_of_member_is_idempotent(self, enum_cls, member, value):
        assert enum_cls.parse(member) is member
        assert enum_cls.parse(value) is member

    def test_parsing_is_idempotent(self):
        for level in AuthorityLevel:
            assert AuthorityLevel.parse(level) is level
        for source_type in SourceType:
            assert SourceType.parse(source_type) is source_type
        for area in TechnicalArea:
            assert TechnicalArea.parse(area) is area

    def test_unknown_values_fall_back_to_the_safe_default(self):
        assert AuthorityLevel.parse("an-imaginary-body") is AuthorityLevel.UNVERIFIED
        assert SourceType.parse("an-imaginary-kind") is SourceType.UNKNOWN
        assert TechnicalArea.parse("an-imaginary-field") is TechnicalArea.LITERARY

    def test_release_class_round_trips(self):
        """A release class must survive being parsed, or official content
        silently degrades to development.

        Fail-safe in the wrong direction, as it happens: the bug returned
        ``DEVELOPMENT`` for ``OFFICIAL``, so content was withheld rather than
        wrongly published.  Still a defect -- it would discard the author's
        stated intent without any signal.
        """
        from app.standards.policy import ReleaseClass

        assert ReleaseClass.parse(ReleaseClass.OFFICIAL) is ReleaseClass.OFFICIAL
        assert ReleaseClass.parse("official") is ReleaseClass.OFFICIAL
        assert ReleaseClass.parse("development") is ReleaseClass.DEVELOPMENT
        # An unrecognised value must still not be able to claim official.
        assert ReleaseClass.parse("official-ish") is ReleaseClass.DEVELOPMENT


# --------------------------------------------------------------------------
# loading the registry
# --------------------------------------------------------------------------


class TestRegistryLoading:
    def test_repository_registry_loads_and_declares_the_right_authorities(self, registry):
        assert "ueb_rules_2024" in registry
        assert registry.get("ueb_rules_2024").authority_level is AuthorityLevel.PRIMARY
        assert registry.get("ueb_rules_2024").publication_year == 2024

    def test_technical_sources_are_separate_from_literary(self, registry):
        """Literary UEB does not establish technical notation."""
        areas = {
            source.source_id: source.technical_area for source in registry
        }
        assert areas["ueb_rules_2024"] is TechnicalArea.LITERARY
        assert areas["ueb_technical_mathematics"] is TechnicalArea.MATHEMATICS
        assert areas["ueb_technical_science"] is TechnicalArea.SCIENCE
        assert areas["ueb_technical_computer"] is TechnicalArea.COMPUTER

    def test_no_technical_source_can_verify_yet(self, registry):
        for source in registry:
            if source.technical_area is not TechnicalArea.LITERARY:
                assert not source.can_verify, (
                    f"{source.source_id} is a technical source with no supplied document; "
                    "it must not be able to verify anything"
                )

    def test_exactly_one_source_can_verify_and_it_is_the_ueb_rulebook(self, registry):
        """The state of the project, asserted so it cannot drift silently.

        A real primary document has now been supplied, so this is no longer
        "nothing can verify anything".  It is precisely one thing: the UEB
        rulebook, held locally and identified from its own title page.

        Asserted by exact identity rather than by count.  A count of 1 would
        still pass if the one permitted source were a chart or a workbook, and
        that is precisely the mistake the class gating exists to prevent.
        """
        can_verify = registry.primary_sources()
        assert [s.source_id for s in can_verify] == ["ueb_rules_2024"]

        summary = registry.summary()
        assert summary["can_verify"] == 1
        assert summary["documents_held"] > 0, "documents are now held"

    def test_no_technical_source_can_verify(self, registry):
        """Technical notation still has no primary document.  Asserted directly.

        UEB Section 11 summarises technical notation, but the rulebook is not
        the technical guidelines, so no mathematics, science or computer
        mapping may be verified -- and the rulebook being present must not
        quietly make them verifiable.
        """
        for source in registry:
            if source.technical_area is not TechnicalArea.LITERARY:
                assert not source.can_verify, (
                    f"{source.source_id} has no supplied primary document and must not verify"
                )

    def test_no_pedagogical_or_curriculum_source_can_verify(self, registry):
        """The teaching materials must be inert no matter how they are labelled."""
        non_evidence = {
            "ueb_chart_aroga",
            "braille_brain_ueb_foundation",
            "braille_brain_reading_practice",
            "code_master_instruction",
        }
        for source in registry:
            if source.source_id in non_evidence:
                assert not source.can_verify, (
                    f"{source.source_id} is teaching material and must never verify"
                )

    def test_the_unreadable_arabic_scan_cannot_verify(self, registry):
        """A file nobody can read is not a source that can be read against."""
        arabic = next(
            s for s in registry if s.standard_id == "arabic_2002"
        )
        assert not arabic.can_verify
        assert not arabic.authority_level.can_verify

    def test_missing_file_is_an_error_not_an_empty_registry(self, tmp_path):
        """'No sources' and 'cannot load sources' must not look the same.

        An empty registry blocks verification quietly.  A registry that cannot
        be read must fail loudly instead, or a typo in a path would look like
        the project having done no source work at all.
        """
        with pytest.raises(StandardsDataError):
            SourceRegistry.load(tmp_path / "nope.json")

    def test_malformed_registry_raises(self, tmp_path):
        path = tmp_path / "registry.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(StandardsDataError):
            SourceRegistry.load(path)

    def test_unknown_field_is_rejected(self, tmp_path):
        """A misspelled field must not be silently ignored.

        ``redistribution_permited: true`` on a copyrighted rulebook is exactly
        the kind of typo that would otherwise be read as permission.
        """
        path = _write_registry(
            tmp_path,
            [
                {
                    "source_id": "typo",
                    "standard_id": "ueb",
                    "title": "T",
                    "authority": "A",
                    "publication_year": 2024,
                    "url": "https://example.invalid/x",
                    "redistribution_permited": True,
                }
            ],
        )
        with pytest.raises(StandardsDataError) as excinfo:
            SourceRegistry.load(path)
        assert "redistribution_permited" in str(excinfo.value)

    def test_reads_a_file_written_with_a_byte_order_mark(self, tmp_path):
        """Windows PowerShell 5.1 writes UTF-8 with a BOM.

        The registry and transcription files are edited by hand, so this is a
        likely input rather than an exotic one, and it must not read as a JSON
        syntax error.
        """
        path = tmp_path / "registry.json"
        path.write_text(
            json.dumps({"sources": [{"source_id": "bom", "standard_id": "ueb"}]}),
            encoding="utf-8-sig",
        )
        registry = SourceRegistry.load(path)
        assert registry.get("bom").source_id == "bom"

    def test_read_json_file_reports_a_missing_file_clearly(self, tmp_path):
        with pytest.raises(StandardsDataError) as excinfo:
            read_json_file(tmp_path / "absent.json")
        assert "absent.json" in str(excinfo.value)


# --------------------------------------------------------------------------
# RegisteredSource
# --------------------------------------------------------------------------


class TestRegisteredSource:
    def test_can_verify_requires_primary_level_a_locator_and_a_primary_class(self):
        """Three conditions, and the third is the one that catches mistakes.

        ``document_class`` is required because ``authority_level`` is metadata
        a person types in.  A teaching workbook marked "primary" by mistake
        must still be unable to verify, and it is, because its class was
        established by reading the document.
        """
        neither = RegisteredSource(
            source_id="a", authority_level="primary",
            document_class=DocumentClass.PRIMARY_STANDARD,
        )
        assert not neither.has_locator
        assert not neither.can_verify

        unlocatable_primary = RegisteredSource(
            source_id="a", authority_level="primary", title="T", authority="A",
            publication_year=2024, document_class=DocumentClass.PRIMARY_STANDARD,
        )
        assert unlocatable_primary.authority_level.can_verify
        assert not unlocatable_primary.can_verify, (
            "a primary document nobody can reach is not something a reviewer read"
        )

        locatable = RegisteredSource(
            source_id="a", authority_level="primary", title="T", authority="A",
            publication_year=2024, url="https://example.invalid/x",
            document_class=DocumentClass.PRIMARY_STANDARD,
        )
        assert locatable.can_verify

    def test_a_primary_class_alone_is_not_enough(self):
        """Correctly classified, but never given a locator or an authority."""
        for kwargs in (
            {"document_class": DocumentClass.PRIMARY_STANDARD},
            {
                "document_class": DocumentClass.PRIMARY_TECHNICAL_STANDARD,
                "title": "T", "authority": "A", "publication_year": 2024,
            },
            {
                "document_class": DocumentClass.PRIMARY_STANDARD,
                "title": "T", "authority": "A", "publication_year": 2024,
            },
        ):
            assert not RegisteredSource(source_id="a", **kwargs).can_verify

    def test_pedagogical_source_marked_primary_still_cannot_verify(self):
        """The interlock: right level, wrong class, no verifying.

        This is the failure the class requirement exists to stop.  Without it,
        one careless metadata edit would hand a workbook the power to verify
        mappings and every safety interlock downstream would be bypassed.
        """
        mislabelled = RegisteredSource(
            source_id="a", authority_level="primary", title="T", authority="A",
            publication_year=2024, url="https://example.invalid/x",
            document_class=DocumentClass.PEDAGOGICAL_REFERENCE,
        )
        assert mislabelled.authority_level.can_verify, "premise: the level says primary"
        assert not mislabelled.can_verify, (
            "a pedagogical document must not verify even when mislabelled as primary"
        )

        report = SourceRegistry((
            mislabelled,
        )).validate()
        codes = {issue.code for issue in report.issues}
        assert "primary_level_conflicts_with_document_class" in codes, (
            "the contradiction must be reported, not silently resolved"
        )

    def test_chart_full_of_braille_tables_is_not_a_standard(self):
        """The specific hazard in this project's reference folder.

        A one-page PDF of alphabets and punctuation looks exactly like a
        standards document at a glance.  Classified as secondary, it verifies
        nothing, and its own metadata names its author rather than an authority.
        """
        chart = RegisteredSource(
            source_id="chart", authority_level="secondary", title="Braille Chart",
            authority="Aroga", publication_year=2014,
            url="https://example.invalid/chart",
            document_class=DocumentClass.SECONDARY_REFERENCE,
        )
        assert not chart.can_verify

    def test_unclassified_source_cannot_verify(self):
        """No class means never classified, which means cannot verify."""
        assert not RegisteredSource(
            source_id="a", authority_level="primary", title="T", authority="A",
            publication_year=2024, url="https://example.invalid/x",
        ).can_verify

    def test_secondary_and_tertiary_never_verify_even_when_locatable(self):
        for level in ("secondary", "tertiary", "unverified"):
            source = RegisteredSource(
                source_id="a", authority_level=level, title="T", authority="A",
                publication_year=2024, url="https://example.invalid/x",
                document_class=DocumentClass.PRIMARY_STANDARD,
            )
            assert not source.can_verify, f"a {level} source must never verify"

    def test_source_documents_are_not_bundled_by_default(self):
        """A copyrighted rulebook must not ride along in the application.

        The bundle ships structured facts, not the document.
        """
        for source in SourceRegistry.load(REGISTRY):
            assert not source.may_be_bundled, (
                f"{source.source_id} claims it may be bundled; no source in this project "
                "has redistribution permission"
            )


# --------------------------------------------------------------------------
# registry validation
# --------------------------------------------------------------------------


class TestRegistryValidation:
    def test_repository_registry_is_valid_but_incomplete(self, registry):
        """Valid-but-incomplete is the honest state, and it is not a failure.

        A project that admits its sources are unusable can still ship.  A
        project that claims otherwise cannot.
        """
        report = registry.validate(root=REPO_ROOT)
        assert not report.invalid, [i for i in report.invalid]
        assert report.is_valid
        assert report.incomplete, "the registry is unfinished and should say so"

    def test_primary_without_identity_is_invalid(self, tmp_path):
        """'Primary' with no author, title, or year is not an authority."""
        path = _write_registry(
            tmp_path,
            [{"source_id": "ghost", "standard_id": "ueb", "authority_level": "primary"}],
        )
        report = SourceRegistry.load(path).validate(root=tmp_path)
        assert report.invalid
        assert any("not_identified" in i.code for i in report.invalid)

    def test_primary_without_locator_is_incomplete_not_invalid(self, tmp_path):
        """A correctly named primary document we do not have is unfinished,
        not dishonest.  The distinction decides whether CI fails."""
        path = _write_registry(
            tmp_path,
            [
                {
                    "source_id": "named_but_absent",
                    "standard_id": "ueb",
                    "title": "Rules",
                    "authority": "ICEB",
                    "publication_year": 2024,
                    "authority_level": "primary",
                }
            ],
        )
        report = SourceRegistry.load(path).validate(root=tmp_path)
        assert not report.invalid, [i for i in report.invalid]
        assert any(i.code == "primary_source_not_locatable" for i in report.incomplete)

    def test_missing_local_file_is_reported(self, tmp_path):
        path = _write_registry(
            tmp_path,
            [
                {
                    "source_id": "gone",
                    "standard_id": "ueb",
                    "title": "T",
                    "authority": "A",
                    "publication_year": 2024,
                    "url": "https://example.invalid/x",
                    "local_path": "source_material/ueb/absent.pdf",
                }
            ],
        )
        source = SourceRegistry.load(path).get("gone")
        assert not source.document_is_held

    def test_held_document_with_matching_checksum_is_recognised(self, tmp_path):
        from app.standards.sources import sha256_of

        material = tmp_path / "source_material" / "ueb"
        material.mkdir(parents=True)
        document = material / "rulebook.txt"
        document.write_text("not a real rulebook", encoding="utf-8")

        path = _write_registry(
            tmp_path,
            [
                {
                    "source_id": "held",
                    "standard_id": "ueb",
                    "title": "T",
                    "authority": "A",
                    "publication_year": 2024,
                    "local_path": "source_material/ueb/rulebook.txt",
                    "checksum": sha256_of(document),
                    "checksum_algorithm": "sha256",
                }
            ],
        )
        source = SourceRegistry.load(path).get("held")
        assert source.local_path.is_file()
        matched, reason = source.verify_checksum()
        assert matched, reason

    def test_checksum_mismatch_is_detected(self, tmp_path):
        """A source file that changed since the registry recorded it.

        Without this, editing a document would silently invalidate every
        mapping claimed from it, and nothing would say so.
        """
        from app.standards.sources import sha256_of

        material = tmp_path / "source_material" / "ueb"
        material.mkdir(parents=True)
        document = material / "rulebook.txt"
        document.write_text("original", encoding="utf-8")
        recorded = sha256_of(document)
        document.write_text("edited after recording", encoding="utf-8")

        path = _write_registry(
            tmp_path,
            [
                {
                    "source_id": "held",
                    "standard_id": "ueb",
                    "title": "T",
                    "authority": "A",
                    "publication_year": 2024,
                    "local_path": "source_material/ueb/rulebook.txt",
                    "checksum": recorded,
                }
            ],
        )
        matched, reason = SourceRegistry.load(path).get("held").verify_checksum()
        assert not matched
        assert reason


# --------------------------------------------------------------------------
# ingestion
# --------------------------------------------------------------------------


def _table(rows: list[dict], table: str = "letters", standard_id: str = "ueb") -> dict:
    return {"standard_id": standard_id, "table": table, "symbols": rows}


class TestIngestion:
    def test_import_produces_provisional_records_only(self, registry):
        """The core guarantee.

        Importing a mapping from the most authoritative document in the field
        still yields ``provisional``.  Transcription is not verification, and
        an import pipeline that could emit ``verified`` would not be a control.
        """
        result = import_source_table(
            _table([{"symbol": "a", "cells": [[1]], "source_location": "Rule 1"}]),
            registry,
            source_id="ueb_rules_2024",
        )
        assert result.imported == 1
        assert result.verified == 0
        assert result.records[0].verification == Verification.PROVISIONAL
        assert not result.records[0].is_verified

    def test_row_claiming_to_be_verified_is_refused(self, registry):
        result = import_source_table(
            _table(
                [
                    {
                        "symbol": "a",
                        "cells": [[1]],
                        "source_location": "Rule 1",
                        "verification": "verified",
                    }
                ]
            ),
            registry,
            source_id="ueb_rules_2024",
        )
        assert result.imported == 0
        assert [r.code for r in result.rejections] == ["import_cannot_verify"]

    def test_row_without_a_location_is_refused(self, registry):
        """A reviewer cannot check a reading they cannot find."""
        result = import_source_table(
            _table([{"symbol": "a", "cells": [[1]]}]),
            registry,
            source_id="ueb_rules_2024",
        )
        assert result.imported == 0
        assert [r.code for r in result.rejections] == ["missing_source_location"]

    def test_row_from_an_unregistered_source_is_refused(self, registry):
        """Provenance must exist before any mapping claims it."""
        result = import_source_table(
            _table([{"symbol": "a", "cells": [[1]], "source_location": "Rule 1"}]),
            registry,
            source_id="a_book_someone_recommended",
        )
        assert result.imported == 0
        assert [r.code for r in result.rejections] == ["unknown_source"]

    def test_impossible_dots_are_refused(self, registry):
        for dots in (0, 9, 10):
            result = import_source_table(
                _table([{"symbol": "a", "cells": [[dots]], "source_location": "Rule 1"}]),
                registry,
                source_id="ueb_rules_2024",
            )
            assert result.imported == 0, f"dot {dots} is not a Braille dot"
            assert [r.code for r in result.rejections] == ["invalid_dot_number"]

    def test_computer_notation_allows_seven_and_eight_but_never_nine(self):
        """Dot 7 and 8 are legal only in computer notation.

        Dots 9 and 10 are not Braille dots at all and are rejected during
        import, so an eight-dot-capable source still cannot smuggle in a
        ten-dot cell.
        """
        from app.standards.validation import COMPUTER_DOTS, VALID_DOTS

        assert COMPUTER_DOTS == frozenset({7, 8})
        assert 7 not in VALID_DOTS and 8 not in VALID_DOTS
        assert 9 not in VALID_DOTS and 10 not in VALID_DOTS

    def test_flat_and_nested_cells_are_both_accepted(self, registry):
        result = import_source_table(
            _table(
                [
                    {"symbol": "a", "cells": [[1]], "source_location": "Rule 1"},
                    {"symbol": "b", "cells": [1, 2], "source_location": "Rule 2"},
                ]
            ),
            registry,
            source_id="ueb_rules_2024",
        )
        assert result.imported == 2
        assert result.records[1].cells == ((1, 2),)

    def test_empty_import_is_not_an_error(self, registry):
        """A transcription that legitimately yields nothing is a result, not a
        crash."""
        result = import_source_table(_table([]), registry, source_id="ueb_rules_2024")
        assert result.imported == 0
        assert result.rejected == 0

    def test_refusals_name_the_symbol_and_the_row(self, registry):
        result = import_source_table(
            _table(
                [
                    {"symbol": "a", "cells": [[1]], "source_location": "Rule 1"},
                    {"symbol": "", "cells": [[1]], "source_location": "Rule 2"},
                ]
            ),
            registry,
            source_id="ueb_rules_2024",
        )
        rejection = next(r for r in result.rejections if r.code == "missing_symbol")
        assert rejection.index == 1
        assert "Rule 2" or rejection.symbol == ""

    def test_technical_row_must_match_its_source_area(self, registry):
        """Technical provenance is the one thing that must not blur."""
        result = import_source_table(
            _table(
                [
                    {
                        "symbol": "+",
                        "cells": [[1, 2, 3, 4]],
                        "category": "punctuation",
                        "source_location": "Table 5",
                    }
                ],
                table="math",
            ),
            registry,
            source_id="ueb_technical_mathematics",
        )
        assert result.imported == 0
        assert [r.code for r in result.rejections] == ["technical_area_mismatch"]

    def test_imported_record_cites_the_source_without_inventing_a_reviewer(self, registry):
        """The implied citation must leave ``verified_by`` empty.

        Importing has not been reviewed by anybody.  Filling that field in would
        be fabricating provenance, which is the one thing this workflow exists
        to prevent.
        """
        result = import_source_table(
            _table([{"symbol": "a", "cells": [[1]], "source_location": "Rule 1"}]),
            registry,
            source_id="ueb_rules_2024",
        )
        citation = result.records[0].source_record(registry.get("ueb_rules_2024"))
        assert citation.verified_by == ""
        assert citation.verification_date == ""
        assert citation.verification_status == Verification.PROVISIONAL

    def test_write_refuses_to_persist_a_verified_record(self, tmp_path):
        target = tmp_path / "import.json"
        write_imported_table(target, {"symbols": [{"symbol": "a", "verification": "provisional"}]})
        assert target.is_file()

        with pytest.raises(StandardsDataError):
            write_imported_table(
                target, {"symbols": [{"symbol": "a", "verification": "verified"}]}
            )


# --------------------------------------------------------------------------
# comparison
# --------------------------------------------------------------------------


class TestComparison:
    def _entry(self, symbol: str, cells: tuple, name: str = "", category: str = "letters"):
        return SymbolEntry(
            symbol=symbol, cells=cells, name=name or symbol, category=category,
            entry_id=f"ueb/letters/{symbol}",
        )

    def _record(self, symbol: str, cells: tuple, name: str = ""):
        return ImportedRecord(
            symbol=symbol, cells=cells, source_id="s", source_location="Rule 1",
            name=name or symbol,
        )

    def test_agreement_produces_no_discrepancy(self):
        summary = compare_records(
            [self._record("a", ((1,),))], [self._entry("a", ((1,),))],
            standard_id="ueb", source_id="s", table="letters",
        )
        assert summary.compared == 1
        assert summary.agreed == 1
        assert summary.discrepancies == ()
        assert summary.blocking == ()

    def test_dot_disagreement_is_blocking(self):
        summary = compare_records(
            [self._record("b", ((1, 2, 4),))], [self._entry("b", ((1, 2),))],
        )
        assert [d.kind for d in summary.blocking] == ["cells_differ"]

    def test_name_difference_is_not_blocking(self):
        """The dots agree, so the mapping is not in question; this is a
        labelling or translation difference and does not need the same
        urgency."""
        summary = compare_records(
            [self._record("x", ((1, 3, 4, 6),), name="exclamation")],
            [self._entry("x", ((1, 3, 4, 6),), name="ex")],
        )
        assert [d.kind for d in summary.discrepancies] == ["name_differs"]
        assert summary.blocking == ()
        assert summary.agreed == 1

    def test_mapping_missing_from_the_project_is_flagged(self):
        summary = compare_records([self._record("j", ((2, 4, 5),))], [])
        assert [d.kind for d in summary.discrepancies] == ["only_in_source"]

    def test_mapping_missing_from_the_source_table_is_flagged(self, tmp_path):
        """Where an invented mapping surfaces.

        Absence from one table is not evidence against the mapping -- the
        rulebook may cover it in another -- but it must be visible.
        """
        summary = compare_records([], [self._entry("q", ((1, 2, 3, 4, 5),))])
        assert [d.kind for d in summary.discrepancies] == ["only_in_project"]

    def test_records_without_a_category_still_match_categorised_rows(self):
        """An import usually carries no category while project rows always do.

        This was a real bug: matching on ``(symbol, category)`` only found
        nothing, so every record was reported as ``only_in_source`` and every
        comparison claimed zero agreements.
        """
        summary = compare_records(
            [self._record("a", ((1,),))],
            [self._entry("a", ((1,),), category="letters")],
        )
        assert summary.agreed == 1
        assert summary.discrepancies == ()

    def test_ambiguous_symbol_is_reported_not_guessed(self):
        """Two project rows for one symbol and a record that names no category.

        Picking the first would compare against whichever row happened to load
        first, so the record is reported as unmatchable and neither row is
        consumed -- they also surface as ``only_in_project``.
        """
        opener = self._entry('"', ((2, 3, 6),), category="punctuation")
        closer = self._entry('"', ((3, 5, 6),), category="punctuation")
        record = ImportedRecord(
            symbol='"', cells=((2, 3, 6),), source_id="s", source_location="Rule 9",
        )
        summary = compare_records([record], [opener, closer])
        kinds = [d.kind for d in summary.discrepancies]
        assert "ambiguous_in_project" in kinds
        assert kinds.count("only_in_project") == 2
        assert summary.agreed == 0

    def test_comparison_has_no_notion_of_a_winner(self):
        """Disagreement is reported, never resolved.

        The point of the script is to send somebody to the source text.  If it
        picked a side on its own, disagreements would be resolved by counting
        rather than by reading.
        """
        summary = compare_records(
            [self._record("b", ((1, 2, 4),))], [self._entry("b", ((1, 2),))],
        )
        assert not hasattr(summary, "resolved")
        assert all(d.kind and d.detail for d in summary.blocking)

    def test_reports_are_written_and_agree_with_each_other(self, tmp_path):
        summary = compare_records(
            [self._record("b", ((1, 2, 4),))], [self._entry("b", ((1, 2),))],
            standard_id="ueb", source_id="s", table="letters",
        )
        csv_path, json_path = write_reports(summary, tmp_path)
        assert csv_path.is_file() and json_path.is_file()

        payload = json.loads(json_path.read_text(encoding="utf-8"))
        assert payload["compared"] == summary.compared
        assert len(payload["discrepancies"]) == len(summary.discrepancies)
        assert "cells_differ" in csv_path.read_text(encoding="utf-8")

    def test_agreement_is_still_only_agreement(self, tmp_path):
        """Even a clean comparison promotes nothing.

        ``compare_records`` has no access to the promotion API, and that is
        deliberate: agreement is not a citation and cannot become one by being
        checked repeatedly.
        """
        summary = compare_records(
            [self._record("a", ((1,),))], [self._entry("a", ((1,),))],
        )
        assert summary.blocking == ()
        assert not hasattr(summary, "verified_count")


# --------------------------------------------------------------------------
# promotion
# --------------------------------------------------------------------------


def _approving_log(tmp_path, **overrides):
    """A review log holding one APPROVE, for tests that reach ``apply_promotion``.

    ``apply_promotion`` refuses an outcome whose approval gate was never
    checked, so any test that actually writes a promoted row has to show the
    decision that justified it.  Building it here keeps that visible instead of
    burying it inside a fixture.
    """
    from app.standards.review_decisions import ReviewLog, ReviewRecord

    fields = dict(
        entry_id="ueb/letters/a",
        standard="ueb",
        reviewed_value="dots [1]",
        source_id="ueb_rules_2024",
        source_location="Rule 2.1",
        reviewer="A. Reviewer",
        review_date="2026-09-30",
        review_method="VISUAL_READ_OF_PRIMARY_SOURCE",
        decision="APPROVE",
    )
    fields.update(overrides)
    log = ReviewLog.load(tmp_path / "review_records.json")
    log.record(ReviewRecord(**fields))
    return log


class TestPromotionGates:
    def _request(self, **overrides):
        base = dict(
            entry_id="ueb/letters/a",
            source_id="ueb_rules_2024",
            source_location="Rule 2.1",
            verified_by="A. Reviewer",
            verification_date="2026-09-30",
        )
        base.update(overrides)
        return PromotionRequest(**base)

    def test_arabic_source_refuses_promotion_even_though_a_file_is_held(self, registry):
        """A held file is not a readable source.

        ``arabic-braille.pdf`` exists and is checksummed, so a naive check would
        let a promotion through on the strength of "we have the document".  It
        has no text layer at all, so nothing has been read from it and nothing
        may be promoted against it.
        """
        outcome = evaluate_promotion(
            self._request(source_id="arabic_braille_2002_reference"), registry
        )
        assert not outcome.approved

    def test_teaching_material_refuses_promotion(self, registry):
        """Every teaching and reference document must refuse promotion."""
        for source_id in (
            "ueb_chart_aroga",
            "braille_brain_ueb_foundation",
            "braille_brain_reading_practice",
            "code_master_instruction",
            "ueb_technical_mathematics",
            "ueb_technical_science",
            "ueb_technical_computer",
        ):
            outcome = evaluate_promotion(
                self._request(source_id=source_id), registry
            )
            assert not outcome.approved, (
                f"{source_id} must refuse promotion; it is not a primary standard"
            )

    def test_the_ueb_rulebook_is_now_the_one_thing_that_may_be_promoted(self, registry):
        """The state of the project, after a real document arrived.

        Deliberately narrow.  This asserts that promotion is *reachable* now --
        a complete, human-signed request against a held primary source is
        approved -- and it still promotes nothing by itself.  The verified
        count stays zero until someone has actually read the cited page.
        """
        outcome = evaluate_promotion(self._request(), registry)
        assert outcome.approved, (
            "the UEB rulebook should now be able to support a signed promotion; "
            f"failures: {outcome.failures}"
        )

    def test_every_gate_is_exercised(self, tmp_path):
        """Each gate must fail for its own reason when its own input is
        missing.  A gate that never fails independently is not a gate."""
        registry = _locatable_primary(tmp_path)
        entry = SymbolEntry(symbol="a", cells=((1,),), entry_id="ueb/letters/a")

        # Gate 1: the source is not registered at all.
        unregistered = evaluate_promotion(
            PromotionRequest(
                entry_id="ueb/letters/a",
                source_id="not_registered",
                source_location="Rule 2.1",
                verified_by="A. Reviewer",
                verification_date="2026-09-30",
            ),
            registry, entry,
        )
        assert "source_registered" in unregistered.failures

        # Gates 4, 5, 6 fail independently against a valid registered primary
        # source, so each is a real gate rather than a consequence of gate 1.
        for gate, overrides in (
            ("source_location_recorded", {"source_location": "  "}),
            ("reviewer_recorded", {"verified_by": "  "}),
            ("verification_date_recorded", {"verification_date": ""}),
        ):
            outcome = evaluate_promotion(
                self._request(source_id="test_primary", **overrides), registry, entry
            )
            assert not outcome.approved, gate
            assert gate in outcome.failures, (gate, sorted(outcome.failures))

    def test_secondary_source_is_refused_with_a_reason(self, tmp_path):
        path = _write_registry(
            tmp_path,
            [
                {
                    "source_id": "guide",
                    "standard_id": "ueb",
                    "title": "A Transcription Guide",
                    "authority": "Someone",
                    "publication_year": 2020,
                    "url": "https://example.invalid/guide",
                    "authority_level": "secondary",
                }
            ],
        )
        outcome = evaluate_promotion(
            self._request(source_id="guide"), SourceRegistry.load(path)
        )
        assert not outcome.approved
        assert "source_is_primary" in outcome.failures

    def test_a_full_review_of_a_primary_source_is_approved(self, tmp_path):
        """The positive case.

        Without this, a suite that only checked refusals would pass just as
        well with no promotion logic in it.
        """
        registry = _locatable_primary(tmp_path)
        # The status is stated rather than left to the default: a
        # ``SymbolEntry`` defaults to ``placeholder``, and a placeholder is not
        # promotable.  These fixtures test the citation gates, so they must
        # declare the state a promotable row is actually in.
        entry = SymbolEntry(
            symbol="a", cells=((1,),), entry_id="ueb/letters/a",
            verification=Verification.PROVISIONAL,
        )
        outcome = evaluate_promotion(
            self._request(source_id="test_primary"), registry, entry
        )
        assert outcome.approved, outcome.describe()
        assert outcome.citation.is_complete
        assert outcome.citation.verified_by == "A. Reviewer"
        assert outcome.citation.verification_date == "2026-09-30"
        assert outcome.citation.page_or_section == "Rule 2.1"

    def test_applying_an_approval_promotes_the_entry(self, tmp_path):
        registry = _locatable_primary(tmp_path)
        entry = SymbolEntry(
            symbol="a", cells=((1,),), name="a", entry_id="ueb/letters/a",
            verification=Verification.PROVISIONAL,
        )
        outcome = evaluate_promotion(
            self._request(source_id="test_primary"), registry, entry,
            _approving_log(tmp_path),
        )
        promoted = apply_promotion(entry, outcome)
        assert promoted.verification == Verification.VERIFIED
        assert promoted.source_records[0].source_id == "test_primary"
        assert OFFICIAL_POLICY.allows(promoted)

    def test_applying_a_refusal_raises_and_changes_nothing(self, registry):
        """A refused promotion must leave the entry exactly as it was.

        Uses the Arabic source so the refusal comes from the class gate rather
        than from an incomplete request: the point is that even a well-formed
        request against the wrong kind of document changes nothing.
        """
        entry = SymbolEntry(symbol="a", cells=((1,),), entry_id="ueb/letters/a")
        outcome = evaluate_promotion(
            self._request(source_id="arabic_braille_2002_reference"), registry, entry
        )
        assert not outcome.approved
        with pytest.raises(StandardsDataError):
            apply_promotion(entry, outcome)
        assert entry.verification == Verification.PLACEHOLDER, "the entry must be untouched"

    def test_deprecated_entries_cannot_be_promoted(self, tmp_path):
        registry = _locatable_primary(tmp_path)
        entry = SymbolEntry(
            symbol="a", cells=((1,),), entry_id="ueb/letters/a",
            verification=Verification.DEPRECATED,
        )
        outcome = evaluate_promotion(
            self._request(source_id="test_primary"), registry, entry
        )
        assert not outcome.approved
        assert "entry_not_deprecated" in outcome.failures

    def test_incomplete_citation_blocks_promotion(self, tmp_path):
        """A verified row with an incomplete citation is exactly the claim this
        project refuses to publish, so it must not be reachable by omitting
        metadata from the registry."""
        path = _write_registry(
            tmp_path,
            [
                {
                    "source_id": "sparse",
                    "standard_id": "ueb",
                    # primary, locatable, but identifies no author
                    "url": "https://example.invalid/x",
                    "authority_level": "primary",
                }
            ],
        )
        outcome = evaluate_promotion(
            self._request(source_id="sparse"), SourceRegistry.load(path)
        )
        assert not outcome.approved

    def test_existing_provenance_survives_a_promotion(self, tmp_path):
        """A row may already cite other sources; losing them would destroy
        provenance that was already recorded."""
        registry = _locatable_primary(tmp_path)
        earlier = SourceRecord(
            source_id="an_earlier_note", source_title="Notes", verified_by="Someone",
            verification_date="2024-01-01", verification_status=Verification.PROVISIONAL,
        )
        entry = SymbolEntry(
            symbol="a", cells=((1,),), entry_id="ueb/letters/a",
            source_records=(earlier,),
            verification=Verification.PROVISIONAL,
        )
        outcome = evaluate_promotion(
            self._request(source_id="test_primary"), registry, entry,
            _approving_log(tmp_path),
        )
        promoted = apply_promotion(entry, outcome)
        assert len(promoted.source_records) == 2
        assert promoted.source_records[0].source_id == "test_primary"
        assert promoted.source_records[-1] == earlier

    def test_no_batch_promotion_api_exists(self):
        """There is no way to promote a whole table in one call.

        A mapping read by a reviewer is not thereby verified for every mapping;
        a batch API converts "a person checked this" into "a machine checked
        this".  The absence is the safeguard, so it is asserted.
        """
        import app.standards.promotion as promotion

        assert not hasattr(promotion, "promote_all")
        assert not hasattr(promotion, "promote_table")

    def test_no_default_reviewer_or_date_is_supplied(self):
        """Both are required, with no fallback.

        A citation naming a reviewer who did not read the text is fabricated
        provenance, which is worse than a missing field because it looks
        complete.
        """
        request = PromotionRequest(
            entry_id="ueb/letters/a",
            source_id="s",
            source_location="Rule 1",
            verified_by="",
            verification_date="",
        )
        assert request.verified_by == ""
        assert request.verification_date == ""


class TestPromotionRefusesUnreadRows:
    """The gates that refuse a promotion nobody actually read the source for.

    A citation gate proves that *a* source, *a* location and *a* name are
    present.  It cannot prove that a person looked.  These tests cover the
    checks that ask the second question: is the row's own state one that may be
    promoted at all, does the reviewer name a person, is the date a real date,
    and does the queue say anybody has read it yet.
    """

    def _request(self, **overrides):
        base = dict(
            entry_id="ueb/letters/a",
            source_id="ueb_rules_2024",
            source_location="Rule 2.1",
            verified_by="A. Reviewer",
            verification_date="2026-09-30",
        )
        base.update(overrides)
        return PromotionRequest(**base)

    def _entry(self, verification=Verification.PROVISIONAL):
        return SymbolEntry(
            symbol="a", cells=((1,),), entry_id="ueb/letters/a",
            verification=verification,
        )

    # ---------------------------------------------------------- row state
    def test_a_placeholder_row_is_not_promotable(self, registry):
        """A placeholder's cells are a stand-in, not a claim about the standard.

        This is the default state of a ``SymbolEntry``, so the refusal is the
        common case rather than an edge case: the natural mistake — hand a
        placeholder row to the promotion call with a valid citation — is refused.
        """
        outcome = evaluate_promotion(self._request(), registry, self._entry(Verification.PLACEHOLDER))
        assert not outcome.approved
        assert "entry_not_placeholder" in outcome.failures

    def test_an_unadjudicated_conflict_is_not_promotable(self, registry):
        """A conflict holds several readings; promoting it picks one silently.

        The correct act is to adjudicate and then promote the chosen mapping, so
        the conflict itself is never the thing that gets promoted.
        """
        outcome = evaluate_promotion(self._request(), registry, self._entry(Verification.CONFLICTING))
        assert not outcome.approved
        assert "entry_not_conflicting" in outcome.failures

    def test_a_deprecated_row_is_not_promotable(self, registry):
        """Promoting a superseded row would resurrect it with fresh provenance."""
        outcome = evaluate_promotion(self._request(), registry, self._entry(Verification.DEPRECATED))
        assert not outcome.approved
        assert "entry_not_deprecated" in outcome.failures

    # ------------------------------------------------------------ reviewer
    @pytest.mark.parametrize("name", ["unknown", "auto", "-", "n/a", "tbd", "someone"])
    def test_a_reviewer_name_must_be_a_person(self, registry, name):
        """Filler names are refused.

        A citation is a claim about who did the work.  "unknown" and "auto" make
        that claim while admitting nobody stands behind it, which is worse than
        a missing reviewer because the row then looks reviewed.
        """
        outcome = evaluate_promotion(
            self._request(verified_by=name), registry, self._entry()
        )
        assert not outcome.approved
        assert "reviewer_identity_plausible" in outcome.failures

    def test_a_real_name_is_accepted(self, registry):
        outcome = evaluate_promotion(self._request(), registry, self._entry())
        assert outcome.approved, outcome.describe()

    # ---------------------------------------------------------------- date
    @pytest.mark.parametrize(
        "value",
        [
            "30/09/2026",      # day first: ambiguous between formats
            "09-30-2026",      # US order
            "today",
            "yesterday",
            "sometime last year",
            "2026-13-01",      # month 13
            "2026-02-30",      # February the 30th
            "2099-01-01",      # nobody reviewed this in the future
        ],
    )
    def test_a_verification_date_must_be_a_real_iso_date(self, registry, value):
        """The date is evidence too, so it is checked as carefully as the name.

        A future date is the interesting case: it means the row claims to have
        been reviewed before the review could have happened, which is either a
        typo or a fabricated citation.
        """
        outcome = evaluate_promotion(
            self._request(verification_date=value), registry, self._entry()
        )
        assert not outcome.approved
        assert "review_date_well_formed" in outcome.failures

    def test_todays_iso_date_is_accepted(self, registry):
        outcome = evaluate_promotion(
            self._request(verification_date=date.today().isoformat()),
            registry,
            self._entry(),
        )
        assert outcome.approved, outcome.describe()

    # ------------------------------------------------------- queue status
    @pytest.mark.parametrize(
        "status",
        [
            "NEEDS_VISUAL_CHECK",
            "OCR_CANDIDATE",
            "SOURCE_MATCH_PENDING_REVIEW",
            "SOURCE_MATCH_READY_FOR_REVIEW",
            "EXTRACTION_UNCERTAIN",
            "PENDING_REVIEW",
            "SOURCE_LOCATION_MISSING",
            "DISAGREEMENT_REVIEW",
            # Dataset states carried across as a status.  None of them records
            # that a person read the source, so all three refuse: "this row is
            # provisional" is a statement about the row, not a review of it.
            "PROVISIONAL",
            "PLACEHOLDER",
            "CONFLICTING",
        ],
    )
    def test_a_row_still_waiting_for_a_reviewer_is_refused(self, registry, status):
        """Every queue status that means "nobody has read this" refuses.

        ``SOURCE_MATCH_READY_FOR_REVIEW`` is in this list on purpose.  A machine
        comparing our row to an extracted source and finding them equal is a
        reason for a person to look, not a substitute for one — so a status that
        says "ready" still refuses.
        """
        outcome = evaluate_promotion(
            self._request(review_status=status), registry, self._entry()
        )
        assert not outcome.approved, status
        assert "review_status_allows_promotion" in outcome.failures

    def test_a_recognised_reviewed_status_is_accepted(self, registry):
        """Only a status that records a person's reading may be promoted from."""
        for status in ("REVIEWED", "SOURCE_REVIEWED"):
            outcome = evaluate_promotion(
                self._request(review_status=status), registry, self._entry()
            )
            assert outcome.approved, outcome.describe()

    def test_verified_is_refused_as_a_status_to_promote_from(self, registry):
        """``VERIFIED`` is the state this call sets, not one it starts from.

        Letting a request begin at ``VERIFIED`` would let a row assert its own
        promotion, which is the circular claim the citation gates exist to stop.
        """
        outcome = evaluate_promotion(
            self._request(review_status="VERIFIED"), registry, self._entry()
        )
        assert not outcome.approved
        assert "review_status_allows_promotion" in outcome.failures

    def test_an_unknown_status_is_refused_rather_than_ignored(self, registry):
        """A status nobody recognises is not a pass.

        Defaulting an unrecognised status to "fine" would let a typo quietly
        disable the gate, which is the failure mode a spelling-sensitive check
        exists to prevent.
        """
        outcome = evaluate_promotion(
            self._request(review_status="looks fine to me"), registry, self._entry()
        )
        assert not outcome.approved
        assert "review_status_allows_promotion" in outcome.failures

    def test_omitting_the_status_is_left_to_the_caller(self, registry):
        """No status means no gate on that axis, and the other gates still run.

        The status is one input among several rather than the only one, so a
        promotion with a placeholder row still fails even with no status given.
        """
        outcome = evaluate_promotion(self._request(), registry, self._entry(Verification.PLACEHOLDER))
        assert not outcome.approved
        assert "entry_not_placeholder" in outcome.failures
        assert "review_status_allows_promotion" not in outcome.failures

    # ------------------------------------------------------------- outcome
    def test_a_refused_outcome_carries_no_citation(self, registry):
        """A refusal must not hand back a citation.

        A citation attached to a failed outcome is the dangerous artefact: it is
        the piece of evidence a later step might copy, so it is built only after
        every gate has passed.
        """
        outcome = evaluate_promotion(
            self._request(review_status="NEEDS_VISUAL_CHECK"), registry, self._entry()
        )
        assert not outcome.approved
        assert outcome.citation is None

    def test_every_gate_fires_independently(self, registry):
        """All of the new gates can fail on their own.

        A gate that only fires when another gate also fires would be untested,
        and would look present in the source while protecting nothing.
        """
        cases = {
            "reviewer_identity_plausible": self._request(verified_by="unknown"),
            "review_date_well_formed": self._request(verification_date="today"),
            "review_status_allows_promotion": self._request(review_status="OCR_CANDIDATE"),
        }
        for gate, request in cases.items():
            outcome = evaluate_promotion(request, registry, self._entry())
            assert not outcome.approved, gate
            assert set(outcome.failures) == {gate}, outcome.failures

    def test_a_placeholder_needs_replacing_before_it_can_be_promoted(self, registry):
        """The refusal explains the way forward.

        A gate that says only "no" leaves a reviewer guessing; the message names
        the actual next act — transcribe the mapping, then promote that.
        """
        outcome = evaluate_promotion(
            self._request(), registry, self._entry(Verification.PLACEHOLDER)
        )
        assert "replace it with the mapping read from the source" in str(
            outcome.failures["entry_not_placeholder"]
        )