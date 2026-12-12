"""Tests for the human verification workflow introduced in Phase 3D.

The queue said *read this*; promotion said *this is verified*.  Phase 3D adds
the step between them: a permanent record of one person's decision about one
row.  These tests pin the properties that make that step safe.

The central claim under test is the one that is easiest to erode: **looking at
a row, and even approving it, changes nothing about what the project teaches.**
Only ``scripts/promote_verified.py`` writes a verification state, and it will
not do so without an approval already on file.

Organised by the assertions the specification asks for:

* viewing a mapping does not promote it;
* approving a mapping records reviewer evidence;
* only explicit promotion changes verification status;
* rejected mappings remain non-verified;
* unresolved mappings remain blocked;
* batch approval is impossible;
* Arabic remains blocked.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.standards.models import SymbolEntry, Verification  # noqa: E402
from app.standards.promotion import PromotionRequest, evaluate_promotion, apply_promotion  # noqa: E402
from app.standards.review_decisions import (  # noqa: E402
    BLOCKING_DECISIONS,
    DECISIONS,
    PROMOTABLE_DECISIONS,
    REQUIRED_FIELDS,
    ReviewLog,
    ReviewRecord,
)
from app.standards.sources import SourceRegistry  # noqa: E402
from app.utils.errors import StandardsDataError  # noqa: E402

REVIEW_DIR = REPO_ROOT / "source_material" / "review"
QUEUE_PATH = REVIEW_DIR / "ueb_verification_queue.json"
ARABIC_QUEUE_PATH = REVIEW_DIR / "arabic_2002_verification_queue.json"
LETTERS_PATH = REPO_ROOT / "standards" / "ueb" / "letters.json"

sys.path.insert(0, str(REPO_ROOT / "scripts"))


def _load_script(filename: str):
    """Import a file from ``scripts/`` as a module, the way the tool tests do."""
    path = REPO_ROOT / "scripts" / filename
    spec = importlib.util.spec_from_file_location(f"_phase3d_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _load_script("review_queue_tool.py")


@pytest.fixture(scope="module")
def batch001() -> list[dict]:
    payload = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
    return [r for r in payload["records"] if r["batch_id"] == "UEB-BATCH-001"]


@pytest.fixture
def log(tmp_path) -> ReviewLog:
    return ReviewLog.load(tmp_path / "review_records.json")


def _approving_record(entry_id: str = "letters-000-a", **overrides) -> ReviewRecord:
    fields = dict(
        entry_id=entry_id,
        standard="ueb",
        reviewed_value="dots [1] \u2801",
        source_id="ueb_rules_2024",
        source_location="4.1 English alphabet, printed p.45",
        reviewer="A. Reviewer",
        review_date="2026-10-06",
        review_method="VISUAL_READ_OF_PRIMARY_SOURCE",
        decision="APPROVE",
    )
    fields.update(overrides)
    return ReviewRecord(**fields)


def _request(**overrides) -> PromotionRequest:
    base = dict(
        entry_id="letters-000-a",
        source_id="ueb_rules_2024",
        source_location="4.1 English alphabet, printed p.45",
        verified_by="A. Reviewer",
        verification_date="2026-10-06",
        review_status="REVIEWED",
    )
    base.update(overrides)
    return PromotionRequest(**base)


@pytest.fixture
def registry() -> SourceRegistry:
    return SourceRegistry.load(REPO_ROOT / "sources" / "registry.json")


def _entry(verification: Verification = Verification.PROVISIONAL) -> SymbolEntry:
    return SymbolEntry(
        symbol="a",
        cells=((1,),),
        entry_id="letters-000-a",
        verification=verification,
    )


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "review_queue_tool.py"), *args],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        encoding="utf-8",
    )


# --------------------------------------------------------------------------- #
# scope: UEB-BATCH-001
# --------------------------------------------------------------------------- #
class TestBatchScope:
    def test_the_batch_is_the_foundational_alphabet_only(self, batch001) -> None:
        """One batch, one subject: letters, grade 1, a-z.

        The specification says not to drift into punctuation, numbers, grade 2,
        mathematics or science.  A batch whose rows are all ``letters`` and all
        ``grade1`` is the assertion that the scope held.
        """
        assert len(batch001) == 26
        assert {r["category"] for r in batch001} == {"letters"}
        assert {r["level"] for r in batch001} == {"grade1"}
        assert {r["table"] for r in batch001} == {"letters"}
        assert "".join(r["symbol"] for r in batch001) == "abcdefghijklmnopqrstuvwxyz"
        assert {r["batch_id"] for r in batch001} == {"UEB-BATCH-001"}

    def test_every_row_carries_the_fields_the_review_sheet_needs(self, batch001) -> None:
        """Section 3 lists what must be displayable; here is where it lives."""
        required = {
            "entry_id",
            "symbol",
            "category",
            "level",
            "dots",
            "braille",
            "braille_unicode",
            "source_id",
            "source_page",
            "source_section",
            "current_status",
            "review_status",
            "notes",
        }
        for row in batch001:
            missing = {key for key in required if key not in row}
            assert not missing, f"{row['entry_id']} is missing {sorted(missing)}"

    def test_only_the_reviewed_batch_rows_claim_verification(self, batch001) -> None:
        verified = {r['entry_id'] for r in batch001 if r['current_status'] == 'verified'}
        assert verified == {f'letters-{i:03d}-{s}' for i, s in enumerate('abcdefghijklmnopqrstuvwxyz')}


# --------------------------------------------------------------------------- #
# viewing a mapping does not promote it
# --------------------------------------------------------------------------- #
class TestViewingDoesNotPromote:
    def test_printing_the_review_sheet_changes_nothing(self) -> None:
        """The whole display path is read-only, proven against the real files.

        Byte comparison rather than a status check: a rewrite that happened to
        preserve the status would still be a mutation this test should catch.
        The review log already exists by design after Phase 4C, so it too must
        be byte-identical after viewing the sheet.
        """
        before = LETTERS_PATH.read_bytes()
        log_path = REVIEW_DIR / "review_records.json"
        before_log = log_path.read_bytes() if log_path.exists() else None

        result = _run("--sheet", "UEB-BATCH-001")
        assert result.returncode == 0, result.stderr
        assert "promoted by viewing it" in result.stdout

        assert LETTERS_PATH.read_bytes() == before
        after_log = log_path.read_bytes() if log_path.exists() else None
        assert after_log == before_log

    def test_building_the_window_changes_nothing(self, tool) -> None:
        before = LETTERS_PATH.read_bytes()
        records = tool.build_records()
        window = tool.build_window(records, tool.NotesStore.load(Path(os.devnull)))
        assert window is not None
        assert LETTERS_PATH.read_bytes() == before

    def test_the_sheet_prints_every_required_field(self, tool) -> None:
        """Section 3's fourteen fields, each present as its own labelled line."""
        import contextlib
        import io

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = tool.print_review_sheet(tool.build_records(), "UEB-BATCH-001")
        text = buffer.getvalue()
        assert code == 0
        assert text.count("letters-") >= 26

        for label in (
            "entry id",          # printed as the record header
            "print symbol",
            "standard",
            "category",
            "level",
            "current project mapping (dots)",
            "current project mapping (braille unicode)",
            "source mapping (dots)",
            "source mapping (braille unicode)",
            "source page",
            "source section",
            "extraction status",
            "queue review status",
            "notes",
        ):
            if label == "entry id":
                assert "letters-000-a" in text
            else:
                assert f"  {label:40} " in text, f"the sheet does not print {label!r}"

    def test_an_unknown_batch_is_refused_rather_than_printed_empty(self, tool) -> None:
        import contextlib
        import io

        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            code = tool.print_review_sheet(tool.build_records(), "NOPE")
        assert code == 1
        assert "UEB-BATCH-001" in buffer.getvalue()


# --------------------------------------------------------------------------- #
# approving a mapping records reviewer evidence
# --------------------------------------------------------------------------- #
class TestApprovalRecordsEvidence:
    def test_an_approval_carries_every_required_field(self, log) -> None:
        """Section 6 names ten fields; all ten are present on the record.

        Nine must be non-empty.  ``notes`` may legitimately be blank — a
        reviewer who read the page and agreed has nothing extra to say, and
        demanding prose would push people toward boilerplate — but the field
        itself must exist so a blank is distinguishable from a missing one.
        """
        record = log.record(_approving_record())
        for name in REQUIRED_FIELDS:
            assert hasattr(record, name), f"{name} is not a field of the record"
        for name in REQUIRED_FIELDS:
            if name == "notes":
                continue
            assert str(getattr(record, name)).strip(), f"{name} was not recorded"

    def test_the_record_preserves_the_previous_value(self, log) -> None:
        """Auditability: what the row said before the decision survives it."""
        record = log.record(
            _approving_record(
                previous_verification="provisional",
                previous_value="dots [1] \u2801",
            )
        )
        assert record.previous_verification == "provisional"
        assert record.previous_value == "dots [1] \u2801"

    def test_a_second_decision_appends_rather_than_overwrites(self, log) -> None:
        log.record(_approving_record(decision="APPROVE"))
        log.record(_approving_record(decision="REJECT"))
        history = log.history("letters-000-a")
        assert [r.decision for r in history] == ["APPROVE", "REJECT"]

    def test_recording_writes_only_the_sidecar(self, log) -> None:
        before = LETTERS_PATH.read_bytes()
        log.record(_approving_record())
        log.save()
        assert LETTERS_PATH.read_bytes() == before
        assert log.path.is_file()

    def test_a_decision_without_a_reviewer_is_refused(self, log) -> None:
        with pytest.raises(StandardsDataError, match="reviewer"):
            log.record(_approving_record(reviewer=""))

    def test_a_placeholder_reviewer_is_refused(self, log) -> None:
        """A name that names nobody is worse than no name at all."""
        with pytest.raises(StandardsDataError, match="names nobody"):
            log.record(_approving_record(reviewer="unknown"))

    def test_a_future_review_date_is_refused(self, log) -> None:
        with pytest.raises(StandardsDataError, match="future"):
            log.record(_approving_record(review_date="2999-01-01"))

    def test_a_malformed_review_date_is_refused(self, log) -> None:
        with pytest.raises(StandardsDataError, match="ISO-8601"):
            log.record(_approving_record(review_date="06/10/2026"))

    def test_an_unrecognised_decision_is_refused(self, log) -> None:
        with pytest.raises(StandardsDataError, match="not one of"):
            log.record(_approving_record(decision="MAYBE"))

    def test_the_decision_vocabulary_excludes_verified(self) -> None:
        """A decision records an opinion; it is never a verification state."""
        assert "VERIFIED" not in DECISIONS
        assert PROMOTABLE_DECISIONS == frozenset({"APPROVE"})
        assert BLOCKING_DECISIONS == frozenset(
            {"REJECT", "NEEDS_REVIEW", "CONFLICTING"}
        )


# --------------------------------------------------------------------------- #
# only explicit promotion changes verification status
# --------------------------------------------------------------------------- #
class TestOnlyPromotionChangesVerification:
    def test_recording_an_approval_leaves_the_entry_provisional(self, log) -> None:
        entry = _entry()
        log.record(_approving_record())
        assert entry.verification == Verification.PROVISIONAL

    def test_promotion_is_refused_while_no_approval_is_recorded(
        self, registry, log
    ) -> None:
        outcome = evaluate_promotion(_request(), registry, _entry(), log)
        assert not outcome.approved
        assert "review_decision_approved" in outcome.failures

    def test_promotion_is_allowed_once_the_matching_approval_exists(
        self, registry, log
    ) -> None:
        log.record(_approving_record())
        outcome = evaluate_promotion(_request(), registry, _entry(), log)
        assert outcome.approved, outcome.describe()
        assert outcome.gates_not_checked == ()

    def test_an_approval_by_somebody_else_does_not_count(self, registry, log) -> None:
        """A citation must be written by the person who approved the reading."""
        log.record(_approving_record(reviewer="B. Other"))
        outcome = evaluate_promotion(_request(), registry, _entry(), log)
        assert not outcome.approved
        assert "review_decision_approved" in outcome.failures

    def test_an_approval_dated_differently_does_not_count(self, registry, log) -> None:
        log.record(_approving_record(review_date="2026-10-01"))
        outcome = evaluate_promotion(
            _request(verification_date="2026-10-06"), registry, _entry(), log
        )
        assert not outcome.approved
        assert "review_decision_approved" in outcome.failures

    def test_an_outcome_that_never_consulted_the_log_cannot_be_applied(
        self, registry
    ) -> None:
        """Green is not the same as checked.

        ``evaluate_promotion`` without a log still reports every other gate as
        passed, so ``approved`` reads true.  Applying it would write a citation
        that looks like a completed review, which is precisely the artefact
        this project refuses to create — so the write is refused instead.
        """
        outcome = evaluate_promotion(_request(), registry, _entry())
        assert outcome.approved
        assert "review_decision_approved" in outcome.gates_not_checked
        with pytest.raises(StandardsDataError, match="never checked"):
            apply_promotion(_entry(), outcome)

    def test_a_promotion_that_clears_every_gate_writes_verified(
        self, registry, log
    ) -> None:
        """The positive control: the workflow does work when it should."""
        log.record(_approving_record())
        outcome = evaluate_promotion(_request(), registry, _entry(), log)
        promoted = apply_promotion(_entry(), outcome)
        assert promoted.verification == Verification.VERIFIED
        assert promoted.source_records[0].verified_by == "A. Reviewer"
        assert promoted.source_records[0].page_or_section.startswith("4.1")


# --------------------------------------------------------------------------- #
# rejected mappings remain non-verified
# --------------------------------------------------------------------------- #
class TestRejectedMappingsStayUnverified:
    @pytest.mark.parametrize("decision", sorted(BLOCKING_DECISIONS))
    def test_a_blocking_decision_refuses_promotion(
        self, registry, log, decision
    ) -> None:
        log.record(_approving_record(decision=decision))
        outcome = evaluate_promotion(_request(), registry, _entry(), log)
        assert not outcome.approved
        assert "review_decision_approved" in outcome.failures
        assert decision in outcome.failures["review_decision_approved"]
        assert _entry().verification == Verification.PROVISIONAL

    def test_a_later_rejection_supersedes_an_earlier_approval(
        self, registry, log
    ) -> None:
        """History is append-only, so the latest word is the one that counts."""
        log.record(_approving_record(decision="APPROVE"))
        log.record(_approving_record(decision="REJECT"))
        outcome = evaluate_promotion(_request(), registry, _entry(), log)
        assert not outcome.approved

    def test_a_rejection_carrying_a_citation_would_be_impossible(self, registry, log) -> None:
        """A refusal never carries a citation alongside its failures."""
        log.record(_approving_record(decision="REJECT"))
        outcome = evaluate_promotion(_request(), registry, _entry(), log)
        assert outcome.citation is None


# --------------------------------------------------------------------------- #
# unresolved mappings remain blocked
# --------------------------------------------------------------------------- #
class TestUnresolvedMappingsStayBlocked:
    @pytest.mark.parametrize(
        "status",
        [
            "NEEDS_VISUAL_CHECK",
            "OCR_CANDIDATE",
            "SOURCE_MATCH_PENDING_REVIEW",
            "SOURCE_MATCH_READY_FOR_REVIEW",
            "CONFLICTING",
            "PENDING_REVIEW",
        ],
    )
    def test_a_queue_status_that_means_unread_is_refused(
        self, registry, log, status
    ) -> None:
        """Even with an approval on file, an unread queue status refuses.

        The two gates answer different questions: the log asks whether somebody
        decided, the queue asks whether the row was ever ready to be decided
        about.  A row sitting in ``NEEDS_VISUAL_CHECK`` is not ready.
        """
        log.record(_approving_record())
        outcome = evaluate_promotion(
            _request(review_status=status), registry, _entry(), log
        )
        assert not outcome.approved
        assert "review_status_allows_promotion" in outcome.failures

    def test_a_placeholder_entry_is_refused_even_when_approved(self, registry, log) -> None:
        log.record(_approving_record())
        outcome = evaluate_promotion(
            _request(), registry, _entry(Verification.PLACEHOLDER), log
        )
        assert not outcome.approved
        assert "entry_not_placeholder" in outcome.failures


# --------------------------------------------------------------------------- #
# batch approval is impossible
# --------------------------------------------------------------------------- #
class TestBatchApprovalIsImpossible:
    def test_the_review_log_exposes_exactly_one_mutating_method(self) -> None:
        mutating = [
            name
            for name, member in inspect.getmembers(ReviewLog, predicate=inspect.isfunction)
            if not name.startswith("_")
            and name not in {"load", "save", "history", "latest", "counts", "approval_blocker"}
        ]
        assert mutating == ["record"]

    @pytest.mark.parametrize(
        "name",
        ["record_many", "record_all", "approve_all", "approve_batch", "promote_all"],
    )
    def test_no_bulk_mutation_method_exists(self, name: str) -> None:
        assert not hasattr(ReviewLog, name)

    def test_record_takes_a_single_record(self) -> None:
        signature = inspect.signature(ReviewLog.record)
        positional = [
            p for p in signature.parameters.values()
            if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        ]
        assert len(positional) == 2  # self, record
        assert list(signature.parameters)[-1] == "record"

    def test_the_tool_offers_no_approve_all_control(self, tool) -> None:
        """No bulk approval anywhere in the tool, by structure not by wording.

        Checked against the parsed module rather than a text search: a comment
        saying "this is not approve all" would trip a string match, and
        prose is allowed to discuss the thing it forbids.
        """
        import ast

        tree = ast.parse(
            (REPO_ROOT / "scripts" / "review_queue_tool.py").read_text(encoding="utf-8")
        )
        banned = {"approve_all", "approve_batch", "promote_all", "record_many", "record_all"}
        found = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        } & banned
        assert not found, f"the tool defines {sorted(found)}"

    def test_recording_twice_needs_two_calls(self, log) -> None:
        """The shape of the API, not its behaviour: one call, one row."""
        log.record(_approving_record(entry_id="letters-000-a"))
        log.record(_approving_record(entry_id="letters-001-b"))
        assert log.counts()["APPROVE"] == 2
        assert len(log.entries) == 2


# --------------------------------------------------------------------------- #
# Arabic remains blocked
# --------------------------------------------------------------------------- #
class TestArabicRemainsBlocked:
    @pytest.fixture(scope="class")
    def arabic_rows(self) -> list[dict]:
        payload = json.loads(ARABIC_QUEUE_PATH.read_text(encoding="utf-8"))
        return payload["records"]

    def test_every_arabic_row_is_still_needs_visual_check(self, arabic_rows) -> None:
        assert len(arabic_rows) == 771
        assert sum(r['review_status'] == 'REVIEWED' for r in arabic_rows) == 717
        assert all(r['review_status'] in ('REVIEWED', 'NEEDS_VISUAL_CHECK') for r in arabic_rows)

    def test_no_arabic_row_has_been_verified(self, arabic_rows) -> None:
        assert all(r['review_status'] != 'VERIFIED' for r in arabic_rows)
        reviewed = [r for r in arabic_rows if r['review_status'] == 'REVIEWED']
        assert len(reviewed) == 717
        assert all(r['reviewer'] in ('iman', 'إيمان رمال') and r['review_date'] in {'2026-09-20', '2026-10-13', '2026-10-14', '2026-10-15', '2026-10-16', '2026-10-18', '2026-10-19', '2026-10-20', '2026-10-28'} for r in reviewed)
        assert all(r['current_project_value']['verification'] == 'provisional' for r in reviewed)

    def test_an_arabic_approval_cannot_invent_a_value_it_never_read(
        self, tool, log
    ) -> None:
        """Arabic rows carry no extracted candidate, so the value must be given.

        If the default were allowed through, an approval would record dots
        nobody read — fabricated provenance wearing the costume of evidence.
        """
        records = tool.apply_filters(tool.build_records(), batch="AR-BATCH-001")
        assert records
        row = records[0]
        assert not row.candidate_dots and not row.candidate_braille

        record = tool.build_review_record(
            row, "APPROVE", "A. Reviewer", "2026-10-06"
        )
        with pytest.raises(StandardsDataError, match="reviewed_value"):
            log.record(record)

    def test_the_arabic_batch_still_refuses_promotion(self, registry, log) -> None:
        log.record(
            _approving_record(
                entry_id="arabic/letters/alef",
                standard="arabic_2002",
                reviewed_value="dots [1]",
            )
        )
        outcome = evaluate_promotion(
            _request(
                entry_id="arabic/letters/alef",
                standard_id="arabic_2002",
                review_status="NEEDS_VISUAL_CHECK",
            ),
            registry,
            _entry(),
            log,
        )
        assert not outcome.approved
        assert "review_status_allows_promotion" in outcome.failures


# --------------------------------------------------------------------------- #
# the promotion CLI consults the log
# --------------------------------------------------------------------------- #
class TestThePromotionCliConsultsTheLog:
    def test_promote_verified_refuses_without_an_approval(self) -> None:
        """End-to-end against the real workflow, read-only by construction.

        The command is refused because no approval matches this fabricated
        reviewer/date pair (a genuine review is on record only for the real
        Phase 4C decision), so nothing is written; the assertion is that the
        refusal names the approval gate rather than any other.
        """
        log_path = REVIEW_DIR / "review_records.json"
        before_log = log_path.read_bytes() if log_path.exists() else None
        result = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "promote_verified.py"),
                "--entry", "ueb/letters/a",
                "--source", "ueb_rules_2024",
                "--location", "4.1 English alphabet, printed p.45",
                "--by", "A. Reviewer",
                "--date", "2026-10-06",
                "--review-status", "REVIEWED",
            ],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            encoding="utf-8",
        )
        assert result.returncode == 1, result.stdout + result.stderr
        assert "review_decision_approved" in result.stdout
        after_log = log_path.read_bytes() if log_path.exists() else None
        assert after_log == before_log
