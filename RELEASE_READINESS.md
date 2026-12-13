# Current release position — 18 November 2026

All 134 lessons and all ten desktop exam scopes are available under the
approved course scope. BrailleBuddy now has a 30-day trial and offline licence
keys made with the separate key generator. The full suite passes 1,097 tests,
two skipped, and the rebuilt bundle starts. Device testing (NVDA and Braille
Emotion), clean install and upgrade acceptance remain pending, and publication
is on hold until Iman approves it. See the
[current handoff](RELEASE_HANDOFF_2026-11-18.md).

Earlier dated reports were removed in the 18 November cleanup; they are kept
in git history and in `D:\my apps\BrailleBuddy-removed-files-2026-11-18.zip`.

## Publication hold

Iman instructed: do not publish until all steps are finished and the
application is ready for use. Do not push, create a repository, upload an
installer or create a release until Iman authorizes publication.

## Still required before release

- NVDA / Braille Emotion: Iman tested the previous build with NVDA and Braille
  Emotion (reported 13 December 2026). She will run the final check on the new
  installer before publication.
- Clean installation and upgrade in a separate Windows test account, checked
  with `scripts/install_check.py`.
- The final accepted installer identified by filename and SHA256.
- Arabic source publication metadata remains incomplete; reviewed Arabic
  entries stay provisional.
- Nemeth: reviewed and approved 13 December 2026 (120 of 120 rows; course,
  exam and certificate). Evidence in `source_material/review_archive/iman-2026-12-13`.

Source-backed corrections are not new claims of human approval. Do not replace
placeholder or provisional states with verified merely to make readiness pass.
