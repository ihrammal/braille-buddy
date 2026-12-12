import json

import pytest

import scripts.apply_exam_review as review


@pytest.fixture
def draft(tmp_path, monkeypatch):
    (tmp_path/'review_for_iman').mkdir()
    (tmp_path/'assets').mkdir()
    sheet=tmp_path/'review_for_iman/08-test.txt'
    sheet.write_text('اسم المراجعة: \nتاريخ المراجعة: \nالمعرف: exam-course-ar-math\nالبصمة: expected\nالقرار: موافق\n',encoding='utf-8')
    policy=tmp_path/'assets/exam_policy.json'
    policy.write_text(json.dumps(dict(approved_courses={'en/grade1':'unchanged'},signature_review_approved=True)),encoding='utf-8')
    monkeypatch.setattr(review,'plans',lambda root:[dict(id='exam-course-ar-math',language='ar',category='math',fingerprint='expected')])
    return tmp_path,sheet,policy


def test_missing_attribution_still_requires_explicit_evidence(draft):
    root,sheet,policy=draft
    before=policy.read_bytes()
    with pytest.raises(ValueError,match='Reviewer name and date'):
        review.apply(root,write=True,sheet=sheet.name)
    with pytest.raises(ValueError,match='confirmation note'):
        review.apply(root,write=True,sheet=sheet.name,reviewer='Iman Rammal',review_date='2026-10-29')
    assert policy.read_bytes()==before


def test_chat_attribution_preserves_sheet_and_records_provenance(draft):
    root,sheet,policy=draft
    original=sheet.read_bytes()
    args=dict(write=True,sheet=sheet.name,reviewer='Iman Rammal',review_date='2026-10-29',confirmation_note='User explicitly confirmed completion and instructed application in chat.')
    for _ in range(2):
        assert review.apply(root,**args)==['exam-course-ar-math']
    assert sheet.read_bytes()==original
    data=json.loads(policy.read_text())
    assert data['approved_courses']=={'en/grade1':'unchanged','ar/math':'expected'}
    assert data['signature_review_approved'] is True
    assert len(data['review_evidence'])==1
    assert data['review_evidence'][0]['method']=='REVIEW_SHEET_PLUS_CHAT_CONFIRMATION'


def test_chat_confirmation_cannot_override_stale_fingerprint(draft):
    root,sheet,policy=draft
    sheet.write_text(sheet.read_text(encoding='utf-8').replace('expected','stale'),encoding='utf-8')
    before=policy.read_bytes()
    with pytest.raises(ValueError,match='changed or unavailable'):
        review.apply(root,write=True,sheet=sheet.name,reviewer='Iman Rammal',review_date='2026-10-29',confirmation_note='Explicit approval')
    assert policy.read_bytes()==before
