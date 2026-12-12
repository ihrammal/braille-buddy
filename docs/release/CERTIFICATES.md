# Level exams and certificates

The learner chooses a learning language and level in Settings, then opens
**Exams and certificates** (Alt+8). All required lessons in that track must be
completed before starting. The instructor must first approve the course's
current question bank and certificate design.

Enter the learner's name as it should appear on the certificate. The name,
exam result and certificate are stored locally with the learner's progress.
They are not uploaded. On a shared computer, use separate Windows accounts
to keep learner records separate.

The exam selects distinct questions, including at least one from every
required lesson. The usual target is 20 questions; tracks with more than 20
lessons use at least one question per lesson. Shorter banks use all available
questions. Answers are submitted once. Writing questions hide the model
answer and explanations. The result appears after the last question.

- A score of at least 80%, with all required lessons completed, earns a
  certificate of completion for that course in the app.
- A score of at least 90% earns **Excellent / ممتاز** on the certificate.
- An incomplete, cancelled or failed exam does not issue a certificate.
- Learners can retake the exam. Existing certificates remain available.

Select an earned certificate and choose **Download certificate**. Save as PDF
for printing, or HTML for a semantic, screen-reader-friendly copy. The PDF
is not represented as a tagged accessible PDF; use HTML when reading order
and screen-reader navigation are needed. Names, date, course version, score,
classification, certificate ID and signature are frozen when issued.

The signature reads **Iman Rammal | إيمان رمال — Braille Specialist**. It is
a visual signature approved by the instructor, not a cryptographic digital
signature or an external qualification. Certificate IDs identify local
records; there is no public verification service.

## Instructor review

Certificate design and all ten current desktop exam scopes are approved as of
29 October 2026. Original sheet 05 and the four follow-up approvals in sheet 08
are preserved with their fingerprints. Sheet 08's blank attribution fields were
left unchanged; Iman's explicit chat confirmation is recorded separately in
`source_material/review/exam-approval-2026-10-29.json`.
The detailed current question pools and exact expected answers are in
`source_material/review/exam-blueprints-2026-10-28.json`. Preview PDFs and HTML
are in `artifacts/certificate-previews`; all say **PREVIEW — NOT ISSUED**.
The reusable transparent signature is
`artifacts/Iman-Rammal-Braille-Specialist-signature.png`.

The approval importer validates individual decisions against current course and
signature fingerprints. It never infers approval from a blank or rejected item.
Missing sheet attribution requires explicit recorded confirmation; it is not
filled automatically. Original historical sheets must not be reapplied over a
changed course. If teaching content changes, its stored fingerprint no longer
matches and that scope must be reviewed again. Arabic Grade 2 is now available
under the same lesson-completion and pass-score requirements as other tracks.

The dated review installer still needs actual NVDA/Braille Emotion and clean
installation/upgrade acceptance. No publication authorization has been inferred.

Back up local progress before uninstalling or changing computers; certificate
history is stored in the same local database.
