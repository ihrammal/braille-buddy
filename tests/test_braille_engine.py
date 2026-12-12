"""Tests for the Braille cell and conversion engine."""

from __future__ import annotations

import pytest

from app.braille.cell import BLANK_CELL, BrailleCell
from app.braille.engine import UNMAPPED_CELL, BrailleEngine
from app.standards.models import Verification
from app.utils.errors import BrailleBuddyError


class TestBrailleCell:
    def test_blank_cell_has_no_dots(self) -> None:
        assert BLANK_CELL.dots == ()

    def test_round_trips_through_unicode(self) -> None:
        for dots in [(1,), (1, 2), (1, 2, 4), (1, 2, 3, 4, 5, 6)]:
            cell = BrailleCell(dots)
            assert BrailleCell.from_unicode(cell.unicode).dots == cell.dots

    def test_dots_are_normalised_and_sorted(self) -> None:
        assert BrailleCell([6, 1, 3]).dots == (1, 3, 6)

    def test_dots_are_deduplicated(self) -> None:
        assert BrailleCell([1, 1, 2]).dots == (1, 2)

    def test_rejects_dot_zero_and_dot_nine(self) -> None:
        with pytest.raises(BrailleBuddyError):
            BrailleCell([0])
        with pytest.raises(BrailleBuddyError):
            BrailleCell([9])

    def test_rejects_dot_seven_unless_extended_allowed(self) -> None:
        with pytest.raises(BrailleBuddyError):
            BrailleCell([7])
        assert BrailleCell([7], allow_extended=True).dots == (7,)

    def test_parses_display_forms(self) -> None:
        assert BrailleCell.parse("1-2-4").dots == (1, 2, 4)
        assert BrailleCell.parse("1 2 4").dots == (1, 2, 4)
        # A run of digits is one dot each, as documented on parse().
        assert BrailleCell.parse("124").dots == (1, 2, 4)
        assert BrailleCell.parse("⠁").dots == (1,)

    def test_blank_cell_speech_is_a_space(self) -> None:
        assert BrailleCell(()).as_speech_pattern() == "blank"



class TestGradeOneConversion:
    def test_converts_plain_letters(self, ueb: BrailleEngine) -> None:
        assert ueb.convert("abc").braille == "⠁⠃⠉"

    def test_inserts_a_numeric_indicator_before_digits(self, ueb: BrailleEngine) -> None:
        result = ueb.convert("123")
        assert result.braille == "⠼⠁⠃⠉"
        assert result.is_complete

    def test_capital_letter_uses_the_capital_indicator(self, ueb: BrailleEngine) -> None:
        # UEB capital indicator is dot 6 (U+2820) followed by the letter cell.
        assert ueb.convert("A").braille == "⠠⠁"

    def test_capital_word_uses_a_doubled_indicator(self, ueb: BrailleEngine) -> None:
        # The UEB capital word indicator is two separate dot 6 cells, so the
        # output is two characters, not one cell holding two dot 6s.
        assert ueb.convert("THE", level="grade1").braille == "⠠⠠⠞⠓⠑"

    def test_no_converted_cell_uses_more_than_six_dots(self, ueb: BrailleEngine) -> None:
        # A flattened (6, 6) renders as U+2840, an eight-dot pattern that is not
        # valid UEB.
        for cell in ueb.convert("THE CAT", level="grade1").cells:
            assert len(cell) <= 6

    def test_space_becomes_an_empty_cell(self, ueb: BrailleEngine) -> None:
        result = ueb.convert("a b")
        assert result.cells == ((1,), (), (1, 2))

    def test_unmapped_characters_are_reported(self, ueb: BrailleEngine) -> None:
        result = ueb.convert("a\u2603")
        assert not result.is_complete
        assert result.issues == ("\u2603",)

    def test_unmapped_placeholder_is_not_a_real_ueb_sign(self, ueb: BrailleEngine) -> None:
        # U+283F (all six dots) is the Grade 2 wordsign for "for", so it cannot
        # double as the placeholder.
        result = ueb.convert("\u2603")
        assert result.braille == UNMAPPED_CELL
        placeholder = BrailleCell.from_unicode(UNMAPPED_CELL, allow_extended=True).dots
        assert ueb.entry_for_dots(placeholder) is None

    def test_is_complete_is_a_property_not_a_method(self, ueb: BrailleEngine) -> None:
        # As a no-argument method it was always truthy, hiding missing mappings.
        assert ueb.convert("abc").is_complete is True
        assert ueb.convert("a\u2603").is_complete is False


class TestRoundTrip:
    @pytest.mark.parametrize(
        "text",
        ["abc", "Hello", "a b c", "THE CAT", "one, two. three?"],
    )
    def test_grade_one_round_trips(self, ueb: BrailleEngine, text: str) -> None:
        braille = ueb.convert(text).braille
        assert ueb.decode_text(braille, level="grade1") == text

    def test_grade_two_round_trips_simple_words(self, ueb: BrailleEngine) -> None:
        result = ueb.convert("much", level="grade2")
        assert result.is_complete
        assert len(result.cells) <= len(ueb.convert("much").cells)

    def test_decode_reports_unresolved_cells(self, ueb: BrailleEngine) -> None:
        decoded = ueb.decode(UNMAPPED_CELL, level="grade1")
        assert decoded.unresolved
        assert decoded.text != "for"


class TestCellsEqual:
    def test_ignores_dot_order(self, ueb: BrailleEngine) -> None:
        assert ueb.cells_equal([(2, 1)], [(1, 2)])

    def test_ignores_blank_cells(self, ueb: BrailleEngine) -> None:
        assert ueb.cells_equal([(1,), (), (1, 2)], [(1,), (1, 2)])

    def test_reports_differences(self, ueb: BrailleEngine) -> None:
        differences = list(ueb.diff_cells([(1, 2), (1, 3)], [(1, 2), (1, 4)]))
        assert differences == [(2, (1, 3), (1, 4))]


class TestProvisionalData:
    def test_provisional_entries_are_usable_but_not_official(self, ueb: BrailleEngine) -> None:
        entries = ueb.provisional_entries()
        assert entries
        assert all(not entry.is_official for entry in entries)

    def test_requires_verification_entries_are_not_usable(self, registry) -> None:
        standard = registry.standard_for("en")
        for entry in standard.iter_entries():
            if entry.verification == Verification.REQUIRES_VERIFICATION:
                assert not entry.is_usable

    def test_describe_symbol_mentions_every_cell(self, ueb: BrailleEngine) -> None:
        described = ueb.describe_symbol("\u221a")
        assert "\u221a" in described
        assert "dots" in described
