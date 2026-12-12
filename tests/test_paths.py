"""Where the application looks for its files.

These tests exist because the resource root used to be computed as a fixed
number of parent directories above ``paths.py``.  That is right for a source
checkout and wrong for a wheel install, where it points into ``site-packages``
and the application starts and then finds no lessons.  Nothing failed loudly,
so the resolution is pinned here instead.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config.paths import (
    _REQUIRED_RESOURCES,
    _resource_candidates,
    _resource_root,
    get_paths,
    reset_paths_cache,
)
from app.utils.errors import ConfigurationError


@pytest.fixture(autouse=True)
def _clean_paths(monkeypatch):
    """Keep each test's environment and path cache to itself."""
    monkeypatch.delenv("BRAILLEBUDDY_RESOURCE_ROOT", raising=False)
    monkeypatch.delenv("BRAILLEBUDDY_DATA_DIR", raising=False)
    reset_paths_cache()
    yield
    reset_paths_cache()


def _make_resource_root(base: Path) -> Path:
    """A directory that looks like a complete resource bundle."""
    for name in _REQUIRED_RESOURCES:
        (base / name).mkdir(parents=True, exist_ok=True)
    return base


class TestResourceRoot:
    def test_the_source_checkout_is_usable(self, repo_root: Path) -> None:
        assert _resource_root() == repo_root
        assert get_paths().missing_resources() == []

    def test_a_full_checkout_reports_nothing_missing(self, repo_root: Path) -> None:
        assert get_paths().check_resources() is None

    def test_the_override_wins(self, tmp_path: Path, monkeypatch) -> None:
        bundle = _make_resource_root(tmp_path / "portable")
        monkeypatch.setenv("BRAILLEBUDDY_RESOURCE_ROOT", str(bundle))
        reset_paths_cache()

        assert get_paths().resource_root == bundle
        assert get_paths().missing_resources() == []

    def test_a_broken_override_is_reported(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("BRAILLEBUDDY_RESOURCE_ROOT", str(tmp_path / "empty"))
        reset_paths_cache()

        missing = get_paths().missing_resources()

        assert sorted(missing) == sorted(_REQUIRED_RESOURCES)

    def test_a_broken_override_raises_when_checked(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("BRAILLEBUDDY_RESOURCE_ROOT", str(tmp_path / "empty"))
        reset_paths_cache()

        with pytest.raises(ConfigurationError) as caught:
            get_paths().check_resources()

        assert caught.value.message_key == "error.resourcesMissing"
        assert "locales" in caught.value.detail
        assert "locales" in caught.value.technical_text()

    def test_a_partial_bundle_names_only_what_is_missing(self, tmp_path: Path, monkeypatch) -> None:
        bundle = tmp_path / "partial"
        (bundle / "locales").mkdir(parents=True)
        (bundle / "content").mkdir()
        monkeypatch.setenv("BRAILLEBUDDY_RESOURCE_ROOT", str(bundle))
        reset_paths_cache()

        assert get_paths().missing_resources() == ["standards"]

    def test_the_override_is_the_only_candidate(self, tmp_path: Path, monkeypatch) -> None:
        """An explicit override must not silently fall back to a guess.

        Falling back would start the application against the wrong lessons, and
        the learner would be told their data was missing rather than that the
        pointer was wrong.
        """
        monkeypatch.setenv("BRAILLEBUDDY_RESOURCE_ROOT", str(tmp_path / "nowhere"))
        reset_paths_cache()

        assert _resource_candidates() == [(tmp_path / "nowhere").resolve()]

    def test_candidates_are_real_distinct_paths(self) -> None:
        candidates = _resource_candidates()

        assert candidates
        assert all(isinstance(candidate, Path) for candidate in candidates)
        assert len(candidates) == len(set(candidates))


class TestDataRoot:
    def test_the_override_redirects_user_data(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path / "learner"))
        reset_paths_cache()

        paths = get_paths()

        assert paths.data_root == (tmp_path / "learner").resolve()

    def test_writable_directories_are_created(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path / "learner"))
        reset_paths_cache()
        paths = get_paths()

        for directory in (paths.database_dir, paths.backups_dir, paths.exports_dir, paths.logs_dir):
            assert directory.is_dir()

    def test_creating_the_directories_twice_is_harmless(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path / "learner"))
        reset_paths_cache()
        paths = get_paths()
        sentinel = paths.exports_dir / "keep.json"
        sentinel.write_text("{}", encoding="utf-8")

        paths.ensure_writable_dirs()

        assert sentinel.read_text(encoding="utf-8") == "{}"

    def test_an_existing_file_is_not_destroyed(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path / "learner"))
        reset_paths_cache()
        paths = get_paths()
        database = paths.database_file
        database.write_text("not really a database", encoding="utf-8")

        paths.ensure_writable_dirs()

        assert database.read_text(encoding="utf-8") == "not really a database"


class TestDescribe:
    def test_it_names_the_important_paths(self, repo_root: Path) -> None:
        described = get_paths().describe()

        assert described["resource_root"] == str(repo_root)
        assert set(described) == {
            "resource_root",
            "data_root",
            "standards",
            "content",
            "database",
            "logs",
        }

    def test_the_exports_directory_is_where_the_screen_looks(self, repo_root: Path) -> None:
        paths = get_paths()

        assert paths.exports_dir.is_relative_to(paths.data_root)


class TestCaching:
    def test_the_table_is_memoised(self, repo_root: Path) -> None:
        assert get_paths() is get_paths()

    def test_resetting_rebuilds_it(self, tmp_path: Path, monkeypatch) -> None:
        first = get_paths()
        monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path / "elsewhere"))
        reset_paths_cache()

        assert get_paths() is not first


class TestLoggingFollowsTheDataRoot:
    """The log, the database and the exports share one root.

    The log used to be written to a hard-coded home folder.  A learner who
    redirected the data root to a removable drive - to keep a learner's data
    off a shared machine, say - then had a log in their home folder, and a
    support request asking for it came up empty.
    """

    def test_the_log_directory_is_under_the_data_root(self, tmp_path: Path, monkeypatch) -> None:
        from app.utils.logging_setup import log_directory

        monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path / "learner"))
        reset_paths_cache()

        assert log_directory() == get_paths().logs_dir

    def test_the_log_file_lands_beside_the_database(self, tmp_path: Path, monkeypatch) -> None:
        from app.utils.logging_setup import log_directory

        monkeypatch.setenv("BRAILLEBUDDY_DATA_DIR", str(tmp_path / "learner"))
        reset_paths_cache()
        paths = get_paths()

        log_file = log_directory() / "braillebuddy.log"

        assert log_file.parent.parent == paths.data_root
        assert paths.database_file.parent.parent == paths.data_root

    def test_an_explicit_directory_still_wins(self, tmp_path: Path) -> None:
        from app.utils.logging_setup import log_directory

        target = log_directory(tmp_path / "elsewhere")

        assert target == tmp_path / "elsewhere" / "logs"
        assert target.is_dir()
