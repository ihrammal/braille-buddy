"""Import and export of progress, and the file handling around it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.io_portability import (
    PROGRESS_SCHEMA,
    export_progress,
    import_progress,
    read_json_file,
    summarise_payload,
    write_json_file,
)
from app.progress.tracker import ProgressTracker
from app.utils.errors import ExportError, ImportError_

TRACK_ID = "en:grade1"


@pytest.fixture()
def studied_tracker(lesson_engine, tracker) -> ProgressTracker:
    """A tracker with one lesson part-way through.

    The lessons are registered by ``lesson_engine`` because ``lesson_progress``
    carries a foreign key onto ``lessons``: importing a record for a lesson
    that is not installed is skipped rather than stored.
    """
    entry = lesson_engine.lessons("en", "grade1")[0]
    for index, correct in enumerate((True, True, False)):
        tracker.record_answer(
            lesson_id=entry.lesson_id,
            track_id=TRACK_ID,
            exercise_id=f"ex{index}",
            exercise_type="say_what_you_hear",
            correct=correct,
            symbol_key="dot1",
            symbol_text="1",
            elapsed_ms=4_000,
        )
    return tracker


@pytest.fixture()
def stored(repositories):
    """Read stored progress through the public repository API."""
    return repositories["lessons"]  # type: ignore[return-value]


def _counters(stored) -> list[tuple[int, int, int]]:
    """The stored correct, incorrect and seconds for every lesson row."""
    return sorted(
        (row.correct_answers, row.incorrect_answers, row.seconds_spent)
        for row in stored.lesson_progress_for_track(TRACK_ID)
    )


class TestFileHandling:
    def test_round_trips_a_payload(self, tmp_path: Path) -> None:
        payload = {"schema": "x/1", "list": [1, 2], "text": "مرحبا"}

        written = write_json_file(tmp_path / "out.json", payload)

        assert read_json_file(written) == payload

    def test_writes_utf8_without_escapes(self, tmp_path: Path) -> None:
        written = write_json_file(tmp_path / "ar.json", {"text": "عربي"})

        text = written.read_text(encoding="utf-8")
        assert "عربي" in text
        assert "\\u" not in text

    def test_leaves_no_partial_file_behind(self, tmp_path: Path) -> None:
        write_json_file(tmp_path / "out.json", {"schema": "x/1"})

        assert [p.name for p in tmp_path.iterdir()] == ["out.json"]

    def test_creates_a_missing_directory(self, tmp_path: Path) -> None:
        written = write_json_file(tmp_path / "deep" / "nested" / "out.json", {"schema": "x/1"})

        assert written.exists()

    def test_missing_file_is_an_import_error(self, tmp_path: Path) -> None:
        with pytest.raises(ImportError_) as caught:
            read_json_file(tmp_path / "absent.json")

        assert caught.value.message_key == "error.importFailed"

    def test_malformed_json_is_an_import_error(self, tmp_path: Path) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")

        with pytest.raises(ImportError_) as caught:
            read_json_file(broken)

        assert caught.value.message_key == "error.importFailed"

    def test_a_json_array_is_not_a_payload(self, tmp_path: Path) -> None:
        listed = tmp_path / "list.json"
        listed.write_text("[1, 2, 3]", encoding="utf-8")

        with pytest.raises(ImportError_):
            read_json_file(listed)

    def test_unwritable_destination_is_an_export_error(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocked"
        blocker.write_text("not a directory", encoding="utf-8")

        with pytest.raises(ExportError) as caught:
            write_json_file(blocker / "out.json", {"schema": "x/1"})

        assert caught.value.message_key == "error.exportFailed"


class TestExport:
    def test_names_the_schema_and_the_data(self, studied_tracker, tmp_path: Path) -> None:
        written = export_progress(studied_tracker, tmp_path / "backup.json")

        payload = json.loads(written.read_text(encoding="utf-8"))
        assert payload["schema"] == PROGRESS_SCHEMA
        assert payload["lessons"]
        assert payload["tracks"]

    def test_a_study_reaches_the_review_queue(self, studied_tracker, tmp_path: Path) -> None:
        written = export_progress(studied_tracker, tmp_path / "backup.json")

        assert json.loads(written.read_text(encoding="utf-8"))["review_queue"]

    def test_survives_a_json_round_trip(self, studied_tracker, tmp_path: Path) -> None:
        written = export_progress(studied_tracker, tmp_path / "backup.json")

        payload = read_json_file(written)

        assert json.loads(json.dumps(payload)) == payload


class TestImport:
    def test_round_trips_progress(self, studied_tracker, tracker, tmp_path: Path) -> None:
        backup = export_progress(studied_tracker, tmp_path / "backup.json")
        before = read_json_file(backup)["lessons"]

        summary = import_progress(tracker, backup, replace=True)

        assert summary["lessons"] == len(before)
        assert summary["schema"] == PROGRESS_SCHEMA
        assert summary["tracks"] >= 1

    def test_keeps_the_answers_that_were_recorded(self, studied_tracker, tracker, stored, tmp_path: Path) -> None:
        backup = export_progress(studied_tracker, tmp_path / "backup.json")
        expected = _counters(stored)

        import_progress(tracker, backup, replace=True)

        assert _counters(stored) == expected

    def test_writes_absolute_counters_not_deltas(self, studied_tracker, stored, tmp_path: Path) -> None:
        """Re-importing the same backup must not double count.

        The counters in an export are totals, not increments.  Feeding them
        back through the delta path would add them to the values already
        stored, so a second import would report twice the answers given.
        """
        backup = export_progress(studied_tracker, tmp_path / "backup.json")
        import_progress(studied_tracker, backup, replace=True)
        after_first = _counters(stored)

        import_progress(studied_tracker, backup, replace=True)
        after_second = _counters(stored)

        assert after_first == after_second

    def test_restores_reviews(self, studied_tracker, tracker, tmp_path: Path) -> None:
        backup = export_progress(studied_tracker, tmp_path / "backup.json")
        expected = len(read_json_file(backup)["review_queue"])

        summary = import_progress(tracker, backup, replace=True)

        assert summary["review_queue"] == expected

    def test_skips_a_lesson_that_is_not_installed(self, studied_tracker, tmp_path: Path) -> None:
        payload = read_json_file(export_progress(studied_tracker, tmp_path / "backup.json"))
        known = len(payload["lessons"])
        payload["lessons"].append(
            {
                "lesson_id": "xx-not-installed",
                "track_id": "xx:none",
                "status": "completed",
                "attempts": 3,
                "correct_answers": 3,
                "incorrect_answers": 0,
                "seconds_spent": 9,
                "mastery": 1.0,
            }
        )
        stranger = tmp_path / "stranger.json"
        write_json_file(stranger, payload)

        summary = import_progress(studied_tracker, stranger, replace=True)

        assert summary["lessons"] == known

    def test_a_record_without_an_id_is_skipped(self, studied_tracker, tmp_path: Path) -> None:
        payload = read_json_file(export_progress(studied_tracker, tmp_path / "backup.json"))
        lessons, reviews = len(payload["lessons"]), len(payload["review_queue"])
        payload["lessons"].append({"attempts": 4})
        payload["review_queue"].append({"wrong_count": 2})
        broken = tmp_path / "broken.json"
        write_json_file(broken, payload)

        summary = import_progress(studied_tracker, broken, replace=True)

        assert summary["lessons"] == lessons
        assert summary["review_queue"] == reviews

    def test_replace_leaves_one_copy_not_two(self, studied_tracker, stored, tmp_path: Path) -> None:
        """A second import must not double the row count or the counters."""
        backup = export_progress(studied_tracker, tmp_path / "backup.json")
        exported = read_json_file(backup)["lessons"]
        in_this_track = sum(1 for record in exported if record["track_id"] == TRACK_ID)
        import_progress(studied_tracker, backup, replace=True)
        after_first = _counters(stored)

        summary = import_progress(studied_tracker, backup, replace=True)

        assert len(after_first) == in_this_track
        assert _counters(stored) == after_first
        assert summary["lessons"] == len(exported)
        assert sum(correct for correct, _i, _s in after_first) == 2

    def test_refuses_a_file_from_another_schema(self, studied_tracker, tmp_path: Path) -> None:
        alien = tmp_path / "alien.json"
        write_json_file(alien, {"schema": "someone.else/9", "lessons": []})

        with pytest.raises(ImportError_) as caught:
            import_progress(studied_tracker, alien)

        assert caught.value.message_key == "error.importFailed"

    def test_refuses_a_file_with_no_schema(self, studied_tracker, tmp_path: Path) -> None:
        bare = tmp_path / "bare.json"
        write_json_file(bare, {"lessons": []})

        with pytest.raises(ImportError_):
            import_progress(studied_tracker, bare)

    def test_a_bad_counter_falls_back_instead_of_crashing(self, studied_tracker, tmp_path: Path) -> None:
        payload = read_json_file(export_progress(studied_tracker, tmp_path / "backup.json"))
        for record in payload["lessons"]:
            record["correct_answers"] = "many"
            record["mastery"] = "high"
        odd = tmp_path / "odd.json"
        write_json_file(odd, payload)

        summary = import_progress(studied_tracker, odd, replace=True)

        assert summary["lessons"] == len(payload["lessons"])

    def test_a_negative_counter_is_clamped(self, studied_tracker, stored, tmp_path: Path) -> None:
        payload = read_json_file(export_progress(studied_tracker, tmp_path / "backup.json"))
        for record in payload["lessons"]:
            record["correct_answers"] = -5
            record["seconds_spent"] = -5
        odd = tmp_path / "negative.json"
        write_json_file(odd, payload)

        import_progress(studied_tracker, odd, replace=True)

        assert all(correct >= 0 and seconds >= 0 for correct, _i, seconds in _counters(stored))

    def test_rollups_are_refreshed(self, studied_tracker, stored, tmp_path: Path) -> None:
        """The track summary must exist after a replace-import.

        ``replace=True`` empties the aggregate table before restoring.  If the
        rebuild then read its track list from that emptied table it would find
        nothing to rebuild, and the learner would see an empty progress screen
        after importing a perfectly good backup.
        """
        backup = export_progress(studied_tracker, tmp_path / "backup.json")
        exported = read_json_file(backup)["tracks"]

        summary = import_progress(studied_tracker, backup, replace=True)

        rollups = stored.all_track_progress()
        assert summary["tracks"] == len(exported) == len(rollups)
        assert any(row.correct_answers for row in rollups)
        this_track = next(row for row in rollups if row.track_id == TRACK_ID)
        assert this_track.correct_answers == 2
        assert this_track.incorrect_answers == 1


class TestSummary:
    def test_counts_each_section(self) -> None:
        payload = {
            "tracks": [{"track_id": "en:grade1"}],
            "lessons": [{"lesson_id": "a"}, {"lesson_id": "b"}],
            "review_queue": [{"symbol_key": "dot1"}],
        }

        assert summarise_payload(payload) == {"tracks": 1, "lessons": 2, "review_queue": 1}

    def test_a_missing_section_counts_zero(self) -> None:
        assert summarise_payload({}) == {"tracks": 0, "lessons": 0, "review_queue": 0}

    def test_a_wrong_type_counts_zero(self) -> None:
        assert summarise_payload({"lessons": "none"})["lessons"] == 0
