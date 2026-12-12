# Project review — 13 October 2026

## Contraction sheets 008 and 009 — 19 October 2026

Recorded all 44 individual approvals from the two signed sheets with their
actual review date, 2026-10-19. Applied their reviewed cells and citations, then
added lessons ar-g2-27 through ar-g2-32. The existing 30 isolated-symbol lessons
are byte-for-byte unchanged, including the previous three-target final group.
The lesson builder now retains established groups and appends new groups, so
future approvals preserve lesson identifiers and progress keys.

There are now 175 contraction targets in 23 isolated-writing lessons, plus 103
chemical elements in 13 lessons. The Arabic review queue contains 450 rows,
392 human-reviewed provisional mappings. Unapproved sheets and the unclear غير
decision remain pending. Sentence transcription and automatic contraction
translation are still disabled. The installed app has not been rebuilt.

Validation: 76 focused curriculum/reference tests passed; all 89 lesson files
validate. Coverage checks confirm all 44 new targets appear exactly once, carry
October 19 approvals, grade complete cells, and preserve the old lesson groups.
An additional 156 review/policy checks passed. Full regression: 986 passed,
2 skipped; 3 failures and 2 setup errors all came from Windows invalid-handle
errors while launching subprocesses. The translation audit succeeds when run
directly. Smoke checks and the generated review-queue consistency check pass.

## Isolated-symbol curriculum — 19 October 2026

Added 30 short development lessons using the October 18 approvals: 17 groups
cover 131 contractions and 13 groups cover 103 chemical elements. Each group
has at most eight writing targets, explanatory dot sequences, source page
locations, Arabic prompts and a prerequisite linking it to the previous group.
The initial group follows Arabic alphabet lesson ar-g1-05.

Reference exercises declare reference_entry_id. The lesson gate checks the
entry's usability, exact symbol and complete solution before starting a session.
Edited, missing or mismatched rows block the lesson. Home navigation can show
safe authored lessons even where generic track practice remains unavailable.
Chemical reference labels are excluded from generic exercise generation because
character-by-character transcription would teach the wrong answer. Contraction
translation stays disabled; sentence and formula lessons remain pending.

The approved contraction rules were inspected. Several rules depend on word
position, affixes, diacritics and exceptions; their cell-level examples are not
fully reviewed. This step teaches isolated mappings and does not infer new
contextual transcriptions from those rules. The ambiguous غير decision stays
pending. Rebuild these lessons with scripts/build_approved_reference_lessons.py.

Validation: 36 isolated-reference tests pass, including complete-cell grading,
rejection of omitted/reversed/extra cells, stale-entry blocking and offscreen
Home navigation. All 83 lesson files validate; smoke checks, translation-key
audit and review-queue check pass. The 985-test regression run had two skips and
one obsolete approval-date assertion; the corrected assertion passed separately.
The source version is updated; no installer rebuild or publication was performed.

## Approved reference continuation — 19 October 2026

Applied 131 individually approved contraction entries from sheets 002–007 and
103 chemical element entries signed on 18 October. Each provisional row keeps
its review identifier, approved cells, reviewer, date and source page. Chemical
entries use the complete reviewed label to avoid collisions with unit symbols.
The ambiguous decision for sheet 005 item 12 (غير) remains pending and is not
imported. Signed rule decisions remain in the log; contextual translation and
new lessons are not enabled by this reference import. Remaining sheets can be
reviewed independently. No installer or release was published.

The Arabic queue now contains 406 rows, including 348 reviewed provisional
mappings. Reapply using scripts/apply_remaining_approved_reference.py; it
requires matching cell decisions and skips undecided items.

Validation: five focused approval tests, all 53 lesson schemas and smoke checks
passed. The full suite encountered sandbox subprocess restrictions; old count
assertions and the generated review queue were updated for this batch.

## Technical review applied — 16 October 2026

Applied all 39 items in the three Arabic technical review sheets signed by
Iman on 15 October, following chat confirmation on 16 October. The cubic
millimetre sign ends in dots 2–5. Contraction item 3 is برمج, with spelling
explicitly confirmed in chat. Original candidates and sheet comments remain
in the workpaper; approved values and individual decisions carry page locators.

There are now 114 reviewed Arabic mappings among 172 rows. They remain
provisional because publication metadata is unresolved. Contraction cells are
reference material only: their context rules are unreviewed, automatic
translation is disabled, and generated Grade 2 practice remains blocked.
The operations lesson now teaches approved isolated two-cell signs, with no
unreviewed equation examples. Remaining technical pages and contextual rules,
UEB individual approvals, manual assistive-technology checks and final installer
validation remain outstanding. Publication remains on hold.

Validation: 944 tests passed, 2 skipped; all 53 lesson files validated; smoke
checks passed. Temporary test files were placed inside the workspace because
the sandbox's default temporary directory could not support database creation.

## Local continuation — 14 October 2026

Publication is on hold until the app is ready. The previous GitHub repository
was removed at Iman's request; no further repository or release is authorized.
See RELEASE_READINESS.md.

128 UEB core mappings have source-backed draft corrections with page locators.
Arithmetic signs now include the UEB prefix cells; bracket, slash, percentage,
Greek and chemical notation has been corrected. Numeric scripts retain their
indicators and multi-digit scope. Simple numeric roots include their closing
sign. Complete writing exercises include numeric and capital indicators.
Incorrect English maths/science explanations were rewritten against the source.
These mappings remain provisional, with individual human review pending.

Thirty Arabic number and punctuation candidates were transcribed from PDF
pages 17 and 18 into accessible review text. They do not change production data;
Arabic placeholders remain blocked pending review. The colon row in the old
dataset also needs its printed symbol corrected, and bracket direction requires
careful review. The complete curriculum and manual assistive-technology testing
are still outstanding.

Iman approved all 26 UEB alphabet items a–z unchanged, approved UEB Rules 2024,
and approved/corrected Arabic review items 1–45. Individual decisions are saved
in source_material/review/review_records.json with source page locators.

The English alphabet mappings are verified with complete UEB 2024 citations.
The 45 Arabic letters and diacritics replace placeholder cells and are usable
in development lessons. Nine Arabic Grade 1 lessons pass the lesson safety gate.
Their explanations now reflect the reviewed dots and fixed left/right numbering.
Arabic contractions explicitly depend on an unreviewed row and remain blocked,
along with Arabic numbers, punctuation, maths and science.

The Arabic scan title pages identify نظام برايل العربي المطور and the Riyadh
conference of 7–10 October 2002. The printing bodies are recorded from PDF page 2.
The publication year of this copy is unresolved; the adoption date and scan date
have not been substituted for it. Arabic mappings therefore retain provisional
status and the existing development warning. Original reference documents stay
local and are excluded from the Windows build.

Manual NVDA, JAWS and Braille-display testing remains necessary.

The next curriculum stage adds three Arabic lessons: additional letter forms
and hamzas; short vowels; tanwin, shadda and sukun. Every reviewed Arabic symbol
has a learning exercise. Diacritic assessments compare the actual Braille cells,
so empty input and another mark's cells are rejected. The four English alphabet
groups now declare all needed verified letter mappings and use official policy.
The lesson list and next/previous navigation skip blocked lessons so learners can
reach the newly available material. Direct session creation still enforces the gate.
Standalone diacritic answers remain distinct in practice grading. Writing prompts,
spoken prompts and accessible labels use the approved mark's name, so a screen
reader can announce the target without revealing its dot pattern.

## Arabic notation approval — 14 October 2026

Iman reviewed and approved all items 1–30 in review_for_iman/arabic-numbers-punctuation-review.txt and confirmed in chat. The individual decisions, approved cells and source page locations are recorded. Thirty notation mappings and the numeric indicator now use human-reviewed provisional values. The colon defect is corrected; two Grade 1 lessons teach the approved numbers and punctuation. Unreviewed quote variants, technical notation and contractions remain blocked. Publication metadata and manual assistive-technology testing remain outstanding.
