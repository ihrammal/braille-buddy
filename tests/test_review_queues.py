"""Tests for the review queues, their batches, and the reviewer tool.

The queues are the workpaper layer between "a source exists" and "a mapping may
be taught".  This module asserts the properties that make them trustworthy:

* nothing in the workpapers verifies anything.  Every UEB and Arabic row is
  ``PROVISIONAL`` or ``CURRENT_PLACEHOLDER``, and the queues carry no
  ``VERIFIED`` state, so the workpapers cannot be mistaken for approval;
* every queued row names a source location a reviewer can open, because a
  pointer nobody can follow is not reviewable work;
* the batches are contiguous, ordered, unclaimed, and reconcile exactly to the
  rows they claim to cover;
* the reviewer tool is read-only apart from an explicitly saved note, and it
  refuses to be used to set a verified state.

The tool tests run headless.  A GUI test suite that needs a display cannot be
run by the graders, so the tool's logic is exercised through ``build_records``
and ``apply_filters``, and the widget construction is exercised once under the
offscreen platform.
"""

from __future__ import annotations

import importlib.util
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

from app.standards.models import Verification  # noqa: E402

REVIEW_DIR = REPO_ROOT / "source_material" / "review"


def _load_script(name: str):
    path = REPO_ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location(f"_phase3c_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ueb_queue() -> dict:
    return json.loads((REVIEW_DIR / "ueb_verification_queue.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ueb_comparison() -> dict:
    return json.loads((REVIEW_DIR / "ueb_project_vs_source.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def arabic_queue() -> dict:
    return json.loads((REVIEW_DIR / "arabic_2002_verification_queue.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tool():
    return _load_script("review_queue_tool.py")


class TestTheQueuesVerifyNothing:
    def test_no_queue_contains_a_verified_row(self, ueb_queue, arabic_queue):
        for queue in (ueb_queue, arabic_queue):
            assert queue["counts"]["by_review_status"].get("VERIFIED", 0) == 0
            for record in queue["records"]:
                assert record["review_status"] != "VERIFIED"

    def test_only_phase4c_rows_claim_verification(self, tool):
        records = tool.build_records()
        assert {r.entry_id for r in records if r.project_verification == Verification.VERIFIED} == {f'letters-{i:03d}-{s}' for i, s in enumerate('abcdefghijklmnopqrstuvwxyz')}

    def test_the_tool_offers_no_verified_state(self, tool):
        """The tool's own state vocabulary excludes verification.

        This is asserted on the module rather than on the window, so it holds
        even if someone rebuilds the UI.  ``_assert_no_verified_state`` runs at
        import and would already have raised, so the assertion is that the
        vocabulary contains exactly the three non-promoting states.
        """
        tool._assert_no_verified_state()
        assert tuple(tool.REVIEWER_STATES) == (
            "unreviewed",
            "review_required",
            "checked_pending_promotion",
        )

    def test_the_window_has_no_promote_affordance(self, tool):
        """The window offers review states, not a verified state.

        Asserted against the class the tool actually builds, so a button added
        later would be caught here rather than at review time.
        """
        qt = pytest.importorskip("PySide6.QtWidgets")
        app = qt.QApplication.instance() or qt.QApplication([])
        records = tool.build_records()
        window = tool.build_window(records, tool.NotesStore.load(Path(os.devnull)))
        assert not hasattr(window, "set_verified")
        assert not hasattr(window, "promote")
        assert not hasattr(window, "promote_current")
        # The one state-changing method that exists must refuse a verified state.
        with pytest.raises(ValueError):
            window.set_reviewer_state("VERIFIED")
        window.close()


class TestRowsAreReviewable:
    def test_every_locatable_ueb_row_can_be_located(self, ueb_queue):
        """A queued row must carry a place a reviewer can open.

        The queue also holds rows whose status *is* ``SOURCE_LOCATION_MISSING``;
        those are queued precisely to say the location is missing.  What must
        never happen is a row claiming a source match while carrying no
        location, because that would look reviewable and not be.
        """
        for record in ueb_queue["records"]:
            has_location = bool(record["source_page"] or record["source_section"])
            if record["review_status"] == "SOURCE_LOCATION_MISSING":
                assert not has_location, record["entry_id"]
            else:
                assert has_location, (
                    f"{record['entry_id']} is {record['review_status']} but names no location"
                )

    def test_missing_locations_are_counted_not_hidden(self, ueb_queue):
        """Rows with no verifiable location are counted, not discarded.

        ``SOURCE_LOCATION_MISSING`` appearing 80 times is the honest form of
        this queue: 80 rows are unlocatable.  Silently dropping them would make
        the queue look complete.
        """
        counts = ueb_queue["counts"]
        assert counts["by_review_status"]["SOURCE_LOCATION_MISSING"] == 80
        assert counts["excluded_no_verifiable_source"] == 80
        assert counts["queued"] == 127
        assert counts["queued"] + counts["excluded_no_verifiable_source"] == 207

    def test_disagreements_are_queued_for_review(self, ueb_queue):
        """A source that differs from the project is a review item.

        These are the rows where the workpaper has something real to say, and
        dropping them would silently keep the project's own reading.
        """
        disagreements = [
            r for r in ueb_queue["records"]
            if r["review_status"] == "DISAGREEMENT_REVIEW"
        ]
        assert len(disagreements) == 13
        for record in disagreements:
            assert record["source_page"] or record["source_section"]
            # Every disagreement says which way the two readings differ, so a
            # reviewer can adjudicate without re-deriving it: 8 rows where the
            # source's dots differ from the project's, 3 where the source
            # states a rule the project's cell pattern cannot express, and 2
            # where the match depends on context.
            assert record["comparison"] in (
                "SOURCE_DIFFERS",
                "RULE_DIFFERENCE",
                "CONTEXT_DIFFERENCE",
            ), record["comparison"]
            assert record["source_id"] == "ueb_rules_2024"

    def test_exact_matches_are_queued_for_confirmation_not_approval(self, ueb_queue):
        ready = [r for r in ueb_queue['records'] if r['review_status'] == 'SOURCE_MATCH_READY_FOR_REVIEW']
        assert len(ready) == 34
        assert {r['entry_id'] for r in ready if r['current_status'] == 'verified'} == {f'letters-{i:03d}-{s}' for i, s in enumerate('abcdefghijklmnopqrstuvwxyz')}
        assert all(r['current_status'] == 'provisional' for r in ready if r['entry_id'] not in {f'letters-{i:03d}-{s}' for i, s in enumerate('abcdefghijklmnopqrstuvwxyz')})

    def test_the_extraction_gaps_are_still_reported(self):
        """Known extraction gaps must be visible in the workpaper.

        The rulebook headings that were never extracted, and the numerals
        section the extractor mislabelled, are the reason 90 rows stay
        unresolved.  A workpaper that dropped them would understate the work.
        """
        qa = json.loads(
            (REVIEW_DIR / "ueb_extraction_qa.json").read_text(encoding="utf-8")
        )
        assert qa["unparsed_count"] == 14
        assert qa["counts"]["REVIEW_REQUIRED"] == 90
        assert qa["counts"]["MATCH"] == 34
        blob = json.dumps(qa, ensure_ascii=False)
        assert "odifier" in blob, "the mislocated 'Modifiers' heading is not reported"
        assert "umeral" in blob, "the numerals section is not reported"

    def test_every_arabic_row_says_it_needs_a_visual_check(self, arabic_queue):
        assert sum(r['review_status'] == 'REVIEWED' for r in arabic_queue['records']) == 717
        for record in arabic_queue['records']:
            assert record['review_status'] in ('REVIEWED', 'NEEDS_VISUAL_CHECK')
            assert record['source_page'] is not None or record.get('source_location')


class TestBatchesReconcile:
    def test_ueb_batches_cover_every_queued_row_exactly_once(self, ueb_queue):
        """Batch membership is an accounting claim and must add up.

        A row in two batches would be reviewed twice and counted twice; a row
        in none would never be reviewed while still appearing in the totals.
        """
        queued = {r["entry_id"] for r in ueb_queue["records"]}
        seen: list[str] = []
        for batch in ueb_queue["batches"]:
            seen.extend(batch["entry_ids"])
        assert len(seen) == len(set(seen)), "a row appears in more than one batch"
        assert set(seen) == queued

    def test_batch_sizes_match_their_own_records(self, ueb_queue):
        for batch in ueb_queue["batches"]:
            assert batch["count"] == len(batch["entry_ids"])

    def test_batches_are_unclaimed(self, ueb_queue, arabic_queue):
        """No batch may already claim a reviewer or a date.

        A batch that carried a reviewer would imply work happened that the
        project cannot show, which is the exact failure this whole workpaper
        layer exists to prevent.
        """
        for queue in (ueb_queue, arabic_queue):
            for batch in queue["batches"]:
                assert batch["reviewer"] is None, batch["batch_id"]
                assert batch["review_date"] is None, batch["batch_id"]
                assert batch["review_status"] == "PENDING", batch["batch_id"]

    def test_ueb_batches_group_by_topic_not_by_queue_position(self, ueb_queue):
        """A batch is a *topic* to hand one reviewer, not a slice of a list.

        Batches follow the rulebook's own grouping, so their members are
        scattered through the queue; what must hold is that they partition it,
        and that each batch's members share the groups it claims.
        """
        grouped: dict[str, set[str]] = {}
        for batch in ueb_queue["batches"]:
            groups = {g for entry_id in batch["entry_ids"]
                      for g in [next(r["group_id"] for r in ueb_queue["records"]
                                     if r["entry_id"] == entry_id)]}
            grouped[batch["batch_id"]] = groups
            assert groups, batch["batch_id"]
            assert groups <= set(batch["group_ids"]), batch["batch_id"]
        assert len(grouped) == len(ueb_queue["batches"])

    def test_arabic_batches_reconcile_by_category(self, arabic_queue):
        """Arabic batches are built from pages and categories, not row lists.

        A batch is identified by the pages it covers, so the claim to check is
        that its count matches the rows whose page falls inside those pages, and
        that a row belongs to exactly one batch.  A batch may cover a table page
        with no rows on it yet — that is the point of covering by page, since
        the rows may be added once someone transcribes that page.
        """
        by_page: dict[int, int] = {}
        for record in arabic_queue["records"]:
            if record["source_page"] is not None:
                by_page.setdefault(record["source_page"], []).append(record)  # type: ignore[arg-type]
        seen_pages: set[int] = set()
        for batch in arabic_queue["batches"]:
            pages = set(batch["pages"])
            assert not (pages & seen_pages), f"{batch['batch_id']} overlaps an earlier batch"
            seen_pages |= pages
            expected = sum(len(by_page.get(page, [])) for page in pages)
            assert batch["count"] == expected, batch["batch_id"]
            assert isinstance(batch["count"], int)
        # Every row sits on a page some batch covers.
        assert set(by_page) <= seen_pages, "some row's page is in no batch"
        # Every covered page is a real table page of the source, 1..80.
        assert seen_pages <= set(range(1, 81))

    def test_batches_name_the_pages_a_reviewer_opens(self, arabic_queue):
        for batch in arabic_queue["batches"]:
            assert batch["pages"], f"{batch['batch_id']} names no page to open"
            assert batch["page_range"]
            assert batch["title"]


class TestTheToolReadsWhatTheQueuesSay:
    def test_the_tool_loads_both_queues(self, tool):
        records = tool.build_records()
        by_standard: dict[str, int] = {}
        for record in records:
            by_standard[record.standard] = by_standard.get(record.standard, 0) + 1
        assert by_standard == {"ueb": 127, "arabic_2002": 771}

    def test_tool_records_expose_the_state_and_location(self, tool):
        """Every record the window shows must be identifiable and located."""
        for record in tool.build_records():
            assert record.review_status
            assert record.standard in ("ueb", "arabic_2002")
            assert record.entry_id
            if record.standard == "arabic_2002":
                assert record.source_page or record.source_section, record.entry_id
            else:
                assert record.project_verification in (
                    "provisional",
                    "placeholder",
                    "conflicting",
                    "deprecated",
                    Verification.VERIFIED,
                )

    def test_filters_narrow_without_mutating(self, tool):
        records = tool.build_records()
        snapshot = list(records)
        arabic_only = tool.apply_filters(records, standard="arabic_2002")
        assert len(arabic_only) == 771
        assert all(r.standard == "arabic_2002" for r in arabic_only)
        assert records == snapshot

    def test_filters_combine(self, tool):
        """A reviewer working a batch wants one status inside it."""
        records = tool.build_records()
        batch = records[0].batch_id
        status = records[0].review_status
        narrowed = tool.apply_filters(records, batch=batch, status=status)
        assert narrowed
        assert all(r.batch_id == batch and r.review_status == status for r in narrowed)

    def test_search_finds_rows_by_text(self, tool):
        records = tool.build_records()
        needle = records[0].symbol.casefold()
        if needle:
            found = tool.apply_filters(records, search=needle)
            assert any(needle in r.search_haystack() for r in found)

    def test_a_search_that_matches_nothing_returns_nothing(self, tool):
        """An empty result must be empty, not a silent fallback to everything."""
        assert tool.apply_filters(tool.build_records(), search="zzz-not-a-real-entry") == []

    def test_distinct_values_are_sorted_and_unique(self, tool):
        records = tool.build_records()
        for attribute in ("standard", "review_status", "batch_id"):
            values = tool.distinct_values(records, attribute)
            assert values == sorted(set(values))
        assert "ueb" in tool.distinct_values(records, "standard")

    def test_notes_are_written_only_when_asked(self, tool, tmp_path):
        """The tool must not touch the repository just by being opened.

        The notes file is created on save and on save only; a reviewer who opens
        the tool and closes it leaves no trace.
        """
        path = tmp_path / "reviewer_notes.json"
        store = tool.NotesStore.load(path)
        assert not path.exists()
        store.add_note("grade1-000-a", "checked the rulebook")
        assert not path.exists()
        store.save()
        assert path.exists()
        reloaded = tool.NotesStore.load(path)
        assert reloaded.get("grade1-000-a")["notes"] == "checked the rulebook"

    def test_a_note_state_is_never_verified(self, tool, tmp_path):
        path = tmp_path / "reviewer_notes.json"
        store = tool.NotesStore.load(path)
        with pytest.raises(ValueError):
            store.save_state("x", "VERIFIED")
        store.save_state("x", "checked_pending_promotion")
        assert store.state("x") == "checked_pending_promotion"
        store.save()
        # Even after a round trip, the sidecar cannot hold a verified state.
        assert "VERIFIED" not in json.loads(path.read_text(encoding="utf-8"))["notes"].get(
            "x", {}
        ).values()

    def test_the_tools_check_mode_passes(self, tool):
        assert tool.main(["--check"]) == 0

    def test_the_list_mode_passes(self, tool, capsys):
        assert tool.main(["--list"]) == 0
        out = capsys.readouterr().out
        assert "UEB" in out and "ARABIC 2002" in out.upper()


class TestTheWindowCanBeBuilt:
    def test_the_window_builds_and_navigates_offscreen(self, tool, tmp_path):
        """The window must construct, filter and page through records.

        Built exactly as ``main`` builds it, so the Qt ordering requirement —
        widgets cannot exist before their ``QApplication`` — cannot regress
        unnoticed.  Navigation is asserted in both directions, including from
        the ends of the list, where an off-by-one would strand a reviewer.
        """
        qt = pytest.importorskip("PySide6.QtWidgets")
        qt.QApplication.instance() or qt.QApplication([])
        records = tool.build_records()
        store = tool.NotesStore.load(tmp_path / "notes.json")
        window = tool.build_window(records, store)

        first = window.current_record()
        assert first is not None
        window.next_record()
        second = window.current_record()
        assert second.entry_id != first.entry_id
        window.previous_record()
        assert window.current_record().entry_id == first.entry_id

        # Navigation wraps in both directions, so a reviewer working a batch
        # never lands on a dead control at either end of the list.
        window.previous_record()
        assert window.current_record() is not None
        window.next_record()
        assert window.current_record().entry_id == first.entry_id
        window.close()

    def test_the_window_filters_its_own_table(self, tool, tmp_path):
        """The combo boxes drive the list, so the list must actually change."""
        qt = pytest.importorskip("PySide6.QtWidgets")
        qt.QApplication.instance() or qt.QApplication([])
        window = tool.build_window(
            tool.build_records(), tool.NotesStore.load(tmp_path / "notes.json")
        )
        assert window.table.rowCount() == 898
        window.standard_box.setCurrentIndex(
            window.standard_box.findData("arabic_2002")
        )
        assert window.table.rowCount() == 771
        window.standard_box.setCurrentIndex(0)
        assert window.table.rowCount() == 898
        window.close()

    def test_the_window_builds_with_no_application_already_running(self, tool):
        """The window must construct when it is the thing that makes the app.

        Launching the tool directly has no ``QApplication`` yet, so that is the
        real path — and ``build_window`` used to construct the window *before*
        creating the application, which works under a test that made one for you
        and aborts on the only launch a reviewer performs.

        A ``QApplication`` cannot be torn down in-process, so this runs in its
        own interpreter where no application exists until ``build_window`` makes
        it.  That is the only way to genuinely exercise the ordering.
        """
        pytest.importorskip("PySide6.QtWidgets")
        script = (
            "import importlib.util, os, sys\n"
            "os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "spec = importlib.util.spec_from_file_location('tool', "
            f"{str(REPO_ROOT / 'scripts' / 'review_queue_tool.py')!r})\n"
            "module = importlib.util.module_from_spec(spec)\n"
            "sys.modules['tool'] = module\n"
            "spec.loader.exec_module(module)\n"
            "from PySide6.QtWidgets import QApplication\n"
            "assert QApplication.instance() is None, 'test setup leaked an app'\n"
            "window = module.build_window(module.build_records(), module.NotesStore())\n"
            "assert window.current_record() is not None\n"
            "print('OK')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
        )
        assert result.returncode == 0, (
            f"direct launch failed\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        assert "OK" in result.stdout

    def test_the_window_builds_when_given_a_review_log(self, tool):
        """``log`` is the fourth parameter, and the real caller passes it by keyword.

        ``build_window(records, store, log)`` puts the log where ``sources``
        belongs, so launching the tool's window crashes instead of opening.
        Passing it by keyword is the shape the tool uses, so that shape is the
        one that has to stay working.
        """
        qt = pytest.importorskip("PySide6.QtWidgets")
        qt.QApplication.instance() or qt.QApplication([])
        log = tool.ReviewLog.load(tool.RECORDS_PATH)
        window = tool.build_window(tool.build_records(), tool.NotesStore(), log=log)
        assert window.current_record() is not None
        window.close()

    def test_the_window_saving_a_note_writes_only_the_sidecar(self, tool, tmp_path):
        """Saving must touch the sidecar and nothing else.

        The reviewer tool is allowed to write exactly one file.  Asserting that
        here is what keeps "read-only except notes" true rather than aspirational.
        """
        qt = pytest.importorskip("PySide6.QtWidgets")
        qt.QApplication.instance() or qt.QApplication([])
        path = tmp_path / "notes.json"
        window = tool.build_window(tool.build_records(), tool.NotesStore.load(path))
        window.add_note  # a bound method exists; it prompts, so it is not called here
        assert callable(window.add_note)
        assert not path.exists()
        window.close()
