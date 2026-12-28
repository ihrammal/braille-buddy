import hashlib
from pathlib import Path
from unittest import mock

import pytest

from app.updates import (
    UpdateInfo,
    download_update,
    launch_installer,
    newer_release,
    parse_release,
    version_tuple,
)
import app.updates as updates


def test_numeric_versions_and_rejected_tags():
    assert version_tuple("v1.10.0") > version_tuple("1.9.0")
    assert version_tuple("v1.0.1.1") > version_tuple("1.0.1")
    assert version_tuple("1.0.1") == version_tuple("v1.0.1.0")
    for value in ("latest", "v1.2.3-beta", "1.2", "1.2.3\n"):
        assert version_tuple(value) is None


def test_only_newer_stable_published_releases():
    assert newer_release({"tag_name": "v1.1.0"}, "1.0.1") == "v1.1.0"
    assert newer_release({"tag_name": "v1.0.1.1"}, "1.0.1") == "v1.0.1.1"
    for payload in (
        {"tag_name": "v1.0.1"},
        {"tag_name": "v1.0.0"},
        {"tag_name": "v2.0.0", "draft": True},
        {"tag_name": "v2.0.0", "prerelease": True},
        {},
    ):
        assert newer_release(payload, "1.0.1") is None


def test_parse_release_extracts_installer_and_sha256():
    digest = "a" * 64
    payload = {
        "tag_name": "v1.0.2",
        "body": "Bug fixes",
        "html_url": "https://github.com/ihrammal/braille-buddy/releases/tag/v1.0.2",
        "assets": [
            {
                "name": "BrailleBuddy-Setup-1.0.2_QA.exe",
                "browser_download_url": "https://example.com/qa.exe",
                "digest": f"sha256:{'b' * 64}",
                "size": 100,
            },
            {
                "name": "BrailleBuddy-Setup-1.0.2.exe",
                "browser_download_url": "https://example.com/BrailleBuddy-Setup-1.0.2.exe",
                "digest": f"sha256:{digest}",
                "size": 200,
            },
        ],
    }
    info = parse_release(payload, "1.0.1")
    assert info is not None
    assert info.tag == "v1.0.2"
    assert info.version == "1.0.2"
    assert info.sha256 == digest
    assert info.size == 200
    assert info.can_verify is True
    assert info.download_url.endswith("BrailleBuddy-Setup-1.0.2.exe")


def test_network_failure_is_silent(monkeypatch):
    def offline(*args, **kwargs):
        raise TimeoutError("offline")
    monkeypatch.setattr(updates, "urlopen", offline)
    worker = updates.UpdateCheck("1.0.1")
    offered = []
    worker.available.connect(offered.append)
    worker.run()
    assert offered == []


def test_network_check_is_bounded_and_emits_new_stable_version(monkeypatch):
    monkeypatch.setattr(updates, 'API_URL', 'https://example.com/releases.json')
    monkeypatch.setattr(updates, 'RELEASES_URL', 'https://example.com/releases')

    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self, limit):
            assert limit == 256_000
            return b'[{"tag_name":"v1.2.0","draft":false,"prerelease":true},{"tag_name":"v1.1.0"}]'

    def online(request, timeout):
        assert timeout == 8
        assert request.full_url == updates.API_URL
        return Response()

    monkeypatch.setattr(updates, "urlopen", online)
    worker = updates.UpdateCheck("1.0.1")
    offered = []
    found = []
    worker.available.connect(offered.append)
    worker.update_found.connect(found.append)
    worker.run()
    assert offered == ["v1.1.0"]
    assert len(found) == 1 and found[0].tag == "v1.1.0"


def test_download_update_verifies_sha256_and_rejects_bad_data(tmp_path: Path):
    class FakeResponse:
        def __init__(self, chunks, status=200):
            self._chunks = list(chunks)
            self.status = status
        def read(self, _size=-1):
            return self._chunks.pop(0) if self._chunks else b""
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False

    body = b"hello-" + b"world"
    digest = hashlib.sha256(body).hexdigest()
    info = UpdateInfo("v1.0.2", "1.0.2", "", "https://example.com/setup.exe", digest, len(body))
    target = tmp_path / "BrailleBuddy-Setup-1.0.2.exe"
    with mock.patch("app.updates.urlopen", return_value=FakeResponse([b"hello-", b"world"])):
        saved = download_update(info, target)
    assert saved == target
    assert target.read_bytes() == body
    assert not target.with_suffix(".exe.part").exists()

    bad_target = tmp_path / "bad.exe"
    with mock.patch("app.updates.urlopen", return_value=FakeResponse([b"corrupt"])):
        with pytest.raises(RuntimeError, match="SHA-256"):
            download_update(info, bad_target)
    assert not bad_target.exists()
    assert not bad_target.with_suffix(".exe.part").exists()

    insecure = UpdateInfo("v1.0.2", "1.0.2", "", "http://example.com/setup.exe", digest, len(body))
    with pytest.raises(ValueError, match="HTTPS"):
        download_update(insecure, tmp_path / "insecure.exe")

    unverified = UpdateInfo("v1.0.2", "1.0.2", "", "https://example.com/setup.exe", "", len(body))
    with pytest.raises(ValueError, match="SHA-256"):
        download_update(unverified, tmp_path / "unverified.exe")

    with pytest.raises(FileNotFoundError):
        launch_installer(tmp_path / "missing.exe")


def test_launch_installer_silent_passes_relaunch_flags(tmp_path: Path):
    installer = tmp_path / "BrailleBuddy-Setup-1.0.3.exe"
    installer.write_bytes(b"exe")
    log_path = tmp_path / "logs" / "update.log"
    with mock.patch("app.updates.subprocess.Popen") as popen:
        launch_installer(installer, silent=True, relaunch=True, log_path=log_path)
    args = popen.call_args.args[0]
    assert args[0] == str(installer)
    assert "/VERYSILENT" in args
    assert "/SUPPRESSMSGBOXES" in args
    assert "/NORESTART" in args
    assert "/CLOSEAPPLICATIONS" in args
    assert "/RELAUNCH=1" in args
    assert f"/LOG={log_path}" in args
