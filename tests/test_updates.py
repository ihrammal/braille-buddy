from app.updates import newer_release, version_tuple
import app.updates as updates


def test_numeric_versions_and_rejected_tags():
    assert version_tuple("v1.10.0") > version_tuple("1.9.0")
    assert version_tuple("v1.0.1.1") > version_tuple("1.0.1")
    assert version_tuple("1.0.1") == version_tuple("v1.0.1.0")
    for value in ("latest", "v1.2.3-beta", "1.2", "1.2.3\n"):
        assert version_tuple(value) is None


def test_only_newer_published_releases_including_preview_channel():
    assert newer_release({"tag_name": "v1.1.0"}, "1.0.1") == "v1.1.0"
    for payload in ({"tag_name": "v1.0.1"}, {"tag_name": "v1.0.0"},
                    {"tag_name": "v2.0.0", "draft": True}, {}):
        assert newer_release(payload, "1.0.1") is None
    assert newer_release({"tag_name": "v2.0.0", "prerelease": True}, "1.0.1") == "v2.0.0"


def test_network_failure_is_silent(monkeypatch):
    def offline(*args, **kwargs):
        raise TimeoutError("offline")
    monkeypatch.setattr(updates, "urlopen", offline)
    worker = updates.UpdateCheck("1.0.1")
    offered = []
    worker.available.connect(offered.append)
    worker.run()
    assert offered == []


def test_network_check_is_bounded_and_emits_new_version(monkeypatch):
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
    worker.available.connect(offered.append)
    worker.run()
    assert offered == ["v1.2.0"]
