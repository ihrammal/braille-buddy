"""Keyboard-accessible final exams and certificate downloads."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton

from app.progress.certificates import export_certificate
from app.progress.exams import ExamUnavailable
from app.ui.screens.base import Screen
from app.ui.widgets.exercise_view import ExerciseView


class ExamsScreen(Screen):
    screen_id = 'exams'

    def __init__(self, context, parent=None):
        super().__init__(context, parent)
        self._run = None
        self._certificate_ids = []
        self.build()
        self.retranslate()

    def title(self):
        return self.tr('exam.title')

    def build(self):
        layout = self.layout()
        self._heading = QLabel(self)
        self._heading.setWordWrap(True)
        layout.addWidget(self._heading)
        self._requirements = QLabel(self)
        self._requirements.setWordWrap(True)
        layout.addWidget(self._requirements)
        self._status = QLabel(self)
        self._status.setWordWrap(True)
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self._status)
        self._name_label = QLabel(self)
        self._name = QLineEdit(self)
        self._name.setObjectName('certificateLearnerName')
        self._name.setMaxLength(100)
        self._name_label.setBuddy(self._name)
        layout.addWidget(self._name_label)
        layout.addWidget(self._name)
        self._view = ExerciseView(self.context.translator, self, exam_mode=True)
        self._view.setVisible(False)
        layout.addWidget(self._view, 1)
        buttons = QHBoxLayout()
        self._start = QPushButton(self)
        self._start.setObjectName('startLevelExam')
        self._start.clicked.connect(self.start)
        self._submit = QPushButton(self)
        self._submit.setObjectName('submitExamAnswer')
        self._submit.clicked.connect(self.submit)
        self._submit.setVisible(False)
        self._cancel = QPushButton(self)
        self._cancel.clicked.connect(self.cancel)
        self._cancel.setVisible(False)
        for button in (self._start, self._submit, self._cancel):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self._cert_label = QLabel(self)
        layout.addWidget(self._cert_label)
        self._certificates = QListWidget(self)
        self._certificates.setObjectName('earnedCertificates')
        self._certificates.currentRowChanged.connect(self._selected)
        layout.addWidget(self._certificates)
        self._download = QPushButton(self)
        self._download.setObjectName('downloadCertificate')
        self._download.clicked.connect(self.download)
        self._download.setEnabled(False)
        layout.addWidget(self._download)

    def retranslate(self):
        self._heading.setText(self.title())
        self._requirements.setText(self.tr('exam.requirements'))
        self._name_label.setText(self.tr('exam.learnerName'))
        self._name.setAccessibleName(self.tr('exam.learnerName'))
        self._name.setAccessibleDescription(self.tr('exam.namePrivacy'))
        self._start.setText(self.tr('exam.start'))
        self._submit.setText(self.tr('exam.submit'))
        self._cancel.setText(self.tr('exam.cancel'))
        self._download.setText(self.tr('exam.download'))
        self._cert_label.setText(self.tr('exam.certificates'))
        self._certificates.setAccessibleName(self.tr('exam.certificates'))
        self._view._tr = self.context.translator.tr
        if self._run:
            self._show_question()
        else:
            self.became_active()

    def _message(self, text):
        self._status.setText(text)
        self._status.setAccessibleName(text)
        self.say(text, visible=True)

    def became_active(self):
        if self._run:
            return
        service = self.context.exams
        reason, plan = (service.eligibility(self.context.language,self.context.category)
                        if service else ('exam.reviewPending',None))
        message = self.tr(reason) if reason else self.tr('exam.ready',total=plan.question_count)
        self._status.setText(message)
        self._status.setAccessibleName(message)
        self._start.setEnabled(not reason)
        self._refresh_certificates()

    def start(self):
        if self._run or not self.context.exams:
            return
        if not self.context.is_unlocked():
            self.navigate.emit("license")
            return
        try:
            self._run = self.context.exams.start(self.context.language,self.context.category,self._name.text())
        except ExamUnavailable as exc:
            self._message(self.tr(exc.reason))
            return
        self._start.setEnabled(False)
        self._name.setEnabled(False)
        self._download.setEnabled(False)
        self._view.setVisible(True)
        self._submit.setVisible(True)
        self._cancel.setVisible(True)
        self._show_question()

    def _show_question(self):
        question = self._run.current
        self._view.show_exercise(question)
        self._message(self.tr('exam.question',current=len(self._run._answers)+1,total=len(self._run.questions)))
        self.say(question.spoken_prompt())
        # The view's answer control is reachable next in the normal tab order.
        from app.exercises.base import AnswerKind
        if question.answer_kind == AnswerKind.CELLS:
            self._view._input.setFocus(Qt.FocusReason.OtherFocusReason)
        elif question.answer_kind == AnswerKind.SELECT:
            buttons = self._view._group.buttons()
            if buttons:
                buttons[0].setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self._view._line.setFocus(Qt.FocusReason.OtherFocusReason)

    def submit(self):
        if not self._run:
            return
        self._submit.setEnabled(False)
        try:
            outcome = self.context.exams.answer(self._run,self._view.current_answer())
        except ExamUnavailable as exc:
            self._message(self.tr(exc.reason))
            self.context.exams.abandon(self._run)
            self._end_ui()
            return
        except (ValueError, TypeError):
            self._message(self.tr('exam.invalidAnswer'))
            return
        finally:
            self._submit.setEnabled(True)
        if outcome is None:
            self._show_question()
            return
        score = f"{100*outcome['correct']/outcome['total']:.1f}"
        if outcome['passed']:
            key = 'exam.excellentResult' if outcome['classification']=='excellent' else 'exam.passedResult'
        else:
            key = 'exam.failedResult'
        self._end_ui()
        self._refresh_certificates()
        self.changed.emit()
        # The window refreshes the active screen on changed. Announce the
        # final result afterwards so that refresh cannot replace it with Ready.
        self._message(self.tr(key,score=score))

    def _end_ui(self):
        self._run = None
        self._view.setVisible(False)
        self._submit.setVisible(False)
        self._cancel.setVisible(False)
        self._name.setEnabled(True)
        self._start.setEnabled(True)

    def cancel(self):
        self.leave()
        self.became_active()
        self._message(self.tr('exam.cancelled'))

    def is_in_progress(self):
        return self._run is not None

    def leave(self):
        if self._run:
            self.context.exams.abandon(self._run)
            self._end_ui()

    def _refresh_certificates(self):
        self._certificates.clear()
        records = self.context.exams.certificates(self.context.language,self.context.category) if self.context.exams else []
        self._certificate_ids = [record['id'] for record in records]
        for record in records:
            grade = self.tr('exam.excellent') if record.get('classification')=='excellent' else self.tr('exam.passed')
            self._certificates.addItem(f"{record['learner_name']} — {grade} — {record['issued_at'][:10]}")
        if records:
            self._certificates.setCurrentRow(0)

    def _selected(self, index):
        self._download.setEnabled(not self._run and 0 <= index < len(self._certificate_ids))

    def download(self):
        index = self._certificates.currentRow()
        if self._run or not 0 <= index < len(self._certificate_ids):
            return
        certificate_id = self._certificate_ids[index]
        path, selected = QFileDialog.getSaveFileName(self,self.tr('exam.download'),certificate_id+'.pdf',
            self.tr('exam.fileTypes'))
        if not path:
            return
        from pathlib import Path
        if not Path(path).suffix:
            path += '.html' if '*.html' in selected else '.pdf'
        try:
            export_certificate(self.context.exams,certificate_id,path)
        except (OSError,ValueError):
            self._message(self.tr('exam.exportFailed'))
            return
        self._message(self.tr('exam.saved'))
