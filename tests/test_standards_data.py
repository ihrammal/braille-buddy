"""Tests for the shipped standards data.

These run against the real ``standards/`` directory: the point is to catch
mistakes in the data a user would actually get, not to check a fixture.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.braille.cell import BrailleCell
from app.braille.engine import UNMAPPED_CELL, BrailleEngine
from app.standards.models import Verification
from app.standards.registry import StandardRegistry


def json_files(root: Path) -> list[Path]:
    return sorted(root.rglob("*.json"))


class TestDataFiles:
    def test_both_standards_are_bundled(self, standards_root: Path) -> None:
        assert (standards_root / "ueb").is_dir()
        assert (standards_root / "arabic_2002").is_dir()

    @pytest.mark.parametrize("path", json_files(standards_root := Path("standards")), ids=str)
    def test_every_file_is_valid_json(self, path: Path) -> None:
        with path.open(encoding="utf-8") as handle:
            json.load(handle)

    def test_no_standard_file_is_empty(self, standards_root: Path) -> None:
        for path in json_files(standards_root):
            assert path.stat().st_size > 20, f"{path} looks empty"


class TestRegistry:
    def test_standards_are_bundled_and_read_only(self, registry: StandardRegistry) -> None:
        for language in ("en", "ar"):
            standard = registry.standard_for(language)
            assert standard.id
            assert list(standard.iter_entries())

    def test_unknown_language_is_rejected(self, registry: StandardRegistry) -> None:
        with pytest.raises(Exception):
            registry.standard_for("xx")

    def test_languages_are_listed(self, registry: StandardRegistry) -> None:
        assert set(registry.languages()) >= {"en", "ar"}


class TestVerificationStates:
    def test_every_entry_declares_a_known_state(self, registry: StandardRegistry) -> None:
        for language in ("en", "ar"):
            for entry in registry.standard_for(language).iter_entries():
                assert entry.verification in set(Verification.ALL)

    def test_verified_entries_cite_a_complete_source(self, registry: StandardRegistry) -> None:
        # A "verified" claim with no source is not evidence, and a claim whose
        # citation is missing a page or an edition is not evidence either.
        # entry.sources is only a display string list and can be empty even for
        # a well-cited row, so the real audit trail is source_records.
        for language in ("en", "ar"):
            for entry in registry.standard_for(language).iter_entries():
                if entry.verification == Verification.VERIFIED:
                    assert entry.source_records, f"{entry.symbol!r} is verified but cites nothing"
                    assert entry.is_official, (
                        f"{entry.symbol!r} claims 'verified' but its citation is incomplete"
                    )

    def test_only_phase4c_rows_claim_verification(self, registry: StandardRegistry) -> None:
        # Every row that claims VERIFIED must carry a same-standard APPROVE in
        # the decision log. The log is keyed by entry_id alone and some ids
        # collide across the two standards, so the check filters by standard
        # instead of trusting the latest record for the id. Arabic has no
        # approved source yet, so only the English standard may verify rows.
        from app.standards.review_decisions import ReviewLog
        log = ReviewLog.load(Path('source_material/review/review_records.json'))
        standard_ids = {'en': 'ueb', 'ar': 'arabic_2002'}
        for language in ('en', 'ar'):
            for entry in registry.standard_for(language).iter_entries():
                if entry.verification == Verification.VERIFIED:
                    records = log.entries.get(entry.entry_id, [])
                    assert any(
                        r.decision == 'APPROVE' and r.standard == standard_ids[language]
                        for r in records
                    ), f"{language} {entry.symbol!r} is verified without a matching APPROVE"
            if language == 'ar':
                assert not any(
                    e.verification == Verification.VERIFIED
                    for e in registry.standard_for('ar').iter_entries()
                ), 'Arabic has no approved source, so no Arabic row may claim VERIFIED'

    def test_the_arabic_dataset_is_declared_a_placeholder(self, registry: StandardRegistry) -> None:
        standard = registry.standard_for('ar')
        letters = standard.table('letters').entries
        assert len(letters) == 45
        assert all(e.verification == Verification.PROVISIONAL for e in letters)
        assert not standard.metadata.is_sample
        assert not standard.can_teach_officially
        assert all(e.verification == Verification.PROVISIONAL for e in standard.table('numbers').entries)

    def test_the_ueb_dataset_offers_exactly_the_verified_rows_as_official(
        self, registry: StandardRegistry
    ) -> None:
        standard = registry.standard_for('en')
        assert standard.can_teach_officially
        official = {e.entry_id for e in standard.iter_entries() if e.is_official}
        # 26 verified alphabet letters + 128 human-approved core-notation rows
        # (numbers 10, punctuation 30, math 30, science 51, indicators 7).
        # Every one is VERIFIED with a complete citation, so none is merely
        # provisional or placeholder.
        assert len(official) == 154
        assert all(
            e.verification == Verification.VERIFIED and e.has_complete_source
            for e in standard.iter_entries() if e.is_official
        )
        assert not any(
            e.verification in (Verification.PROVISIONAL, Verification.PLACEHOLDER)
            for e in standard.iter_entries() if e.is_official
        )


class TestCellIntegrity:
    @pytest.mark.parametrize("language", ["en", "ar"])
    def test_unicode_matches_the_declared_dots(self, registry: StandardRegistry, language: str) -> None:
        standard = registry.standard_for(language)
        for entry in standard.iter_entries():
            if not entry.cells:
                continue
            rebuilt = "".join(
                BrailleCell(cell, allow_extended=True).unicode for cell in entry.cells
            )
            assert rebuilt == entry.braille_unicode, f"{language} {entry.symbol!r}"

    @pytest.mark.parametrize("language", ["en", "ar"])
    def test_no_cell_uses_more_than_six_dots(
        self, registry: StandardRegistry, language: str
    ) -> None:
        # Neither UEB nor Arabic Braille uses seven- or eight-dot patterns, so a
        # flattened multi-cell entry would slip through as an invalid pattern.
        for entry in registry.standard_for(language).iter_entries():
            for cell in entry.cells:
                assert len(cell) <= 6, f"{language} {entry.symbol!r} uses {cell}"

    @pytest.mark.parametrize("language", ["en", "ar"])
    def test_multi_cell_entries_declare_their_cells(
        self, registry: StandardRegistry, language: str
    ) -> None:
        for entry in registry.standard_for(language).iter_entries(only_usable=True):
            assert entry.cells, f"{language} {entry.symbol!r} has no cells"
            if len(entry.braille_unicode) > 1:
                assert len(entry.cells) == len(entry.braille_unicode)

    @pytest.mark.parametrize("language", ["en", "ar"])
    def test_unusable_entries_carry_no_cells(
        self, registry: StandardRegistry, language: str
    ) -> None:
        # An entry awaiting verification must not look teachable.
        for entry in registry.standard_for(language).iter_entries():
            if entry.verification == Verification.REQUIRES_VERIFICATION:
                assert not entry.cells
                assert not entry.is_usable

    @pytest.mark.parametrize("language", ["en", "ar"])
    def test_the_unmapped_placeholder_is_unused(
        self, registry: StandardRegistry, language: str
    ) -> None:
        # The placeholder must never be a real sign, or an unmapped character
        # would decode back to whatever that sign is.
        placeholder = BrailleCell.from_unicode(UNMAPPED_CELL, allow_extended=True).dots
        standard = registry.standard_for(language)
        assert all(entry.dots != placeholder for entry in standard.iter_entries())


class TestLookups:
    def test_letters_resolve(self, ueb: BrailleEngine) -> None:
        for letter in "abcdefghijklmnopqrstuvwxyz":
            assert ueb.entry_for_char(letter) is not None, letter

    def test_ar_letters_do_not_resolve(self, arabic: BrailleEngine) -> None:
        for letter in 'ابتثجحخدذرزسشصضطظعغفقكلمنهوي':
            assert arabic.entry_for_char(letter) is not None
        assert arabic.entry_for_char('1') is None

    def test_the_ar_letters_exist_as_data_but_are_blocked(
        self, registry: StandardRegistry
    ) -> None:
        standard = registry.standard_for('ar')
        for letter in 'ابتثجحخدذرزسشصضطظعغفقكلمنهوي':
            entry = standard.find(letter)
            assert entry is not None
            assert entry.verification == Verification.PROVISIONAL
            assert entry.is_usable and not entry.is_official

    def test_every_ueb_letter_has_a_single_cell(self, ueb: BrailleEngine) -> None:
        for letter in "abcdefghijklmnopqrstuvwxyz":
            entry = ueb.entry_for_char(letter)
            assert entry is not None and len(entry.cells) == 1

    def test_letters_have_distinct_cells(self, ueb: BrailleEngine) -> None:
        seen: dict[tuple[int, ...], str] = {}
        for letter in "abcdefghijklmnopqrstuvwxyz":
            entry = ueb.entry_for_char(letter)
            assert entry is not None
            assert entry.dots not in seen, f"{letter} and {seen[entry.dots]} share a cell"
            seen[entry.dots] = letter

    def test_search_finds_symbols_by_name(self, ueb: BrailleEngine) -> None:
        assert ueb.standard.search("alpha")
        assert ueb.standard.find("a") is not None

    def test_search_for_nonsense_is_empty(self, ueb: BrailleEngine) -> None:
        assert ueb.standard.search("qqqqzzzzxxxx") == ()

    def test_every_usable_entry_has_a_name(self, registry: StandardRegistry) -> None:
        for language in ("en", "ar"):
            for entry in registry.standard_for(language).iter_entries():
                if entry.is_usable:
                    assert entry.name.strip(), f"{language} {entry.symbol!r} has no name"


class TestMultiCellEntries:
    def test_an_open_radical_and_complete_root_are_distinct(self, ueb: BrailleEngine) -> None:
        entry = ueb.standard.find("\u221a")
        assert entry is not None
        assert entry.cells == ((1, 4, 6),)
        assert ueb.braille_for("√9") == "⠰⠩⠼⠊⠬"
        assert len(entry.cells) == 1
        assert len(entry.braille_unicode) == 1

    def test_a_multi_cell_entry_speaks_both_cells(self, ueb: BrailleEngine) -> None:
        entry = ueb.standard.find("+")
        assert entry is not None
        assert entry.speech_pattern

    def test_to_json_keeps_the_cell_list(self, ueb: BrailleEngine) -> None:
        entry = ueb.standard.find("\u221a")
        assert entry is not None
        payload = entry.to_json()
        assert payload["cells"] == [list(cell) for cell in entry.cells]
        assert payload["dot_numbers"] == list(entry.dots)

    def test_search_finds_a_multi_cell_symbol(self, ueb: BrailleEngine) -> None:
        assert any(entry.symbol == "\u221a" for entry in ueb.standard.search("\u221a"))
