from pathlib import Path

from scripts.release_preflight import inspect

ROOT = Path(__file__).resolve().parent.parent


def test_preflight_preserves_pending_reviews_and_reports_actual_blockers():
    before = {p: p.read_bytes() for p in (ROOT / "review_for_iman").glob("*.txt")}
    report = inspect()
    assert not report["publish_ready"]
    assert sum(c["lessons"] for c in report["courses"]) == 146  # 134 + 12 Nemeth
    assert not any(c['blocked'] for c in report['courses'])
    assert all(exam["review_blueprint_current"] for exam in report["exams"])
    assert len(report['exams']) == 10
    assert all(exam["scope_approved"] for exam in report["exams"])
    assert any("NVDA" in message for message in report["blockers"])
    assert all(path.read_bytes() == content for path, content in before.items())
