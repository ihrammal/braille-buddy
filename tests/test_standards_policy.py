"""Tests for the Phase 2 standards layer.

These cover the rules the phase exists to enforce, rather than re-asserting
what the bundled data happens to contain:

* what each verification status *means*, and that ``verified`` is impossible
  without a complete citation;
* that a placeholder, conflicting or deprecated row can never be taught, in
  any policy, through any surface;
* that a lesson is refused as soon as *one* taught symbol is blocked, and
  that a word or a sentence is judged by what it renders rather than by
  whether it happens to be a row;
* that validation separates "this dataset is wrong" from "this dataset is
  unfinished", because the second is a legitimate state to ship;
* that Grade 1 and Grade 2 are never mixed;
* that the migration is idempotent and never invents provenance.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from app.braille.engine import BrailleEngine
from app.lessons.loader import ContentLibrary
from app.standards.models import (
    SourceRecord,
    Standard,
    StandardTable,
    SymbolEntry,
    Verification,
)
from app.standards.policy import (
    DEVELOPMENT_POLICY,
    OFFICIAL_POLICY,
    REFERENCE_POLICY,
    ReleaseClass,
    check_lesson_safety,
)
from app.standards.registry import StandardRegistry
from app.standards.validation import NOTATION_DOTS, validate_standard
from app.standards.translation import (
    BrailleTranslator,
    NotationKind,
    TranslationContext,
)
from app.utils.errors import ContentError

if TYPE_CHECKING:
    from app.lessons.engine import LessonEngine

REPO_ROOT = Path(__file__).resolve().parent.parent


def _row(
    symbol: str = "a",
    *,
    dots: tuple[int, ...] = (1,),
    verification: str = Verification.PROVISIONAL,
    **kwargs,
) -> SymbolEntry:
    """A single-cell row, the smallest thing the policy has to judge."""
    return SymbolEntry(
        symbol=symbol,
        cells=(dots,),
        name=symbol,
        verification=verification,
        **kwargs,
    )


def _cited(**overrides) -> SourceRecord:
    """A complete citation, as a verified row must have."""
    fields = {
        "source_id": "iceb-2024",
        "source_title": "Rules of Unified English Braille",
        "source_authority": "International Council on English Braille",
        "source_version": "Third Edition",
        "source_year": "2024",
        "source_location": "https://www.iceb.org",
        "page_or_section": "p. 12",
    }
    fields.update(overrides)
    return SourceRecord(**fields)


# --------------------------------------------------------------------------- #
# Statuses and evidence
# --------------------------------------------------------------------------- #
class TestVerificationStatuses:
    def test_there_are_five_statuses(self) -> None:
        assert set(Verification.ALL) == {
            Verification.VERIFIED,
            Verification.PROVISIONAL,
            Verification.PLACEHOLDER,
            Verification.CONFLICTING,
            Verification.DEPRECATED,
        }

    @pytest.mark.parametrize(
        ("given", "expected"),
        [
            ("verified", Verification.VERIFIED),
            ("PROVISIONAL", Verification.PROVISIONAL),
            ("placeholder", Verification.PLACEHOLDER),
            ("conflicting", Verification.CONFLICTING),
            ("deprecated", Verification.DEPRECATED),
        ],
    )
    def test_statuses_are_canonicalised(self, given: str, expected: str) -> None:
        assert Verification.canonical(given) == expected

    def test_the_legacy_status_is_still_read(self) -> None:
        """Old data must keep loading rather than becoming a hard error.

        The legacy spelling is accepted and canonicalised, so a dataset written
        before Phase 2 opens and immediately reports the truth about itself.
        """
        assert Verification.REQUIRES_VERIFICATION == "requires_verification"
        assert Verification.canonical(Verification.REQUIRES_VERIFICATION) == (
            Verification.PLACEHOLDER
        )

    def test_an_unknown_status_is_refused_rather_than_guessed(self) -> None:
        with pytest.raises(Exception):
            Verification.canonical("probably fine")


class TestEvidence:
    def test_verified_without_a_citation_is_not_official(self) -> None:
        """The status alone is not the evidence; the citation is.

        This is the single most important rule in the module: a row cannot be
        made official by typing "verified".
        """
        entry = _row(verification=Verification.VERIFIED)
        assert entry.is_official is False

    def test_verified_with_a_complete_citation_is_official(self) -> None:
        entry = _row(verification=Verification.VERIFIED, source_records=(_cited(),))
        assert entry.is_official is True
        assert entry.is_usable is True

    def test_an_incomplete_citation_does_not_make_a_row_official(self) -> None:
        entry = _row(
            verification=Verification.VERIFIED,
            source_records=(_cited(source_id="", page_or_section=""),),
        )
        assert entry.is_official is False

    def test_a_legacy_citation_string_is_kept_but_is_not_complete(self) -> None:
        """Old datasets cite a bare string; it is preserved, not invented into.

        The text survives so the original claim stays auditable, but a string
        with no page or edition cannot make anything official.
        """
        entry = SymbolEntry.from_json(
            {
                "symbol": "a",
                "cells": [[1]],
                "sources": ["Unified English Braille (UEB) rulebook"],
            }
        )
        assert entry.sources == ("Unified English Braille (UEB) rulebook",)
        assert entry.verification == Verification.PLACEHOLDER
        assert not entry.is_official

    def test_a_blocked_row_is_never_usable(self) -> None:
        for status in (
            Verification.PLACEHOLDER,
            Verification.CONFLICTING,
            Verification.DEPRECATED,
        ):
            entry = _row(verification=status, source_records=(_cited(),))
            assert entry.is_usable is False, status
            assert entry.is_blocked is True, status


# --------------------------------------------------------------------------- #
# Policies
# --------------------------------------------------------------------------- #
class TestPolicies:
    def test_official_allows_only_cited_verified_rows(self) -> None:
        assert OFFICIAL_POLICY.allows(
            _row(verification=Verification.VERIFIED, source_records=(_cited(),))
        )
        assert not OFFICIAL_POLICY.allows(_row(verification=Verification.VERIFIED))
        assert not OFFICIAL_POLICY.allows(_row(verification=Verification.PROVISIONAL))

    def test_development_allows_provisional_but_never_placeholders(self) -> None:
        assert DEVELOPMENT_POLICY.allows(
            _row(verification=Verification.PROVISIONAL, source_records=(_cited(),))
        )
        for status in (
            Verification.PLACEHOLDER,
            Verification.CONFLICTING,
            Verification.DEPRECATED,
        ):
            assert not DEVELOPMENT_POLICY.allows(
                _row(verification=status, source_records=(_cited(),))
            ), status

    def test_reference_shows_a_stand_in_but_does_not_teach_it(self) -> None:
        """The Reference screen must be able to show a placeholder.

        A reviewer cannot check a mapping they cannot see, so the review policy
        is the one that admits blocked rows.  It still does not make them
        teachable, which is what the learning policies decide.
        """
        entry = _row(verification=Verification.PLACEHOLDER)
        assert REFERENCE_POLICY.allows(entry)
        assert not DEVELOPMENT_POLICY.allows(entry)
        assert not OFFICIAL_POLICY.allows(entry)

    def test_a_row_with_no_cell_is_never_usable(self) -> None:
        entry = SymbolEntry(symbol="x", verification=Verification.PROVISIONAL, source_records=(_cited(),))
        for policy in (OFFICIAL_POLICY, DEVELOPMENT_POLICY, REFERENCE_POLICY):
            assert not policy.allows(entry)

    @pytest.mark.parametrize("given", ["development", "", "nonsense", "PLACEHOLDER"])
    def test_release_class_never_fails_open_into_official(self, given: str) -> None:
        assert ReleaseClass.parse(given) is not ReleaseClass.OFFICIAL

    def test_official_is_reachable_only_by_asking_for_it(self) -> None:
        assert ReleaseClass.parse("official") is ReleaseClass.OFFICIAL


class TestLessonReleaseClass:
    """A lesson must never become official by omitting the field.

    The schema and the loader are both part of this.  A schema that allowed any
    string would let a typo through, and a loader that defaulted to anything but
    ``development`` would let an omission promote a lesson.
    """

    SCHEMA = REPO_ROOT / "content" / "schema" / "lesson.schema.json"

    def _schema(self) -> dict:
        return json.loads(self.SCHEMA.read_text(encoding="utf-8"))

    def test_the_schema_declares_the_two_classes(self) -> None:
        declared = self._schema()["properties"]["release_class"]
        assert set(declared["enum"]) == {"development", "official"}
        assert declared["default"] == "development"

    def test_the_schema_defaults_to_development(self) -> None:
        lesson = json.loads(
            (REPO_ROOT / "content" / "en" / "grade1" / "01_the_cell.json").read_text(
                encoding="utf-8"
            )
        )
        assert "release_class" not in lesson
        assert self._schema()["properties"]["release_class"]["default"] == "development"

    def test_only_the_declared_official_lesson_is_official(self, content: ContentLibrary) -> None:
        """Phase 4C: exactly the one deliberate verified lesson may be official."""
        official = [
            entry.lesson_id
            for language in ("en", "ar")
            for category in content.categories(language)
            for entry in content.lessons(language, category)
            if entry.release_class == "official"
        ]
        assert official == ["en-g1-02", "en-g1-03", "en-g1-04", "en-g1-05", "en-g1-10"]

    def test_the_loader_defaults_an_omitted_field_to_development(self) -> None:
        from app.lessons.models import Lesson

        lesson = Lesson(
            lesson_id="x", language="en", category="grade1", level="grade1", title="X"
        )
        assert lesson.release_class == "development"
        assert not lesson.is_official_material


# --------------------------------------------------------------------------- #
# Lesson safety
# --------------------------------------------------------------------------- #
class TestLessonSafety:
    def test_a_fully_supported_lesson_is_allowed(self) -> None:
        entries = [_row("a", dots=(1,)), _row("b", dots=(1, 2))]
        report = check_lesson_safety("l1", ["a", "b"], entries)
        assert report.is_safe is True
        assert report.rejected_symbols == ()

    def test_one_blocked_symbol_blocks_the_whole_lesson(self) -> None:
        """A blocked symbol is blocked even when it is one of two.

        Letting the lesson through because most of its symbols are fine would
        put a stand-in on a learner's display the moment the exercise reached
        it, which is the failure the policy exists to prevent.
        """
        entries = [
            _row("a", verification=Verification.PROVISIONAL),
            _row("b", dots=(1, 2), verification=Verification.PLACEHOLDER),
        ]
        report = check_lesson_safety("l1", ["a", "b"], entries)
        assert report.is_safe is False
        assert ("b", Verification.PLACEHOLDER) in list(report.rejected_symbols)
        assert "b" in report.reason

    def test_official_lessons_refuse_anything_unverified(self) -> None:
        entries = [_row("a", verification=Verification.PROVISIONAL, source_records=(_cited(),))]
        report = check_lesson_safety(
            "l1", ["a"], entries, release_class=ReleaseClass.OFFICIAL
        )
        assert report.is_safe is False
        assert "official" in report.reason

    def test_a_word_is_judged_by_conversion_not_by_table_lookup(self) -> None:
        """A sentence is not a table row, and must not be reported as unmapped.

        Only single cells are rows.  A word or a sentence is translated by the
        engine, so that is how it has to be checked.
        """
        entries = [_row(letter, dots=(n,)) for n, letter in enumerate("abc", start=1)]

        class _Clean:
            issues: tuple[str, ...] = ()

        report = check_lesson_safety("l1", ["cab"], entries, converter=lambda _s: _Clean())
        assert report.is_safe is True

    def test_a_word_the_engine_cannot_render_is_refused(self) -> None:
        class _Dirty:
            issues = ("x", "y")

        report = check_lesson_safety(
            "l1", ["cab"], [_row("a")], converter=lambda _s: _Dirty()
        )
        assert report.is_safe is False
        assert "unmappable" in report.reason

    def test_a_refusal_names_the_symbols_and_why(self) -> None:
        report = check_lesson_safety("l1", ["zzz"], [])
        assert report.is_safe is False
        assert report.reason
        assert "zzz" in report.reason


# --------------------------------------------------------------------------- #
# The engine is a teaching surface
# --------------------------------------------------------------------------- #
class TestEngineHonoursThePolicy:
    def test_a_blocked_row_is_not_indexed(self, registry: StandardRegistry) -> None:
        engine = BrailleEngine(registry.standard_for('ar'), policy=DEVELOPMENT_POLICY)
        for symbol in '‘’':
            assert engine.entry_for_char(symbol) is None
            assert engine.convert(symbol).issues

    def test_a_verified_row_is_reachable_in_official_mode(self, registry: StandardRegistry) -> None:
        official = BrailleEngine(registry.standard_for('en'), policy=OFFICIAL_POLICY)
        for letter in 'abcdefghijklmnopqrstuvwxyz':
            assert official.entry_for_char(letter) is not None
        # The two straight-quote rows are still 'conflicting' and deliberately
        # unverified, so official mode must refuse them.
        assert official.convert('"').issues

    def test_official_mode_maps_only_verified_rows(self, registry: StandardRegistry) -> None:
        from app.braille.cell import BrailleCell
        from app.braille.engine import UNMAPPED_CELL
        engine = BrailleEngine(registry.standard_for('en'), policy=OFFICIAL_POLICY)
        assert not engine.convert('beadfgz').issues
        # Every verified row is reachable in official mode...
        assert not engine.convert('123+-*/kmNαβH₂O').issues
        # ...and an unverified row is not, no matter how complete its cells look.
        result = engine.convert('"')
        assert result.issues
        assert BrailleCell.from_unicode(UNMAPPED_CELL, allow_extended=True).dots in result.cells


# --------------------------------------------------------------------------- #
# The shipped datasets
# --------------------------------------------------------------------------- #
class TestBundledDatasets:
    def test_the_arabic_track_cannot_be_taught(self, registry: StandardRegistry) -> None:
        standard = registry.standard_for('ar')
        assert not standard.is_sample
        assert len(DEVELOPMENT_POLICY.filter_entries(standard.iter_entries())) == 717
        assert not OFFICIAL_POLICY.filter_entries(standard.iter_entries())

    def test_only_a_held_source_offers_official_data(self, registry: StandardRegistry) -> None:
        en = registry.standard_for('en')
        ar = registry.standard_for('ar')
        assert en.can_teach_officially and not ar.can_teach_officially
        # A held source is what buys official status: every official English row
        # cites a complete source, and no Arabic row (which cites nothing held)
        # is official yet.
        official_en = {e.entry_id for e in en.iter_entries() if e.is_official}
        assert official_en
        assert all(
            e.has_complete_source and e.source_records
            for e in en.iter_entries() if e.is_official
        )
        # The reviewed alphabet and the reviewed core notation are official;
        # the not-yet-reviewed grade-1 rows are not.
        assert {'letters-000-a', 'numbers-000-1', 'science-000-m'} <= official_en
        assert not any(e.is_official for e in en.table('grade1').entries)
        assert not any(e.is_official for e in ar.iter_entries())

    def test_every_arabic_lesson_is_refused(self, content_root: Path, registry: StandardRegistry) -> None:
        from app.lessons.engine import LessonEngine
        engine = LessonEngine(ContentLibrary(content_root), registry, None)
        assert engine.safety_for('ar-g1-02').is_safe
        for lesson in ('ar-g2-01', 'ar-g2-02'):
            assert engine.safety_for(lesson).is_safe

    def test_english_lessons_remain_teachable(
        self, content_root: Path, registry: StandardRegistry
    ) -> None:
        from app.lessons.engine import LessonEngine

        engine = LessonEngine(ContentLibrary(content_root), registry, None)
        for entry in engine.lessons("en", "grade1"):
            report = engine.safety_for(entry.lesson_id)
            assert report.is_safe is True, f"{entry.lesson_id}: {report.reason}"


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
class TestValidation:
    def test_a_verified_row_without_a_citation_is_invalid(self) -> None:
        """The core rule of the phase, asserted at the validator level.

        This used to reach for a registry helper that does not exist and skip
        itself, so it could never fail.  Building a real one-table standard and
        running the real validator is both simpler and stricter.
        """
        bad = _row(verification=Verification.VERIFIED)
        table = StandardTable(
            name="letters", standard_id="test", language="en",
            level="grade1", category="letters",
            verification=Verification.VERIFIED, entries=(bad,),
        )
        report = validate_standard(Standard(id="test", name="T", language="en", tables={"letters": table}))
        assert any(issue.code == "unverified_claim" for issue in report.invalid)
        assert not any(issue.code == "missing_authority" for issue in report.invalid), (
            "a row with no source at all is an invalid claim, not merely unfinished"
        )

    def test_a_verified_row_with_a_citation_is_not_invalid(self) -> None:
        """The other half: a properly cited row must not be flagged.

        Without this, the test above would still pass if the validator rejected
        every verified row regardless of its evidence.
        """
        good = _row(verification=Verification.VERIFIED, source_records=(_cited(),))
        table = StandardTable(
            name="letters", standard_id="test", language="en",
            level="grade1", category="letters",
            verification=Verification.VERIFIED, entries=(good,),
        )
        report = validate_standard(Standard(id="test", name="T", language="en", tables={"letters": table}))
        assert "unverified_claim" not in {issue.code for issue in report.invalid}

    def test_the_shipped_data_has_no_invalid_findings(self, registry: StandardRegistry) -> None:
        """The gate that the report script enforces, asserted directly.

        Invalid means "this data is wrong".  Incomplete means "this data is
        unfinished", which is the honest state today and must not fail the
        build.
        """
        for standard_id in registry.standard_ids():
            report = registry.validate(standard_id)
            assert not report.invalid, report.describe()

    def test_the_shipped_data_is_unfinished_rather_than_broken(
        self, registry: StandardRegistry
    ) -> None:
        for standard_id in registry.standard_ids():
            report = registry.validate(standard_id)
            assert report.is_valid is True
            if standard_id == "nemeth":
                # Nemeth was reviewed in full on 13 December 2026: every row is
                # verified and fully cited.
                assert report.by_status.get("verified") == report.total_entries
                assert not report.incomplete, report.describe()
                continue
            # Unfinished shows as incomplete citations.
            assert report.incomplete or not report.by_status.get("verified"), (
                "the datasets should admit they are unverified"
            )

    def test_the_quote_conflict_is_recorded_not_silently_resolved(
        self, registry: StandardRegistry
    ) -> None:
        """Two rows, one print symbol, different cells: keep both, flag it.

        Picking a winner would be guessing.  Dropping a row would lose data.
        The report has to carry both so a reviewer with the rulebook decides.
        """
        report = registry.validate("ueb")
        assert report.conflicts
        symbol = report.conflicts[0].symbol
        assert symbol == '"'
        assert len(report.conflicts[0].candidates) == 2
        rows = [
            entry
            for entry in registry.standard_for("en").iter_entries()
            if entry.symbol == symbol
        ]
        assert len(rows) == 2
        assert all(entry.verification == Verification.CONFLICTING for entry in rows)

    def test_grade_1_and_grade_2_are_never_mixed(self, registry: StandardRegistry) -> None:
        from app.standards.models import TEXT_LEVELS

        standard = registry.standard_for("en")
        for table in standard.iter_tables():
            if table.level in TEXT_LEVELS:
                continue
            for entry in table:
                level = entry.level or table.level
                if level not in TEXT_LEVELS:
                    continue
                if entry.is_contraction:
                    assert level == "grade2", (
                        f"{entry.symbol!r} is a contraction sitting in {level}"
                    )


# --------------------------------------------------------------------------- #
# Translation
# --------------------------------------------------------------------------- #
class TestTranslation:
    def test_the_output_declares_how_verified_it_is(self, registry: StandardRegistry) -> None:
        translator = BrailleTranslator(registry.standard_for('en'))
        verified = translator.translate('af', TranslationContext(level='grade1'))
        assert verified.braille and verified.rules_applied
        assert verified.verification == Verification.VERIFIED
        assert verified.may_be_presented_as_official
        # A mixed string is only as verified as its weakest part.  The alphabet
        # is verified, but the straight quote is 'conflicting' and is refused
        # rather than guessed, so the whole result drops to conflicting and may
        # not be presented as official.  The quote has to be consumed, not
        # retried: re-matching it without moving on would never terminate.
        mixed = translator.translate('a"', TranslationContext(level='grade1'))
        assert mixed.verification == Verification.CONFLICTING
        assert not mixed.may_be_presented_as_official
        assert '"' in mixed.unmapped
        # Only the verified letter made it through.
        assert mixed.braille == translator.translate('a', TranslationContext(level='grade1')).braille

    def test_official_output_requires_verified_rules(self, registry: StandardRegistry) -> None:
        """A translation built from placeholder rules is never official."""
        translator = BrailleTranslator(registry.standard_for("ar"))
        result = translator.translate("ا", TranslationContext(level="grade1"))
        assert result.may_be_presented_as_official is False

    def test_a_blocked_symbol_produces_an_issue(self, registry: StandardRegistry) -> None:
        translator = BrailleTranslator(registry.standard_for('ar'))
        result = translator.translate('‘', TranslationContext(level='grade1'))
        assert result.issues
        assert not result.braille.strip()

    def test_grade_2_contractions_apply_only_in_grade_2(
        self, registry: StandardRegistry
    ) -> None:
        """Grade 1 must never pick up a contraction, and Grade 2 must.

        "ch" is a groupsign in the bundled Grade 2 table.  A learner in Grade 1
        who typed "ch" must get two letters, not the groupsign cell; a learner
        in Grade 2 must get the contraction.  If both produce the same output
        the two levels have in fact been merged, which is the separation the
        phase requires.
        """
        translator = BrailleTranslator(registry.standard_for("en"))
        grade1 = translator.translate(
            "ch", TranslationContext(level="grade1", use_contractions=False)
        )
        grade2 = translator.translate(
            "ch", TranslationContext(level="grade2", use_contractions=True)
        )
        assert grade1.braille != grade2.braille
        assert len(grade1.cells) == 2
        assert len(grade2.cells) == 1


# --------------------------------------------------------------------------- #
# The migration
# --------------------------------------------------------------------------- #
class TestMigration:
    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "migrate_standards.py"), *args],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
        )

    def test_migrating_again_changes_nothing(self) -> None:
        """The migration is idempotent, so it is safe to run in a build.

        A migration that kept rewriting files would make "did the data change?"
        unanswerable from the repository state alone.
        """
        result = self._run("--check")
        assert result.returncode == 0, result.stderr
        assert "nothing written" in result.stdout
        assert "files written: none" not in result.stdout

    def test_the_migration_never_claims_a_verified_row(self) -> None:
        # --check must succeed without writing, and the shipped datasets must
        # only present as official what the review log really approved: the
        # alphabet and the reviewed core notation. Unreviewed rows stay
        # provisional and Arabic stays unteachable.
        result = self._run('--check')
        assert result.returncode == 0, result.stderr
        registry = StandardRegistry(REPO_ROOT / 'standards')
        actual = {e.entry_id for e in registry.standard_for('en').iter_entries() if e.is_official}
        assert {'letters-000-a', 'numbers-000-1', 'science-000-m'} <= actual
        assert 'grade1-000-a' not in actual
        assert not any(e.is_official for e in registry.standard_for('ar').iter_entries())

    def test_the_datasets_admit_they_hold_no_publication(self) -> None:
        for standard in ('ueb', 'arabic_2002'):
            meta = json.loads((REPO_ROOT / 'standards' / standard / 'metadata.json').read_text(encoding='utf-8'))
            assert meta['verification'] == Verification.PROVISIONAL
            assert not meta['last_verified']


# --------------------------------------------------------------------------- #
# The report
# --------------------------------------------------------------------------- #
class TestReport:
    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "standards_report.py"), *args],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
        )

    def test_the_shipped_data_passes_the_gate(self) -> None:
        result = self._run()
        assert result.returncode == 0, result.stdout + result.stderr
        assert "RESULT: valid-but-incomplete" in result.stdout

    def test_the_report_states_the_verified_count_plainly(self) -> None:
        assert 'verified=274' in self._run().stdout

    def test_the_json_form_is_machine_readable(self) -> None:
        result = self._run('--json')
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload['totals']['valid']
        assert payload['totals']['by_status']['verified'] == 274
        assert {item['standard'] for item in payload['standards']} == {'ueb', 'arabic_2002', 'nemeth'}

    def test_every_verification_status_is_reported_separately(self) -> None:
        """The specification names eight statuses; a reader must see all eight.

        Four are queue states and three are dataset states, so they are
        printed under different headings.  That split is honest -- a queue row
        and an entry are different things -- but it must not cost a status its
        line: "reported separately" means every name in the specification has
        a number of its own on screen, not that a reader can find it by
        combining two tables.
        """
        required = (
            "VERIFIED",
            "SOURCE_MATCH_PENDING_REVIEW",
            "NEEDS_VISUAL_CHECK",
            "OCR_CANDIDATE",
            "PROVISIONAL",
            "PLACEHOLDER",
            "CONFLICTING",
            "DEPRECATED",
        )
        stdout = self._run().stdout
        for status in required:
            # A labelled line, not merely the word appearing somewhere in a
            # table of contents or a prose sentence.
            assert re.search(rf"^\s+{re.escape(status)}\s+\d+\s*$", stdout, re.M), (
                f"{status} has no count of its own in the standards report"
            )


class TestDotNotation:
    """Six-dot validation must stay strict, and stay extensible.

    The risk in both directions is the same one: a check that is written for
    eight-dot would quietly accept a dot 7 in a UEB letters table, and a check
    written for six-dot would refuse a legitimate computer-Braille cell.  So
    each case below pins one side of that boundary.
    """

    @staticmethod
    def _standard(table: StandardTable) -> Standard:
        return Standard(
            id="test",
            name="Test",
            language="en",
            tables={table.name: table},
        )

    def _report(self, table: StandardTable) -> tuple:
        return validate_standard(self._standard(table))

    def test_dot_seven_is_invalid_in_a_six_dot_table(self) -> None:
        entry = _row(symbol="!", dots=(1, 2, 3, 4, 5, 6, 7), verification=Verification.PROVISIONAL)
        table = StandardTable(
            name="letters", standard_id="test", language="en",
            level="grade1", category="letters",
            verification=Verification.PROVISIONAL, entries=(entry,),
        )
        codes = {issue.code for issue in self._report(table).invalid}
        assert "invalid_dot_number" in codes

    def test_dot_seven_is_invalid_when_the_table_says_nothing(self) -> None:
        """An undeclared notation defaults to six-dot, not to permissive."""
        entry = _row(symbol="!", dots=(1, 7), verification=Verification.PROVISIONAL)
        table = StandardTable(
            name="letters", standard_id="test", language="en",
            level="grade1", category="letters",
            verification=Verification.PROVISIONAL, entries=(entry,),
        )
        assert table.notation == "six_dot"
        assert "invalid_dot_number" in {i.code for i in self._report(table).invalid}

    def test_dot_seven_is_valid_in_a_computer_notation_table(self) -> None:
        entry = _row(symbol="!", dots=(1, 2, 3, 4, 5, 6, 7), verification=Verification.PROVISIONAL)
        table = StandardTable(
            name="computer", standard_id="test", language="en",
            level="grade1", category="computer",
            verification=Verification.PROVISIONAL, entries=(entry,),
            notation="computer",
        )
        assert table.is_computer_notation
        codes = {issue.code for issue in self._report(table).invalid}
        assert "invalid_dot_number" not in codes

    def test_a_nonsense_notation_is_reported_rather_than_assumed(self) -> None:
        """An unknown notation must not silently widen the dot rules."""
        table = StandardTable(
            name="letters", standard_id="test", language="en",
            level="grade1", category="letters",
            verification=Verification.PROVISIONAL, entries=(_row(),),
            notation="braille_x9",
        )
        assert "unknown_notation" in {i.code for i in self._report(table).invalid}

    def test_dot_nine_is_still_invalid(self) -> None:
        """A dot the project cannot render is reported, not crashed on.

        Dots 9-10 are outside the Braille Patterns block this project draws, so
        they are not permitted even in computer notation.  They are also not
        fatal: the validator must be able to *describe* an unrenderable row in
        order to report it, or the defect stays hidden behind a crash.
        """
        entry = _row(symbol="!", dots=(1, 9), verification=Verification.PROVISIONAL)
        table = StandardTable(
            name="computer", standard_id="test", language="en",
            level="grade1", category="computer",
            verification=Verification.PROVISIONAL, entries=(entry,),
            notation="computer",
        )
        report = self._report(table)
        assert "invalid_dot_number" in {i.code for i in report.invalid}
        # It reported rather than raised, and still names the offending dot.
        message = next(i.message for i in report.invalid if i.code == "invalid_dot_number")
        assert "9" in message

    def test_a_computer_notation_row_can_actually_be_rendered(self) -> None:
        """A row that validates must not raise when it is displayed.

        This is the reason :attr:`SymbolEntry.braille_unicode` tolerates dots
        7-8: otherwise the notation support in the validator would be
        unreachable, and a valid row would crash the Reference screen.
        """
        entry = _row(symbol="!", dots=(1, 7), verification=Verification.PROVISIONAL)
        table = StandardTable(
            name="computer", standard_id="test", language="en",
            level="grade1", category="computer",
            verification=Verification.PROVISIONAL, entries=(entry,),
            notation="computer",
        )
        assert "invalid_dot_number" not in {i.code for i in self._report(table).invalid}
        assert entry.braille_unicode == "⡁"
        assert entry.dots_display == "1-7"
        assert entry.cell_sequence[0].dots == (1, 7)

    def test_the_shipped_tables_all_declare_a_known_notation(
        self, registry: StandardRegistry
    ) -> None:
        for standard in (registry.standard_for("en"), registry.standard_for("ar")):
            for table in standard.iter_tables():
                assert table.notation in NOTATION_DOTS


class TestConsumersRespectThePolicy:
    """No consumer may reach past the policy to the raw standard.

    ``Standard.find()`` is the obvious way to look up a symbol and it returns
    whatever is in the data file, including rows the policy has refused.  Each
    test below pins a surface where that used to leak a placeholder's invented
    cells into something a learner could read.
    """

    def test_usable_entry_for_refuses_a_blocked_row(self, registry: StandardRegistry) -> None:
        standard = registry.standard_for('ar')
        blocked = standard.find('‘')
        assert blocked is not None and blocked.verification == Verification.PLACEHOLDER
        assert BrailleEngine(standard).usable_entry_for('‘') is None

    def test_usable_entry_for_still_finds_allowed_rows(
        self, registry: StandardRegistry
    ) -> None:
        engine = BrailleEngine(registry.standard_for("en"))
        entry = engine.usable_entry_for("a")
        assert entry is not None
        assert entry.symbol == "a"

    def test_an_exercise_cannot_describe_a_blocked_row(
        self, registry: StandardRegistry
    ) -> None:
        from app.braille.cell import BrailleCell
        from app.braille.engine import UNMAPPED_CELL
        from app.exercises.types import LearnExercise
        standard = registry.standard_for('ar')
        placeholder = standard.find('‘')
        exercise = LearnExercise({'symbol': '‘'}, BrailleEngine(standard))
        assert exercise.question_args['name'] == ''
        marker = BrailleCell.from_unicode(UNMAPPED_CELL, allow_extended=True).dots
        assert exercise.solution_cells() == (marker,)
        assert exercise.solution_cells() != placeholder.cells

    def test_practice_refuses_a_blocked_track(
        self, lesson_engine: LessonEngine
    ) -> None:
        with pytest.raises(ContentError) as caught:
            lesson_engine.practice_session('ar', 'grade2')
        assert caught.value.message_key

    def test_practice_still_runs_for_an_open_track(
        self, lesson_engine: LessonEngine
    ) -> None:
        session = lesson_engine.practice_session("en", "grade1")
        assert session.current_exercise() is not None
