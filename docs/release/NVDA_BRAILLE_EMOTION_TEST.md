# NVDA and Braille Emotion acceptance check

The detailed Arabic checklist is [NVDA_CHECKLIST_AR.txt](NVDA_CHECKLIST_AR.txt).
Record actual results in [NVDA_RESULTS.txt](NVDA_RESULTS.txt); every item starts
as NOT TESTED. The first phase can be tested on the review build now; certificate
issuance and final installation acceptance follow the relevant approvals.

Run this after Iman's content corrections are applied and the test build is ready. No device testing is claimed by automated checks. The chosen acceptance setup is NVDA with Braille Emotion as Iman's Braille display; record the actual connection and versions. JAWS is optional additional compatibility coverage, not a substitute for this chosen setup.

Build filename/hash: __________
Windows version: __________
NVDA version: __________
Braille Emotion version/device/connection: __________
Date and tester: __________

For every step record PASS, FAIL or NOT TESTED, and the spoken/Braille result if it fails.

1. Start the app with NVDA running and the display connected. Confirm the welcome message, window title, focus and selected interface language are understandable.
2. Use only the keyboard to open settings, change Arabic/English, change the learning track and return home. Check focus visibility, reading order and Arabic right-to-left layout. No control should trap focus.
3. Open an Arabic letter lesson and an English letter lesson. Confirm the exercise target is spoken and displayed before entry without unexpectedly revealing its answer.
4. Enter a complete correct answer, an incorrect answer and an empty answer. Check that feedback is spoken, displayed and associated with the current exercise. Confirm that partial/missing Braille cells are rejected.
5. In a reference lesson with multiple cells, enter cells in order. Test reversed order, one omitted cell, and an extra cell. Correctness must reflect the complete sequence.
6. Test an approved Word math example containing a blank cell. Confirm the blank is preserved in display and input. Test a fraction, a power and a root example.
7. Test the complete water example and an element symbol. Confirm indicators and every cell are preserved. Compare with the approved source.
8. Read the context/rule lessons. Navigate headings and explanations, then answer their exact-source exercises. Confirm text direction and numeric dot order remain understandable.
9. Confirm the app distinguishes display navigation from answer entry using the actual NVDA/Braille Emotion setup. Record which keys work; do not infer hardware support from on-screen Braille alone.
10. Save progress, close and reopen the app. Confirm settings and progress persist and announcements remain usable.
11. Test offline startup and any update-check message. Check that the learner can continue without a network connection.
12. Install an update over the prior test build. Confirm progress/settings remain. Test uninstall/reinstall in a test account with a backup of real learning data.

For a defect, record: lesson ID, exercise ID, interface language, learning language, exact steps, expected speech/Braille, actual speech/Braille, and whether keyboard operation can recover.

13. After exam scope and signature approval, complete all required lessons in a test track. Open Exams and certificates with Alt+8. Check the learner-name label, eligibility announcement, question number, answer entry and focus after submission. Writing questions must not disclose their answer. Cancel one exam and confirm it awards no certificate.
14. Finish test exams below 80%, at 80%, and at 90% or higher. Confirm only passing results issue certificates and Excellent / ممتاز appears at 90% or higher. Save PDF and accessible HTML. Read the HTML with NVDA, check name/level/score/signature description, restart the app and download the same certificate again.

Final decision: acceptable / fixes required / incomplete.
