# Release handoff — 18 November 2026

## Installer to test

`dist/BrailleBuddy-Review-2026-11-18.exe` (version 1.0.1)

SHA256: `812b30fcebc480b08d8b9f80d35bbdbfbb936f3cf68d6e2f836d092b91b6a43c`

Verification: 1,097 tests passed, 2 skipped. The built bundle starts and
creates its trial record. Logs are in `artifacts/verification-2026-11-18`.
Publication is still on hold until you have tested and approved this build.

## New: 30-day trial and licence keys

- BrailleBuddy works fully for 30 days from the first launch. Days left show
  on a button at the top of Home and in the window title (NVDA: Insert+T).
- From day 24 a reminder opens once a day. After day 30, lessons, practice and
  final exams are locked; starting one opens the licence dialog. Progress,
  reference, Help, Settings and downloading earned certificates keep working,
  and nothing is deleted. Nothing is interrupted mid-lesson.
- Ctrl+F12 (Application > License and purchase) shows the status, the contact
  text with iman.rammal@gmail.com, "Email to buy" (opens a bilingual email
  draft), "Copy email address", the licence-key box and Activate.
- The trial date is kept in the data folder and in the user's registry; the
  earlier date wins. Moving the clock back ends the trial.
- Keys are Ed25519-signed (`BBDY-...`). The program holds only the public key.

## Key generator (outside the project)

`D:\my apps\BrailleBuddy Key Generator` — window (English/Arabic) and command
line, bilingual customer email, `issued_keys.csv` log. **Back up
`private_key.json` offline now.** The tests check that its `keys.py` and
`ed25519.py` match the program's copies.

## Review results

- **Certificates and signature:** rendered every language/level, pass and
  Excellent, and a very long name. Fixed: the Arabic heading "دورة برايل
  بَدي" was letter-spaced, which broke the Arabic letters apart. The signature
  file matches the approved fingerprint and issuing still refuses a changed
  signature. Previews regenerated in `artifacts/certificate-previews`.
- **Licence:** MIT replaced with a bilingual end-user licence (trial, keys,
  restrictions, no warranty), keeping the LGPL rights for Qt/PySide6. PyMuPDF
  (AGPL) is now explicitly excluded from builds; it was not in the bundle.
  This is a practical draft, not legal advice.
- **Help and shortcuts:** new sections for exams/certificates and for the
  trial/licence in both languages. The shortcut table was missing Alt+7, Alt+8
  and Alt+S; now complete and checked by a test against the real shortcuts.
- **Arabic name:** the rename had left the old Arabic app name in the title,
  greeting, welcome/exit messages and Help title; now BrailleBuddy throughout.
- **Bug fixed:** switching the interface language added a second copy of every
  Home control.
- **Lessons and exams:** all 134 lessons validate, no curriculum problems,
  all 153 message keys translated in both languages. Lesson content was not
  edited, so all ten exam approvals stay valid.

## Nemeth and install checks

- Nemeth: a draft course outline and 36-symbol table for your review is in
  `review_for_iman/09-مسودة-دورة-نيميث.txt`. It is not in the app: the
  project does not hold BANA's Nemeth 2022 book, and the engine needs a change
  to support a second English standard.
- `scripts/install_check.py` snapshots learner data before an upgrade and
  compares after (PASS/FAIL in English and Arabic). Added to NV-25.

## Cleanup

Superseded handoffs, dated artifacts, the old installer, applied review sheets
(identical copies stay in `source_material/review_archive`) and caches were
removed. All are backed up in `D:\my apps\BrailleBuddy-removed-files-2026-11-18.zip`.

## Still to do before publication

1. Test with NVDA and Braille Emotion: `docs/release/NVDA_CHECKLIST_AR.txt`,
   now 29 cases including NV-27–29 for the trial and licence. Record results in
   `docs/release/NVDA_RESULTS.txt`.
2. Clean install and upgrade in a separate Windows test account.
3. Your explicit approval to publish.
