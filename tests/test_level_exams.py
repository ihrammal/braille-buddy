import json
from pathlib import Path

import pytest

from app.progress.exams import ExamService, ExamUnavailable
from app.progress.certificates import certificate_html, export_certificate

ROOT=Path(__file__).resolve().parent.parent


def test_image_signature_is_frozen_and_pdf_has_readable_text(exams,tmp_path,qapp):
    import hashlib
    import fitz
    signature=ROOT/'assets/signature-iman.png'
    if not signature.is_file():
        pytest.skip('the signature picture is kept off the public repository')
    image=signature.read_bytes()
    (tmp_path/'signature.png').write_bytes(image)
    policy=exams.policy()
    policy.update(signature_type='image',signature_file='signature.png',signature_review_approved=True,
                  signature_review_sha256=hashlib.sha256(image).hexdigest())
    exams.policy_path.write_text(json.dumps(policy),encoding='utf-8')
    _,result=take(exams,18)
    snapshot=result['certificate']
    assert snapshot['signature_png_base64']
    output=tmp_path/'excellent.pdf'
    export_certificate(exams,snapshot['id'],output)
    with fitz.open(output) as document:
        assert len(document)==1
        text=document[0].get_text()
        assert 'Excellent' in text and 'Iman Rammal' in text
        assert '90.0' in text
    (tmp_path/'signature.png').write_bytes(image+b'changed')
    run=exams.start('en','grade1','Another learner')
    with pytest.raises(ExamUnavailable):
        while run.current is not None:
            exams.answer(run,run.current.expected_answer)
    assert len(exams.certificates('en','grade1'))==1


def test_signed_exam_approvals_preserve_reviewed_fingerprints():
    policy=json.loads((ROOT/'assets/exam_policy.json').read_text(encoding='utf-8'))
    reviewed=json.loads((ROOT/'source_material/review/exam-blueprints-2026-10-28.json').read_text(encoding='utf-8'))
    approved=dict(policy['approved_courses'])
    # Nemeth was approved separately on 13 December 2026 (signed sheets in
    # source_material/review_archive/iman-2026-12-13).
    nemeth=approved.pop('nemeth/math')
    assert approved=={f"{r['language']}/{r['category']}":r['fingerprint'] for r in reviewed['plans'] if 'fingerprint' in r}
    assert any('exam-course-nemeth-math' in e['approved_items'] and e['date']=='2026-12-13'
               for e in policy['review_evidence'])
    assert len(nemeth)==64
    assert policy['signature_review_approved'] is True


@pytest.mark.parametrize('language,category',[(language,category) for language in ('ar','en')
    for category in ('foundational','grade1','grade2','math','science')]+[('nemeth','math')])
def test_approved_release_courses_keep_completion_gate_and_issue_test_certificate(
        database,lesson_engine,tracker,language,category):
    service=ExamService(database,lesson_engine,tracker,ROOT/'assets/exam_policy.json')
    reason,plan=service.eligibility(language,category)
    assert reason=='exam.lessonsIncomplete'
    assert not service.certificates(language,category)
    for lesson_id in plan.lesson_ids:
        database.execute('INSERT OR REPLACE INTO lesson_progress (lesson_id,track_id,status) VALUES (?,?,?)',
            (lesson_id,f'{language}:{category}','completed'))
    assert service.eligibility(language,category)[0]==''
    run=service.start(language,category,'TEST ONLY — temporary learner')
    while run.current is not None:
        result=service.answer(run,run.current.expected_answer)
    assert result['passed'] is True
    assert result['classification']=='excellent'
    certificates=service.certificates(language,category)
    assert len(certificates)==1
    assert certificates[0]['course_fingerprint']==plan.fingerprint
    assert certificates[0]['signature_png_base64']


@pytest.fixture
def exams(database,lesson_engine,tracker,tmp_path):
    policy=tmp_path/'policy.json'
    policy.write_text(json.dumps(dict(course_version='test-1',pass_percent=80,require_all_lessons=True,
        issuer_name='Iman Rammal',issuer_title='Braille Specialist',signature_type='printed_name',approved_courses={})),encoding='utf-8')
    service=ExamService(database,lesson_engine,tracker,policy)
    plan=service.plan('en','grade1')
    data=service.policy();data['approved_courses']['en/grade1']=plan.fingerprint
    policy.write_text(json.dumps(data),encoding='utf-8')
    for lesson_id in plan.lesson_ids:
        database.execute('INSERT OR REPLACE INTO lesson_progress (lesson_id,track_id,status) VALUES (?,?,?)',
                         (lesson_id,'en:grade1','completed'))
    return service


def take(service, correct_count):
    run=service.start('en','grade1','Learner Name')
    count=0
    while run.current is not None:
        answer=run.current.expected_answer if count<correct_count else None
        result=service.answer(run,answer)
        count+=1
    return run,result


@pytest.mark.parametrize('correct,passed,classification',[(15,False,'failed'),(16,True,'pass'),(17,True,'pass'),(18,True,'excellent'),(20,True,'excellent')])
def test_exact_thresholds_and_certificate(exams,correct,passed,classification):
    run,result=take(exams,correct)
    assert len(run.questions)==20
    assert result['passed']==passed
    assert result['classification']==classification
    records=exams.certificates('en','grade1')
    assert len(records)==int(passed)
    if passed:
        assert records[0]['correct']==correct
        assert records[0]['classification']==classification
        assert records[0]['issuer_title']=='Braille Specialist'
        assert records[0]['course_fingerprint']==run.plan.fingerprint
        with pytest.raises(ExamUnavailable):exams.finish(run)


def test_incomplete_lessons_and_changed_course_are_not_certified(exams):
    plan=exams.plan('en','grade1')
    exams.database.execute('UPDATE lesson_progress SET status=? WHERE lesson_id=?',('in_progress',plan.lesson_ids[0]))
    assert exams.eligibility('en','grade1')[0]=='exam.lessonsIncomplete'
    with pytest.raises(ExamUnavailable):exams.start('en','grade1','Learner')
    assert not exams.certificates('en','grade1')
    data=exams.policy();data['approved_courses']['en/grade1']='old-content'
    exams.policy_path.write_text(json.dumps(data),encoding='utf-8')
    assert exams.eligibility('en','grade1')[0]=='exam.reviewPending'


def test_partial_or_abandoned_exam_never_issues_certificate(exams):
    run=exams.start('en','grade1','Learner')
    exams.answer(run,run.current.expected_answer)
    with pytest.raises(ExamUnavailable):exams.finish(run)
    exams.abandon(run)
    with pytest.raises(ExamUnavailable):exams.answer(run,None)
    assert not exams.certificates('en','grade1')


def test_all_required_lessons_are_sampled_and_results_survive_restart(exams,tmp_path,qapp):
    run,result=take(exams,20)
    assert len({q.id for q in run.questions})==20
    # At least one assessment question from every lesson, before adding extras.
    for pool in run.plan.pools:
        assert any(q.id in {p.id for p in pool} for q in run.questions)
    restarted=ExamService(exams.database,exams.engine,exams.tracker,exams.policy_path)
    certificate=restarted.certificates('en','grade1')[0]
    destination=tmp_path/'completion.pdf'
    export_certificate(restarted,certificate['id'],destination)
    assert destination.read_bytes().startswith(b'%PDF')
    text=certificate_html(certificate)
    assert 'Excellent' in text and 'Braille Specialist' in text
    assert certificate['id'] in text
    # Subsequent issuer configuration cannot change a previously issued record.
    data=exams.policy();data['issuer_name']='Changed issuer';exams.policy_path.write_text(json.dumps(data),encoding='utf-8')
    assert restarted.certificate(certificate['id'])['issuer_name']=='Iman Rammal'


def test_certificate_html_escapes_names_and_cannot_export_arbitrary_record(exams,tmp_path):
    _,result=take(exams,20)
    snapshot=dict(result['certificate'],learner_name='<script>alert(1)</script>')
    assert '<script>' not in certificate_html(snapshot)
    with pytest.raises(ExamUnavailable):export_certificate(exams,'not-issued',tmp_path/'forged.html')
    assert not (tmp_path/'forged.html').exists()


def test_exam_view_hides_explanations_and_written_answer(exams,qapp):
    from app.config.i18n import get_translator
    from app.ui.widgets.exercise_view import ExerciseView
    from app.ui.widgets.braille_widgets import BrailleStripView
    from app.exercises.types import WriteExercise
    from PySide6.QtWidgets import QLabel
    exercise=WriteExercise(dict(type='write',id='question',symbol='a',solution=[[1]],
        explanation='ANSWER SECRET: dots 1'))
    view=ExerciseView(get_translator(),exam_mode=True)
    view.show_exercise(exercise)
    assert not view.findChildren(BrailleStripView)
    assert not any('ANSWER SECRET' in label.text() for label in view.findChildren(QLabel))
    view.close()


def test_pending_scope_or_signature_cannot_issue(exams):
    data=exams.policy();data.update(signature_type='image',signature_review_approved=False)
    exams.policy_path.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ExamUnavailable):exams.start('en','grade1','Learner')
    assert not exams.certificates('en','grade1')
