"""Phase 4C: the UEB foundational mapping verification pipeline, machine side.

Sections 12, 15 and 16 of the work plan, checked here in the deferred areas a
human still must complete:

* an official mapping-dependent lesson must declare its ``required_mappings``
  row by row — rejected at validation time and kept closed by the engine;
* every non-verified standard state blocks a declared required mapping, and a
  mixed VERIFIED/non-VERIFIED declaration stays blocked until the last row is
  VERIFIED;
* the promotion CLI resolves the review queue's dataset row id
  (``letters-000-a``) instead of the ``standard/table/symbol`` spelling, so a
  genuine human APPROVE recorded by the review tool is actually seen;
* the promoted row is persisted back into its dataset table file, one row,
  atomically staged, and nothing is written on refusal;
* the citation gates fire for a missing reviewer, a missing date and a missing
  source location.

Nothing in this module writes to the repository: promotion persistence runs
against a temporary payload, and the CLI resolution reads the real dataset
without modifying it.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from app.lessons.models import Lesson
from app.lessons.validate import validate_lesson
from app.standards.models import SymbolEntry, Verification
from app.standards.promotion import (
    PromotionRequest,
    apply_promotion,
    evaluate_promotion,
)
from app.standards.registry import StandardRegistry
from app.standards.review_decisions import ReviewLog, ReviewRecord
from app.standards.sources import SourceRegistry
from app.utils.errors import StandardsDataError

REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY = REPO_ROOT / "sources" / "registry.json"
UEB_LETTERS = REPO_ROOT / "standards" / "ueb" / "letters.json"


# --------------------------------------------------------------------------
# fixtures
# --------------------------------------------------------------------------


@pytest.fixture
def registry() -> SourceRegistry:
    """The real source registry (unlike conftest's StandardRegistry fixture)."""
    return SourceRegistry.load(REGISTRY)


@pytest.fixture
def standards_registry(standards_root: Path) -> StandardRegistry:
    return StandardRegistry(standards_root)


def _load_cli():
    """Import ``scripts/promote_verified.py`` without running its main()."""
    path = REPO_ROOT / "scripts" / "promote_verified.py"
    spec = importlib.util.spec_from_file_location("promote_verified_4c", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _row(entry_id: str, verification: str = Verification.PROVISIONAL) -> SymbolEntry:
    return SymbolEntry(
        symbol=entry_id.rsplit("-", 1)[-1],
        cells=((1,),),
        entry_id=entry_id,
        verification=verification,
    )


class _StubStandard:
    """The narrow slice of a Standard that the engine's mapping gate needs."""

    def __init__(self, entries, standard_id: str = "ueb") -> None:
        self.id = standard_id
        self._entries = entries

    def iter_entries(self):
        return iter(self._entries)


def _lesson(category: str = "grade1", release: str = "development", required=()):
    return Lesson(
        lesson_id="en-4c-test",
        language="en",
        category=category,
        level=category,
        title="Phase 4C test lesson",
        release_class=release,
        required_mappings=required,
    )


def _approving_log(path: Path, entry_id: str, reviewer: str, review_date: str) -> ReviewLog:
    log = ReviewLog.load(path)
    log.record(
        ReviewRecord(
            entry_id=entry_id,
            standard="ueb",
            reviewed_value="dots [1]",
            source_id="ueb_rules_2024",
            source_location="4.1 English alphabet, printed p.45",
            reviewer=reviewer,
            review_date=review_date,
            review_method="VISUAL_READ_OF_PRIMARY_SOURCE",
            decision="APPROVE",
            notes="exact match",
        )
    )
    return log


# --------------------------------------------------------------------------
# section 12: an official lesson must declare what it teaches
# --------------------------------------------------------------------------


class TestOfficialLessonRequiresDeclaredMappings:
    def test_validation_refuses_an_official_lesson_that_names_no_rows(self, content_root: Path) -> None:
        payload = json.loads(
            (content_root / "en" / "grade1" / "02_letters_a_f.json").read_text(encoding="utf-8")
        )
        payload["curriculum_class"] = "official"
        payload["release_class"] = "official"
        payload["required_mappings"] = []
        problems = validate_lesson(payload, source="en-4c-copy.json")
        assert any("required_mappings" in problem and "official" in problem for problem in problems)

    def test_validation_passes_an_official_lesson_that_names_its_rows(self, content_root: Path) -> None:
        payload = json.loads(
            (content_root / "en" / "grade1" / "02_letters_a_f.json").read_text(encoding="utf-8")
        )
        payload["curriculum_class"] = "official"
        payload["release_class"] = "official"
        payload["required_mappings"] = [
            {"standard": "ueb", "entry_id": "letters-000-a", "symbol": "a"},
            {"standard": "ueb", "entry_id": "letters-001-b", "symbol": "b"},
        ]
        problems = validate_lesson(payload, source="en-4c-copy.json")
        assert not any("required_mappings" in problem and "official" in problem for problem in problems)

    def test_validation_does_not_require_declarations_from_foundational_material(self, content_root: Path) -> None:
        path = sorted((content_root / "en" / "foundational").glob("*.json"))[0]
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["curriculum_class"] = "official"
        payload["release_class"] = "official"
        problems = validate_lesson(payload, source="en-4c-copy.json")
        assert not any("required_mappings" in problem and "official" in problem for problem in problems)

    def test_engine_refuses_an_official_mapping_dependent_lesson_with_no_rows(self, lesson_engine) -> None:
        lesson = _lesson(category="grade1", release="official")
        reason = lesson_engine._official_declaration_block(lesson)
        assert reason is not None and "required_mappings" in reason

    def test_engine_accepts_an_official_lesson_that_declares_rows(self, lesson_engine) -> None:
        lesson = _lesson(
            category="grade1",
            release="official",
            required=({"standard": "ueb", "entry_id": "letters-000-a", "symbol": "a"},),
        )
        assert lesson_engine._official_declaration_block(lesson) is None

    def test_engine_does_not_require_declarations_from_foundational_material(self, lesson_engine) -> None:
        assert lesson_engine._official_declaration_block(
            _lesson(category="foundational", release="official")
        ) is None

    def test_engine_does_not_apply_the_rule_to_development_lessons(self, lesson_engine) -> None:
        assert lesson_engine._official_declaration_block(_lesson(category="grade1")) is None


# --------------------------------------------------------------------------
# section 12: the required-mapping gate rejects every non-verified state
# --------------------------------------------------------------------------


class TestRequiredMappingStateGate:
    @pytest.mark.parametrize(
        "verification",
        [Verification.PROVISIONAL, Verification.PLACEHOLDER, Verification.CONFLICTING,
         Verification.DEPRECATED],
    )
    def test_any_non_verified_state_blocks_the_declared_row(
        self, lesson_engine, verification: str
    ) -> None:
        standard = _StubStandard([_row("letters-000-a", verification)])
        lesson = _lesson(
            "grade1",
            "development",
            ({"standard": "ueb", "entry_id": "letters-000-a", "symbol": "a"},),
        )
        blocked = lesson_engine._blocked_required_mappings(lesson, standard)
        assert blocked, f"{verification} must block a declared row"
        assert blocked[0][0] == "ueb:letters-000-a"
        assert f"row is {verification}" in blocked[0][1]

    def test_a_fully_verified_declaration_is_not_blocked(self, lesson_engine) -> None:
        standard = _StubStandard([_row("letters-000-a", Verification.VERIFIED)])
        lesson = _lesson(
            "grade1",
            "development",
            ({"standard": "ueb", "entry_id": "letters-000-a", "symbol": "a"},),
        )
        assert lesson_engine._blocked_required_mappings(lesson, standard) == ()

    def test_mixed_verified_and_unverified_stays_blocked(self, lesson_engine) -> None:
        """One unverified row among several verified ones keeps the whole
        declaration blocked: the lesson can only start when every named row is
        VERIFIED, and the report names exactly the rows still missing."""
        standard = _StubStandard(
            [
                _row("letters-000-a", Verification.VERIFIED),
                _row("letters-001-b", Verification.PROVISIONAL),
            ]
        )
        lesson = _lesson(
            "grade1",
            "development",
            (
                {"standard": "ueb", "entry_id": "letters-000-a", "symbol": "a"},
                {"standard": "ueb", "entry_id": "letters-001-b", "symbol": "b"},
            ),
        )
        blocked = lesson_engine._blocked_required_mappings(lesson, standard)
        assert [label for label, _ in blocked] == ["ueb:letters-001-b"]

    def test_real_placeholder_and_conflict_rows_also_block(self, lesson_engine, standards_registry) -> None:
        """The state matrix above uses stubs; this one proves the same gate
        fires against actual rows in the shipped dataset."""
        standard = standards_registry.standard_for("en")
        by_id = {entry.entry_id: entry for entry in standard.iter_entries()}
        placeholder = next(
            entry for entry in by_id.values() if entry.verification == Verification.PLACEHOLDER
        )
        conflict = next(
            entry for entry in by_id.values() if entry.verification == Verification.CONFLICTING
        )
        for entry in (placeholder, conflict):
            lesson = _lesson(
                "grade1",
                "development",
                ({"standard": "ueb", "entry_id": entry.entry_id, "symbol": entry.symbol},),
            )
            blocked = lesson_engine._blocked_required_mappings(lesson, standard)
            assert blocked, entry.entry_id
            assert f"row is {entry.verification}" in blocked[0][1]


# --------------------------------------------------------------------------
# section 15: the promotion CLI speaks the review queue's row-id vocabulary
# --------------------------------------------------------------------------


class TestPromotionCliBranchUsesQueueRowIds:
    def test_loading_ueb_letters_a_yields_the_queue_row_id(self) -> None:
        cli = _load_cli()
        entry, table_path = cli._load_entry("ueb", "letters", "a")
        assert entry.entry_id == "letters-000-a"
        assert Path(table_path).resolve() == UEB_LETTERS.resolve()

    def test_a_genuine_approve_under_the_row_id_passes_every_gate(self, tmp_path: Path, registry) -> None:
        """The end-to-end shape of a real human review: decide in the queue,
        then promote.  The approval is recorded under ``letters-000-a`` and the
        CLI (using the loaded row's own id) sees it."""
        cli = _load_cli()
        entry, _ = cli._load_entry("ueb", "letters", "a")
        review_date = date.today().isoformat()
        log = _approving_log(tmp_path / "records.json", "letters-000-a", "A. Reviewer", review_date)
        request = PromotionRequest(
            entry_id=entry.entry_id,
            source_id="ueb_rules_2024",
            source_location="4.1 English alphabet, printed p.45",
            verified_by="A. Reviewer",
            verification_date=review_date,
            standard_id="ueb",
            review_status="REVIEWED",
        )
        outcome = evaluate_promotion(request, registry, entry, log)
        assert outcome.approved, outcome.describe()
        assert "review_decision_approved" not in outcome.failures

    def test_the_old_cli_spelling_would_not_find_the_approval(self, tmp_path: Path, registry) -> None:
        """Documenting why the bridge matters: the approval is keyed to the row
        id, so a request under ``ueb/letters/a`` misses it even though the
        same human, source and date are named."""
        cli = _load_cli()
        entry, _ = cli._load_entry("ueb", "letters", "a")
        review_date = date.today().isoformat()
        log = _approving_log(tmp_path / "records.json", "letters-000-a", "A. Reviewer", review_date)
        request = PromotionRequest(
            entry_id="ueb/letters/a",
            source_id="ueb_rules_2024",
            source_location="4.1 English alphabet, printed p.45",
            verified_by="A. Reviewer",
            verification_date=review_date,
            standard_id="ueb",
            review_status="REVIEWED",
        )
        outcome = evaluate_promotion(request, registry, entry, log)
        assert not outcome.approved
        assert "review_decision_approved" in outcome.failures


# --------------------------------------------------------------------------
# section 15: a refusal persists nothing and a success persists one row
# --------------------------------------------------------------------------


class TestPromotionPersistence:
    def _payload(self) -> dict:
        with UEB_LETTERS.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        return {
            "table": payload.get("table", "letters"),
            "revision": payload.get("revision", ""),
            "notes": "Phase 4C persistence fixture",
            "symbols": [
                {
                    "id": "letters-000-a",
                    "symbol": "a",
                    "verification": Verification.PROVISIONAL,
                    "dot_numbers": [1],
                },
                {
                    "id": "letters-001-b",
                    "symbol": "b",
                    "verification": Verification.PROVISIONAL,
                    "dot_numbers": [1, 2],
                },
            ],
        }

    def test_promoted_row_is_written_and_neighbours_are_untouched(self, tmp_path: Path, registry) -> None:
        cli = _load_cli()
        entry, _ = cli._load_entry("ueb", "letters", "a")
        review_date = date.today().isoformat()
        log = _approving_log(tmp_path / "records.json", "letters-000-a", "A. Reviewer", review_date)
        outcome = evaluate_promotion(
            PromotionRequest(
                entry_id=entry.entry_id,
                source_id="ueb_rules_2024",
                source_location="4.1 English alphabet, printed p.45",
                verified_by="A. Reviewer",
                verification_date=review_date,
                standard_id="ueb",
                review_status="REVIEWED",
            ),
            registry,
            entry,
            log,
        )
        promoted = apply_promotion(entry, outcome)

        table_path = tmp_path / "letters.json"
        table_path.write_text(
            json.dumps(self._payload(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        cli.write_promoted_entry(table_path, promoted)

        rewritten = json.loads(table_path.read_text(encoding="utf-8"))
        rows = {row["id"]: row for row in rewritten["symbols"]}
        assert rows["letters-000-a"]["verification"] == Verification.VERIFIED
        citation = rows["letters-000-a"]["source"][0]
        assert citation["page_or_section"] == "4.1 English alphabet, printed p.45"
        assert citation["verified_by"] == "A. Reviewer"
        assert rows["letters-001-b"]["verification"] == Verification.PROVISIONAL
        assert rows["letters-001-b"]["dot_numbers"] == [1, 2]

    def test_a_second_run_is_idempotent(self, tmp_path: Path, registry) -> None:
        cli = _load_cli()
        table_path = tmp_path / "letters.json"
        table_path.write_text(
            json.dumps(self._payload(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        promoted = _row("letters-000-a", Verification.VERIFIED)
        cli.write_promoted_entry(table_path, promoted)
        after_first = table_path.read_text(encoding="utf-8")
        cli.write_promoted_entry(table_path, promoted)
        assert table_path.read_text(encoding="utf-8") == after_first

    def test_a_foreign_row_id_writes_nothing(self, tmp_path: Path) -> None:
        cli = _load_cli()
        table_path = tmp_path / "letters.json"
        table_path.write_text(
            json.dumps(self._payload(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        before = table_path.read_text(encoding="utf-8")
        with pytest.raises(StandardsDataError):
            cli.write_promoted_entry(table_path, _row("letters-999-zz", Verification.VERIFIED))
        assert table_path.read_text(encoding="utf-8") == before

    def test_a_table_without_symbols_writes_nothing(self, tmp_path: Path) -> None:
        cli = _load_cli()
        table_path = tmp_path / "letters.json"
        table_path.write_text(json.dumps({"table": "letters"}), encoding="utf-8")
        with pytest.raises(StandardsDataError):
            cli.write_promoted_entry(table_path, _row("letters-000-a", Verification.VERIFIED))


# --------------------------------------------------------------------------
# section 12: the citation gates fire for missing fields, one at a time
# --------------------------------------------------------------------------


class TestMissingCitationFieldsRefuse:
    def _request(self, **overrides) -> PromotionRequest:
        base = dict(
            entry_id="letters-000-a",
            source_id="ueb_rules_2024",
            source_location="4.1 English alphabet, printed p.45",
            verified_by="A. Reviewer",
            verification_date="2026-09-30",
            standard_id="ueb",
            review_status="REVIEWED",
        )
        base.update(overrides)
        return PromotionRequest(**base)

    def test_a_missing_reviewer_is_refused(self, registry) -> None:
        outcome = evaluate_promotion(
            self._request(verified_by="   "),
            registry,
            _row("letters-000-a"),
        )
        assert set(outcome.failures) == {"reviewer_recorded"}, outcome.failures

    def test_a_missing_review_date_is_refused(self, registry) -> None:
        outcome = evaluate_promotion(
            self._request(verification_date=""),
            registry,
            _row("letters-000-a"),
        )
        assert set(outcome.failures) == {"verification_date_recorded"}, outcome.failures

    def test_a_missing_source_location_is_refused(self, registry) -> None:
        outcome = evaluate_promotion(
            self._request(source_location=""),
            registry,
            _row("letters-000-a"),
        )
        assert set(outcome.failures) == {"source_location_recorded"}, outcome.failures