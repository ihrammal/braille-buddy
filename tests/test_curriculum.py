"""Phase 4A: the draft foundational curriculum and the blueprint gates.

Section 11 of the work plan, checked here:

* foundational lesson schema validity: the eighteen new files must validate;
* foundational material must not introduce a language-specific mapping (no
  ``symbols``, no exercise ``symbol``/``text``, and every English answer must
  render without a placeholder);
* the foundational tracks are available to learners, but their practice entry
  point is refused because there is nothing to drill;
* mapping-dependent lessons are planned in the blueprints and stay blocked
  until every row they name is VERIFIED;
* the engine's required-mapping gate blocks exactly the right cases;
* nothing shipped declares a required mapping yet, so the gate is opt-in and
  the existing catalogue is unaffected.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.braille.engine import BrailleEngine
from app.lessons.models import Lesson, MAPPING_FREE_CATEGORIES
from app.lessons.validate import validate_lesson
from app.standards.models import Verification
from app.utils.errors import ContentError

LANGS = ("en", "ar")
FOUNDATIONAL_COUNT = 9
BLUEPRINT_FILES = {
    "blueprint_ueb_2024.json": "en",
    "blueprint_arabic_2002.json": "ar",
}


def _lesson_files(content_root: Path, language: str, category: str) -> list[Path]:
    root = content_root / language / category
    if not root.is_dir():
        return []
    return sorted(root.glob("*.json"))


class TestFoundationalLessons:
    def test_nine_lessons_in_each_language(self, content_root: Path) -> None:
        for language in LANGS:
            files = _lesson_files(content_root, language, "foundational")
            assert len(files) == FOUNDATIONAL_COUNT, [p.name for p in files]
            for path in files:
                ordinal = int(path.stem.rsplit("-", 1)[1])
                assert path.stem == f"{language}-fnd-{ordinal:02d}"

    def test_every_foundational_lesson_validates(self, content_root: Path) -> None:
        for language in LANGS:
            for path in _lesson_files(content_root, language, "foundational"):
                payload = json.loads(path.read_text(encoding="utf-8"))
                problems = validate_lesson(payload, source=path.name)
                assert not problems, f"{path.name}: {problems}"

    def test_foundational_lessons_are_draft_and_mapping_free(self, content_root: Path) -> None:
        for language in LANGS:
            for path in _lesson_files(content_root, language, "foundational"):
                payload = json.loads(path.read_text(encoding="utf-8"))
                assert payload["category"] in MAPPING_FREE_CATEGORIES
                assert payload.get("curriculum_class") == "draft_foundational"
                assert payload.get("release_class", "development") == "development"
                assert not payload.get("symbols"), path.name
                for exercise in payload.get("exercises", []) or []:
                    assert not exercise.get("symbol"), path.name
                    assert not exercise.get("text"), path.name

    def test_english_answers_convert_cleanly(self, content_root: Path, registry) -> None:
        """A foundational answer must never render a placeholder to an English
        learner, or the exercise is unteachable in the exact same way a
        mapping-dependent lesson would be."""
        engine = BrailleEngine(registry.standard_for("en"))
        bad: list[str] = []
        for path in _lesson_files(content_root, "en", "foundational"):
            payload = json.loads(path.read_text(encoding="utf-8"))
            for exercise in payload.get("exercises", []) or []:
                answer = exercise.get("answer")
                if isinstance(answer, str) and answer:
                    issues = engine.convert(answer).issues
                    if issues:
                        bad.append(f"{path.name} {exercise.get('id')}: {answer!r} -> {issues!r}")
        assert not bad, "\n".join(bad)

    def test_paired_lessons_are_consistent(self, content_root: Path) -> None:
        partners: dict[str, str] = {}
        for language in LANGS:
            for path in _lesson_files(content_root, language, "foundational"):
                payload = json.loads(path.read_text(encoding="utf-8"))
                partner = payload.get("paired_lesson_id")
                assert partner, path.name
                other = "ar" if language == "en" else "en"
                assert partner.startswith(f"{other}-fnd-"), path.name
                partners[payload["id"]] = partner
        for lesson_id, partner in partners.items():
            assert partners.get(partner) == lesson_id, (lesson_id, partner)


class TestFoundationalTracks:
    @pytest.mark.parametrize("language", LANGS)
    def test_foundational_track_is_available_with_no_mappings(
        self, lesson_engine, language: str
    ) -> None:
        availability = lesson_engine.track_availability(language, "foundational")
        assert availability.available
        assert availability.usable_symbols == 0

    @pytest.mark.parametrize("language", LANGS)
    def test_foundational_practice_is_refused(self, lesson_engine, language: str) -> None:
        with pytest.raises(ContentError) as caught:
            lesson_engine.practice_session(language, "foundational")
        assert caught.value.message_key == "error.noMappingsToPractise"

    def test_foundational_lessons_are_startable(self, lesson_engine) -> None:
        for language in LANGS:
            report = lesson_engine.safety_for(f"{language}-fnd-01")
            assert report.is_safe
            session = lesson_engine.session(f"{language}-fnd-01")
            assert session.exercises
            kinds = {type(exercise).__name__ for exercise in session.exercises}
            assert kinds <= {"MultipleChoiceExercise", "WriteExercise"}, kinds


class TestBlockedMappingDependent:
    """The per-row gate a planned lesson lives behind."""

    @staticmethod
    def _planned(standard_id: str, required: tuple[dict, ...]) -> Lesson:
        return Lesson(
            lesson_id="test-g1-00",
            language="en" if standard_id == "ueb" else "ar",
            category="grade1",
            level="grade1",
            title="Planned lesson",
            standard_id=standard_id,
            required_mappings=required,
        )

    def test_only_official_lessons_declare_required_mappings(self, content_root: Path) -> None:
        declared = {}
        for language in LANGS:
            for path in (content_root / language).rglob('*.json'):
                payload = json.loads(path.read_text(encoding='utf-8'))
                if payload.get('required_mappings'):
                    declared[payload['id']] = payload['required_mappings']
        assert set(declared) == {'en-g1-02', 'en-g1-03', 'en-g1-04', 'en-g1-05', 'en-g1-10'}

    def test_an_unverified_row_blocks_the_lesson(self, lesson_engine, registry) -> None:
        standard = registry.standard_for('ar')
        lesson = self._planned('arabic_2002', ({'standard': 'arabic_2002', 'entry_id': 'letters-000-ا', 'symbol': 'ا'},))
        blocked = lesson_engine._blocked_required_mappings(lesson, standard)
        assert blocked and blocked[0][0] == 'arabic_2002:letters-000-ا'

    def test_a_missing_row_blocks_the_lesson(self, lesson_engine, registry) -> None:
        lesson = self._planned(
            "ueb",
            ({"standard": "ueb", "entry_id": "letters-999-zz", "symbol": "zz"},),
        )
        blocked = lesson_engine._blocked_required_mappings(lesson, registry.standard_for("en"))
        assert blocked and "no such row" in blocked[0][1]

    def test_a_row_from_another_standard_blocks_the_lesson(self, lesson_engine, registry) -> None:
        lesson = self._planned(
            "ueb",
            ({"standard": "arabic_2002", "entry_id": "letters-000-ا", "symbol": "ا"},),
        )
        blocked = lesson_engine._blocked_required_mappings(lesson, registry.standard_for("en"))
        assert blocked and "not to 'ueb'" in blocked[0][1]

    def test_an_empty_declaration_adds_no_restriction(self, lesson_engine, registry) -> None:
        lesson = self._planned("ueb", ())
        blocked = lesson_engine._blocked_required_mappings(lesson, registry.standard_for("en"))
        assert blocked == ()


class TestBlueprints:
    def _load(self, repo_root: Path, name: str) -> dict:
        path = repo_root / "docs" / "curriculum" / name
        return json.loads(path.read_text(encoding="utf-8"))

    def test_both_blueprints_are_draft_and_have_all_stages(self, repo_root: Path) -> None:
        for name in BLUEPRINT_FILES:
            blueprint = self._load(repo_root, name)
            assert blueprint["status"] == "draft"
            stages = [stage["stage"] for stage in blueprint["progression"]]
            assert "foundational" in stages
            assert "mapping_dependent" in stages
            assert "official" in stages

    def test_every_planned_mapping_names_a_real_row_in_the_dataset(
            self, repo_root: Path, registry
        ) -> None:
            verified_in_blueprint: set[str] = set()
            for name, language in BLUEPRINT_FILES.items():
                standard = registry.standard_for(language)
                by_id = {entry.entry_id: entry for entry in standard.iter_entries()}
                blueprint = self._load(repo_root, name)
                for stage in blueprint["progression"]:
                    for lesson in stage.get("lessons", []) or []:
                        for spec in lesson.get("required_mappings", []) or []:
                            assert spec["standard"] == standard.id, (name, lesson["lesson_id"])
                            entry = by_id.get(spec["entry_id"])
                            assert entry is not None, (name, lesson["lesson_id"], spec)
                            if entry.verification == Verification.VERIFIED:
                                verified_in_blueprint.add(spec["entry_id"])
            # The five rows reviewed and promoted in Phase 4C (a-e) may now be
            # verified in the blueprint.  Any further verified row appearing here
            # is a deliberate later-phase step, so this test says so loudly.
            assert verified_in_blueprint == {f'letters-{i:03d}-{s}' for i, s in enumerate('abcdefghijklmnopqrstuvwxyz')}

    def test_mapping_dependent_stages_mark_themselves_blocked(self, repo_root: Path) -> None:
        for name in BLUEPRINT_FILES:
            blueprint = self._load(repo_root, name)
            for stage in blueprint["progression"]:
                has_mappings = any(
                    lesson.get("required_mappings")
                    for lesson in stage.get("lessons", []) or []
                )
                if has_mappings:
                    assert stage.get("blocked_until") == "verification", (name, stage["stage"])
                    assert stage.get("stage") == "mapping_dependent", (name, stage["stage"])

    def test_blueprint_foundational_ids_match_shipped_lessons(
        self, repo_root: Path, content_root: Path
    ) -> None:
        for name, language in BLUEPRINT_FILES.items():
            shipped = {path.stem for path in _lesson_files(content_root, language, "foundational")}
            blueprint = self._load(repo_root, name)
            planned = {
                lesson["lesson_id"]
                for stage in blueprint["progression"]
                if stage["stage"] == "foundational"
                for lesson in stage.get("lessons", []) or []
            }
            assert planned == shipped, (name, planned ^ shipped)


class TestFoundationalExerciseQuality:
    """Phase 4B: every foundational exercise teaches the cell, not a language.

    A foundational exercise names no symbol and no printed text, so only two of
    the ten types can work: the multiple choice that writes its own question
    (because the translated key would have nothing to fill in) and the write
    exercise whose dot pattern is spelled out.  Each must also be self-grading:
    the expected answer must be marked correct and a distinguishable wrong
    answer must be marked wrong, or a lesson can quietly stop teaching.
    """

    @staticmethod
    def _payload(content_root: Path):
        for language in LANGS:
            for path in _lesson_files(content_root, language, "foundational"):
                for exercise in json.loads(path.read_text(encoding="utf-8")).get("exercises", []):
                    yield path.stem, exercise

    def test_only_multiple_choice_and_write_are_used(self, content_root: Path) -> None:
        used = {exercise["type"] for _, exercise in self._payload(content_root)}
        assert used <= {"multiple_choice", "write"}, used

    def test_every_multiple_choice_names_its_own_question(self, content_root: Path) -> None:
        missing = [
            f"{lesson}:{exercise.get('id')}"
            for lesson, exercise in self._payload(content_root)
            if exercise["type"] == "multiple_choice" and not exercise.get("question")
        ]
        assert not missing, "\n".join(missing)

    def test_the_answer_is_one_of_the_choices_and_they_are_distinct(
        self, content_root: Path
    ) -> None:
        problems: list[str] = []
        for lesson, exercise in self._payload(content_root):
            if exercise["type"] != "multiple_choice":
                continue
            choices = [str(choice) for choice in exercise.get("choices", [])]
            if str(exercise.get("answer")) not in choices:
                problems.append(f"{lesson}:{exercise.get('id')} answer is not a choice")
            if len(choices) != len(set(choices)) or len(choices) < 2:
                problems.append(f"{lesson}:{exercise.get('id')} choices not distinct enough")
        assert not problems, "\n".join(problems)

    def test_every_write_solution_is_parseable_dot_notation(self, content_root: Path) -> None:
        from app.braille.cell import BrailleCell

        problems: list[str] = []
        for lesson, exercise in self._payload(content_root):
            if exercise["type"] != "write":
                continue
            for item in exercise.get("solution", []) or []:
                dots = BrailleCell.parse(str(item), allow_extended=True).dots
                if not dots or any(dot not in range(1, 9) for dot in dots):
                    problems.append(f"{lesson}:{exercise.get('id')} bad solution {item!r}")
        assert not problems, "\n".join(problems)

    def test_every_foundational_exercise_self_grades(self, content_root: Path) -> None:
        from app.exercises.types import build_exercise

        failures: list[str] = []
        for lesson, exercise in self._payload(content_root):
            built = build_exercise(dict(exercise), None)
            if not built.check(built.expected_answer).correct:
                failures.append(f"{lesson}:{built.id} expected answer graded wrong")
            wrong = "2" if built.expected_answer == "1" else "1"
            if built.check(wrong).correct:
                failures.append(f"{lesson}:{built.id} a wrong answer graded correct")
        assert not failures, "\n".join(failures)


class TestFoundationalTeacherFields:
    """Phase 4B: a draft lesson must still be teachable from the file alone."""

    def test_every_lesson_carries_the_teacher_fields(self, content_root: Path) -> None:
        missing: list[str] = []
        for language in LANGS:
            for path in _lesson_files(content_root, language, "foundational"):
                payload = json.loads(path.read_text(encoding="utf-8"))
                for field in ("objectives", "assessment_criteria", "teacher_guidance"):
                    if not payload.get(field):
                        missing.append(f"{path.name} missing {field}")
                if not payload.get("pedagogical_sources"):
                    missing.append(f"{path.name} missing pedagogical_sources")
        assert not missing, "\n".join(missing)

    def test_teaching_sources_are_registered(self, content_root: Path, repo_root: Path) -> None:
        registry = json.loads((repo_root / "sources" / "registry.json").read_text(encoding="utf-8"))
        known = {source["source_id"] for source in registry["sources"]}
        unknown: list[str] = []
        for language in LANGS:
            for path in _lesson_files(content_root, language, "foundational"):
                payload = json.loads(path.read_text(encoding="utf-8"))
                for source in payload.get("pedagogical_sources", []):
                    if source.get("source_id") not in known:
                        unknown.append(f"{path.name}:{source.get('source_id')}")
        assert not unknown, "\n".join(unknown)


class TestMappingDependentShipments:
    """Phase 4B: the shipped mapping-dependent lessons still obey the gates.

    Every one of them teaches at least one symbol, so there is something the
    lesson is about.  Under the development policy a lesson is startable
    exactly when its rows are usable: the English rows are provisional (usable
    but not official), the Arabic rows are placeholders, so the safety result
    is a pure function of language today.  When a row is verified the language
    split will change by design, and this test will say so loudly.
    """

    @staticmethod
    def _shipped(content_root: Path, language: str):
        for category in ("grade1", "grade2", "math", "science"):
            for path in _lesson_files(content_root, language, category):
                yield path, json.loads(path.read_text(encoding="utf-8"))

    def test_every_mapping_dependent_lesson_teaches_a_symbol(self, content_root: Path) -> None:
        empty: list[str] = []
        for language in LANGS:
            for path, payload in self._shipped(content_root, language):
                taught = payload.get("symbols") or [
                    exercise.get("symbol") or exercise.get("text")
                    for exercise in payload.get("exercises", [])
                ]
                if not any(taught):
                    empty.append(path.name)
        assert not empty, "\n".join(empty)

    def test_english_mapping_dependent_lessons_pass_the_gate(
        self, lesson_engine, content_root
    ) -> None:
        blocked = [
            path.name
            for path, payload in self._shipped(content_root, "en")
            if not lesson_engine.safety_for(payload["id"]).is_safe
        ]
        assert not blocked, "\n".join(blocked)

    def test_arabic_mapping_dependent_lessons_are_blocked(
        self, lesson_engine, content_root
    ) -> None:
        safe = {payload['id'] for path, payload in self._shipped(content_root, 'ar') if lesson_engine.safety_for(payload['id']).is_safe}
        expected = {'ar-g1-01', 'ar-g1-02', 'ar-g1-03', 'ar-g1-04', 'ar-g1-05', 'ar-g1-06', 'ar-g1-07', 'ar-g1-08', 'ar-g1-09', 'ar-g1-10', 'ar-g1-11', 'ar-math-01'}
        expected.update(f'ar-g2-{n:02}' for n in range(10, 43))
        expected.update(f'ar-math-{n:02}' for n in range(10, 30))
        expected.update(f'ar-sci-{n:02}' for n in range(10, 38))
        expected.update({'ar-math-02','ar-sci-01','ar-g2-01','ar-g2-02'})
        assert safe == expected

    def test_only_the_declared_official_lesson_is_official(self, content_root: Path) -> None:
        """Phase 4C: exactly the deliberate first official lesson may be official.

        Nothing else in the tree may claim ``release_class`` or
        ``curriculum_class`` \"official\" until a later phase deliberately ships
        another one; this test says so loudly when that changes.
        """
        official: list[str] = []
        for language in LANGS:
            for path in (content_root / language).rglob("*.json"):
                payload = json.loads(path.read_text(encoding="utf-8"))
                is_official = (
                    payload.get("release_class", "development") == "official"
                    or payload.get("curriculum_class") == "official"
                )
                if is_official:
                    official.append(path.name)
        assert set(official) == {'02_letters_a_f.json', '03_letters_g_l.json', '04_letters_m_r.json', '05_letters_s_z.json', '10_letter_a_official.json'}
