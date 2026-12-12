"""Regressions against the supplied UEB 2024 source examples, not old data."""
import pytest
from app.exercises.types import WriteExercise
from app.lessons.validate import validate_exercise


@pytest.mark.parametrize("text,expected", [
    ("3 + 4 = 7", "⠼⠉ ⠐⠖ ⠼⠙ ⠐⠶ ⠼⠛"),
    ("7−5 = 2", "⠼⠛⠐⠤⠼⠑ ⠐⠶ ⠼⠃"),
    ("8 ÷ 2", "⠼⠓ ⠐⠌ ⠼⠃"),
    ("6 × 7", "⠼⠋ ⠐⠦ ⠼⠛"),
    ("50%", "⠼⠑⠚⠨⠴"),
    ("3/8", "⠼⠉⠸⠌⠼⠓"),
    ("(7)", "⠐⠣⠼⠛⠐⠜"),
    ("π", "⠨⠏"),
    ("α", "⠨⠁"),
    ("H₂O", "⠠⠓⠰⠢⠼⠃⠠⠕"),
    ("CO₂", "⠠⠉⠠⠕⠰⠢⠼⠃"),
    ("NaCl", "⠠⠝⠁⠠⠉⠇"),
    ("√9", "⠰⠩⠼⠊⠬"),
    ("m²", "⠍⠰⠔⠼⠃"),
    ("H₁₂O", "⠠⠓⠰⠢⠼⠁⠃⠠⠕"),
    ("Na₂SO₄", "⠠⠝⠁⠰⠢⠼⠃⠠⠎⠠⠕⠰⠢⠼⠙"),
    ("m¹²", "⠍⠰⠔⠼⠁⠃"),
    ("√9 = 3", "⠰⠩⠼⠊⠬ ⠐⠶ ⠼⠉"),
    (".7", "⠼⠲⠛"),
    ("3b", "⠼⠉⠰⠃"),
    ("3B", "⠼⠉⠠⠃"),
    ("3m", "⠼⠉⠍"),
    ("4.b", "⠼⠙⠲⠰⠃"),
    ("report3.doc", "⠗⠑⠏⠕⠗⠞⠼⠉⠲⠰⠙⠕⠉"),
])
def test_source_notation_is_complete_and_round_trips(ueb, text, expected):
    result = ueb.convert(text)
    assert result.is_complete
    assert result.braille == expected
    assert ueb.decode_text(expected) == text


@pytest.mark.parametrize("text", ["3.5", "1,000", "0.75", "12.5%"])
def test_decimal_and_comma_do_not_end_numeric_mode(ueb, text):
    assert ueb.decode_text(ueb.braille_for(text)) == text


def test_greek_and_chemical_symbols_do_not_contract(ueb):
    assert ueb.braille_for("π", level="grade2") == "⠨⠏"
    assert ueb.braille_for("H₂O", level="grade2") == "⠠⠓⠰⠢⠼⠃⠠⠕"
    assert ueb.braille_for("4th", level="grade2") == "⠼⠙⠞⠓"


def test_unsupported_radical_structure_is_reported(ueb):
    assert not ueb.convert("√(9 + 4)").is_complete


@pytest.mark.parametrize("text", ["5 + 2", "A", "H₂O"])
def test_complete_writing_rejects_missing_indicators(ueb, text):
    exercise = WriteExercise({"type": "write", "text": text, "include_indicators": True}, ueb)
    assert exercise.solution_cells() == ueb.convert(text).cells
    assert exercise.check(exercise.expected_answer).correct
    assert not exercise.check(ueb.convert_characters(text)).correct
    assert exercise.question_key == "exercise.write.writeFullBraille"


def test_indicator_option_is_not_a_truthy_string():
    assert validate_exercise({"id": "bad", "type": "write", "text": "A", "include_indicators": "false"})


def test_verified_notation_carries_a_citation(registry):
    """A verified notation row must name the publication it was checked against.

    These rows started life as source-transcribed drafts, which may never claim
    verification.  Human review has since approved them, and that is the only
    road from draft to verified, so the guard is now about the evidence rather
    than the status: nothing is verified unless someone can audit it.
    """
    standard = registry.standard_for("en")
    for table in ("numbers", "punctuation", "math", "science"):
        for row in standard.table(table):
            if row.verification != "verified":
                continue
            assert row.source_records, (
                f"{row.symbol!r} claims verification without naming a source"
            )
            assert all(
                record.source_id and record.page_or_section
                for record in row.source_records
            ), f"{row.symbol!r} cites a source without a page or section"
