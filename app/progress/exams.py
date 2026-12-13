"""Versioned final exams and durable, local course-completion certificates."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import base64
import json
from pathlib import Path
import random
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class ExamUnavailable(ValueError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ExamPlan:
    language: str
    category: str
    lesson_ids: tuple[str, ...]
    fingerprint: str
    pools: tuple[tuple, ...]

    @property
    def question_count(self):
        return min(sum(map(len, self.pools)), max(20, len(self.pools)))


@dataclass
class ExamRun:
    id: str
    plan: ExamPlan
    learner_name: str
    questions: tuple
    started_at: str
    _answers: list[bool] = field(default_factory=list)
    finished: bool = False

    @property
    def current(self):
        return None if len(self._answers) == len(self.questions) else self.questions[len(self._answers)]


class ExamService:
    def __init__(self, database, lesson_engine, tracker, policy_path: Path):
        self.database = database
        self.engine = lesson_engine
        self.tracker = tracker
        self.policy_path = Path(policy_path)
        self._runs = {}

    def policy(self):
        value = json.loads(self.policy_path.read_text(encoding='utf-8'))
        if value.get('pass_percent') != 80 or value.get('require_all_lessons') is not True:
            raise ExamUnavailable('exam.policyUnavailable')
        return value

    def plan(self, language, category):
        entries = self.engine.lessons(language, category)
        if not entries:
            raise ExamUnavailable('exam.noQuestions')
        pools, material = [], []
        for entry in entries:
            if not self.engine.safety_for(entry.lesson_id).is_safe:
                raise ExamUnavailable('exam.contentPending')
            session = self.engine.session(entry.lesson_id)
            questions = session.assessment_exercises
            if not questions:
                raise ExamUnavailable('exam.noQuestions')
            pools.append(questions)
            lesson_material = asdict(session.lesson)
            # Installation locations differ. Only teaching content and grading
            # answers define the course version, never the developer's path.
            lesson_material.pop('source_path', None)
            # Arabic explanations were added in December 2026.  A lesson
            # without them keeps the fingerprint it was approved with.
            for section in lesson_material.get('sections', ()):
                for key in ('body_ar', 'title_ar'):
                    if not section.get(key):
                        section.pop(key, None)
            material.append(dict(lesson=lesson_material,
                answers=[dict(payload=q.payload, expected=q.expected_answer,
                              cells=q.solution_cells()) for q in questions]))
        fingerprint = hashlib.sha256(json.dumps(material, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        return ExamPlan(language, category, tuple(e.lesson_id for e in entries), fingerprint, tuple(pools))

    def missing_lessons(self, plan):
        return tuple(lesson_id for lesson_id in plan.lesson_ids
                     if not (p := self.tracker.lesson_progress(lesson_id)) or not p.is_completed)

    def eligibility(self, language, category):
        try:
            plan = self.plan(language, category)
            policy = self.policy()
            if policy.get('approved_courses', {}).get(f'{language}/{category}') != plan.fingerprint:
                return 'exam.reviewPending', plan
            if self.missing_lessons(plan):
                return 'exam.lessonsIncomplete', plan
            if not policy.get('issuer_name', '').strip():
                return 'exam.issuerPending', plan
            if policy.get('signature_type') == 'image' and not policy.get('signature_review_approved'):
                return 'exam.issuerPending', plan
            return '', plan
        except ExamUnavailable as exc:
            return exc.reason, None
        except (OSError, json.JSONDecodeError, KeyError):
            return 'exam.policyUnavailable', None

    def start(self, language, category, learner_name):
        learner_name = learner_name.strip()
        if not learner_name or len(learner_name) > 100 or any(ord(c) < 32 for c in learner_name):
            raise ExamUnavailable('exam.nameRequired')
        reason, plan = self.eligibility(language, category)
        if reason:
            raise ExamUnavailable(reason)
        rng = random.SystemRandom()
        pools = [list(p) for p in plan.pools]
        for pool in pools:
            rng.shuffle(pool)
        selected = []
        while len(selected) < plan.question_count:
            for pool in pools:
                if pool and len(selected) < plan.question_count:
                    selected.append(pool.pop())
        rng.shuffle(selected)
        run = ExamRun(str(uuid4()), plan, learner_name, tuple(selected), now())
        with self.database.transaction() as connection:
            connection.execute('INSERT INTO level_exams (id,language,category,course_fingerprint,status,total,details_json,started_at) VALUES (?,?,?,?,?,?,?,?)',
                (run.id, language, category, plan.fingerprint, 'in_progress', len(selected),
                 json.dumps(dict(lessons=plan.lesson_ids, questions=[q.id for q in selected], answers=[])), run.started_at))
        self._runs[run.id] = run
        return run

    def answer(self, run, answer):
        if self._runs.get(run.id) is not run or run.finished or run.current is None:
            raise ExamUnavailable('exam.notActive')
        # Only the exercise's grader can produce the score. No caller submits
        # a claimed score, and each question accepts exactly one answer.
        correct = bool(run.current.check(answer).correct)
        answers = run._answers + [correct]
        details = dict(lessons=run.plan.lesson_ids, questions=[q.id for q in run.questions], answers=answers)
        with self.database.transaction() as connection:
            connection.execute('UPDATE level_exams SET correct=?,details_json=? WHERE id=? AND status=?',
                (sum(answers), json.dumps(details), run.id, 'in_progress'))
        run._answers.append(correct)
        if run.current is None:
            return self.finish(run)
        return None

    def finish(self, run):
        if self._runs.get(run.id) is not run or run.finished or run.current is not None:
            raise ExamUnavailable('exam.incomplete')
        reason, current_plan = self.eligibility(run.plan.language, run.plan.category)
        if reason or current_plan.fingerprint != run.plan.fingerprint:
            raise ExamUnavailable(reason or 'exam.contentChanged')
        policy = self.policy()
        stored = self.database.query_one('SELECT status,total,details_json FROM level_exams WHERE id=?', (run.id,))
        details = json.loads(stored['details_json']) if stored else {}
        answers = details.get('answers', [])
        if (not stored or stored['status'] != 'in_progress' or len(answers) != len(run.questions)
                or answers != run._answers or details.get('questions') != [q.id for q in run.questions]):
            raise ExamUnavailable('exam.incomplete')
        correct, total = sum(answers), len(run.questions)
        passed = correct * 100 >= total * policy['pass_percent']
        classification = 'excellent' if passed and correct * 100 >= total * 90 else 'pass' if passed else 'failed'
        signature = ''
        if passed and policy.get('signature_type') == 'image':
            base = self.policy_path.parent.resolve()
            image = (base / policy.get('signature_file', '')).resolve()
            if not image.is_relative_to(base) or not image.is_file() or image.stat().st_size > 2_000_000:
                raise ExamUnavailable('exam.issuerPending')
            image_data = image.read_bytes()
            if not image_data.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ExamUnavailable('exam.issuerPending')
            if hashlib.sha256(image_data).hexdigest() != policy.get('signature_review_sha256'):
                raise ExamUnavailable('exam.issuerPending')
            signature = base64.b64encode(image_data).decode('ascii')
        completed_at = now()
        snapshot = None
        with self.database.transaction() as connection:
            connection.execute('UPDATE level_exams SET status=?,completed_at=? WHERE id=?',
                ('passed' if passed else 'failed', completed_at, run.id))
            if passed:
                snapshot = dict(id='BB-'+uuid4().hex.upper(), exam_id=run.id, learner_name=run.learner_name,
                    language=run.plan.language, category=run.plan.category,
                    course_fingerprint=run.plan.fingerprint, course_version=policy['course_version'],
                    issuer_name=policy['issuer_name'], issuer_title=policy.get('issuer_title',''),
                    correct=correct, total=total, pass_percent=80, issued_at=completed_at,
                    lesson_ids=run.plan.lesson_ids, classification=classification,
                    signature_type=policy.get('signature_type','printed_name'), signature_png_base64=signature)
                connection.execute('INSERT INTO course_certificates (id,exam_id,snapshot_json,issued_at) VALUES (?,?,?,?)',
                    (snapshot['id'], run.id, json.dumps(snapshot, ensure_ascii=False), completed_at))
        run.finished = True
        del self._runs[run.id]
        return dict(passed=passed, correct=correct, total=total, classification=classification, certificate=snapshot)

    def abandon(self, run):
        if self._runs.pop(run.id, None) is run and not run.finished:
            self.database.execute('UPDATE level_exams SET status=?,completed_at=? WHERE id=?', ('abandoned', now(), run.id))
            run.finished = True

    def certificates(self, language, category):
        rows = self.database.query_all('SELECT c.snapshot_json FROM course_certificates c JOIN level_exams e ON e.id=c.exam_id WHERE e.language=? AND e.category=? ORDER BY c.issued_at DESC', (language, category))
        return [json.loads(row['snapshot_json']) for row in rows]

    def certificate(self, certificate_id):
        row = self.database.query_one('SELECT snapshot_json FROM course_certificates WHERE id=?', (certificate_id,))
        if row is None:
            raise ExamUnavailable('exam.noCertificate')
        return json.loads(row['snapshot_json'])
