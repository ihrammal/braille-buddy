"""The Nemeth Code 2022 track: data, lessons, exam gate and certificate."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.test_window import context  # noqa: F401 - pytest fixture


@pytest.fixture()
def nemeth(registry):
    return registry.standard_for("nemeth")


def test_nemeth_is_its_own_learning_track(registry):
    assert registry.standard_id_for("nemeth") == "nemeth"
    # Nemeth never replaces UEB for English.
    assert registry.standard_id_for("en") == "ueb"


def test_every_row_is_verified_from_the_signed_sheet_and_cites_the_2022_rulebook(nemeth):
    rows = list(nemeth.iter_entries())
    assert len(rows) == 120
    for row in rows:
        assert str(getattr(row.verification, "value", row.verification)) == "verified", row.entry_id
        records = row.source_records
        assert records and records[0].source_id == "nemeth_code_2022", row.entry_id
        assert "PDF p." in records[0].page_or_section, row.entry_id
        assert records[0].verified_by == "iman" and records[0].verification_date == "2026-12-13", row.entry_id
        assert "iman-2026-12-13/nemeth_2022_review_sheet.txt" in records[0].notes, row.entry_id


def test_every_nemeth_explanation_has_arabic(context):  # noqa: F811
    engine = context.lesson_engine
    for entry in engine.lessons("nemeth", "math"):
        lesson = engine.session(entry.lesson_id).lesson
        assert lesson.sections, entry.lesson_id
        for section in lesson.sections:
            assert section.body and section.body_ar and section.title_ar, (entry.lesson_id, section.title)
            assert any("\u0600" <= ch <= "\u06ff" for ch in section.body_ar), section.title


def test_arabic_explanation_shows_only_with_the_arabic_interface(qapp, context):  # noqa: F811
    from app.config.i18n import set_translator
    from tests.test_window import MainWindow

    window = MainWindow(context)
    window._screens["home"]._learn("nemeth")
    window._continue_lesson()
    screen = window._screens["lesson"]
    section = screen._session.current().section
    assert section is not None and section.body_ar
    assert section.body_ar not in screen._heading.text()
    context.translator = set_translator("ar")
    try:
        screen._show_text_step(screen._session.current())
        assert section.body in screen._heading.text()
        assert section.body_ar in screen._heading.text()
    finally:
        context.translator = set_translator("en")


def test_core_symbols_have_the_rulebook_cells(nemeth):
    expected = {
        "opening Nemeth Code indicator": ((4, 5, 6), (1, 4, 6)),
        "Nemeth Code terminator": ((4, 5, 6), (1, 5, 6)),
        "number": ((3, 4, 5, 6),),
        "1": ((2,),),
        "0": ((3, 5, 6),),
        "+": ((3, 4, 6),),
        "−": ((3, 6),),
        "=": ((4, 6), (1, 3)),
        "√": ((3, 4, 5),),
        "π": ((4, 6), (1, 2, 3, 4)),
    }
    for symbol, cells in expected.items():
        entry = nemeth.find(symbol)
        assert entry is not None, symbol
        assert tuple(tuple(c) for c in entry.cells) == cells, symbol


def test_every_nemeth_lesson_is_startable_and_assessable(context):  # noqa: F811
    engine = context.lesson_engine
    lessons = engine.lessons("nemeth", "math")
    assert len(lessons) == 12
    for entry in lessons:
        assert engine.safety_for(entry.lesson_id).is_safe, entry.lesson_id
        assert engine.session(entry.lesson_id).assessment_exercises, entry.lesson_id


def test_nemeth_exam_is_approved_and_waits_only_for_the_lessons(context,  # noqa: F811
                                                                  database, tmp_path, repo_root):
    from app.progress.exams import ExamService

    service = ExamService(database, context.lesson_engine, context.tracker,
                          repo_root / "assets/exam_policy.json")
    reason, plan = service.eligibility("nemeth", "math")
    # Approved on 13 December 2026; a new learner must still finish every lesson.
    assert reason == "exam.lessonsIncomplete"
    assert plan is not None and len(plan.lesson_ids) == 12


def test_nemeth_certificate_names_the_course():
    from app.progress.certificates import certificate_html

    html = certificate_html(dict(language="nemeth", category="math", learner_name="Test",
                                 correct=9, total=10, classification="excellent",
                                 issued_at="2026-12-01", course_version="1", issuer_name="I",
                                 issuer_title="T", id="x"))
    assert "Nemeth Braille Code for Mathematics" in html
    assert 'lang="en"' in html


def test_generated_files_are_current(repo_root):
    result = subprocess.run([sys.executable, str(repo_root / "scripts/build_nemeth_course.py"), "--check"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_learning_choices_include_nemeth(registry):
    from app.ui.screens.base import learning_language_choices

    codes = [code for code, _name in learning_language_choices(registry)]
    assert codes == ["en", "ar", "nemeth"]


def test_choosing_nemeth_moves_to_a_level_it_has(qapp, context):  # noqa: F811
    from tests.test_window import MainWindow

    window = MainWindow(context)
    context.settings.set("learning_category", "grade1")
    window._screens["home"]._learn("nemeth")
    assert context.category == "math"
    window._continue_lesson()
    assert window._screens["lesson"].has_session()
    assert window._screens["lesson"]._lesson_id.startswith("nm-math-")
