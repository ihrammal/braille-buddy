# Testing

## Running the suite

```bash
python -m pytest tests/
```

Set `QT_QPA_PLATFORM=offscreen` if Qt cannot find a display:

```bash
set QT_QPA_PLATFORM=offscreen
python -m pytest tests/
```

Useful options:

| Option | Effect |
| --- | --- |
| `-q` | Shorter output (already the default via `pyproject.toml`) |
| `--tb=short` | One-line tracebacks |
| `--tb=no` | Failures only, no traceback |
| `-k "help or menu"` | Only tests whose name matches |
| `-k "not ui"` | Skip a group |
| `--durations=10` | The ten slowest tests |

`pyproject.toml` sets `addopts = "-q"`, `testpaths = ["tests"]` and the `ui` and
`a11y` markers.

## What the suite covers

1124 tests, of which 2 are skipped. The per-file counts below are from the
last full audit; run `pytest --collect-only -q` for current numbers.

| File | Tests | Covers |
| --- | --- | --- |
| `test_braille_engine.py` | 30 | Cells, dot numbers, Unicode, comparison, validation, multi-cell signs |
| `test_standards_data.py` | 52 | Schema, validation, verification states, lookup, search, table structure |
| `test_standards_policy.py` | 68 | The policy layer: what each status means, that `verified` needs a citation, that no consumer can reach past the policy, dot notation, the report, the migration |
| `test_documents.py` | 55 | Document inventory and classification, format detection, registry classification, UEB extraction, the quotation marks read off printed pages, reconciliation |
| `test_content.py` | 41 | Lesson schema, shipped lessons, identifier uniqueness, schema coverage, no Latin in Arabic lessons |
| `test_curriculum.py` | 30 | The Phase 4A/4B curriculum: foundational pairing, tracks and practice refusal, the required-mappings and blueprint gates, the foundational exercise and teacher-field contracts, and the mapping-dependent shipment invariants |
| `test_exercises.py` | 138 | Every exercise type, generation, difficulty, no untaught symbol in a question |
| `test_progress.py` | 41 | Attempts, roll-ups, review queue, import and restore, and the symbol cache over a bare settings repository |
| `test_portability.py` | 26 | Export shape, schema version, validation, atomic writes, restore, bilingual content |
| `test_i18n.py` | 18 | Locale loading, fallback, placeholder formatting, RTL, key coverage |
| `test_paths.py` | 19 | Resource discovery, `BRAILLEBUDDY_RESOURCE_ROOT`, missing resources, data directory |
| `test_ui.py` | 44 | Widgets, Braille rendering, cell views, theme, announcements |
| `test_window.py` | 91 | The window, navigation, menu, Exit, screens, language switching, reference banner, help, the blocked-practice explanation, screen-reader focus on lesson text, Enter on buttons, Ctrl+Tab screen switching |
| `test_nemeth_course.py` | 11 | The Nemeth 2022 track: generated data is current, every row is verified from the signed sheet, every explanation has Arabic and it shows with the Arabic interface, every lesson is startable and assessable, the exam is approved and waits for the lessons, the certificate |
| `test_reference_screen.py` | 16 | Reference columns, filters, inherited level/category, search, cell display |
| `test_sources.py` | 105 | The source registry, ingestion, comparison, and every promotion gate |
| `test_review_queues.py` | 31 | The UEB and Arabic review queues, their batches, and the reviewer tool |
| `test_human_review.py` | 50 | The human verification workflow: reading a batch records nothing, an approval carries evidence, and only an explicit promotion changes verification status |
| `test_arabic_source.py` | 26 | The Arabic 2002 scan, its page index, its queue, and that it never reaches a learner |

### About the two skips

They are conditional, and each says why on the report line:

- `test_exercises.py` — two `learn`-type cases that only apply to graded types.
- The Reference-screen all-clear test is no longer skipped: it runs now that
  the five Phase 4C rows are verified and exercises the VERIFIED filter's
  banner instead of the empty-screen short-circuit.

### `test_sources.py`

Most of these tests assert that something is **false**, which is deliberate. Each
one pins a way the workflow could quietly start lying:

| Test class | What it protects |
| --- | --- |
| `TestAuthorityLevel` | Only `primary` can verify; agreement is not evidence |
| `TestEnumParsing` | Enum members survive re-parsing (a real bug that silently downgraded `primary` to `unverified`, which looks like the system working) |
| `TestRegistryLoading` | Nothing can verify today; a missing registry raises rather than reading as "no sources" |
| `TestRegisteredSource` | A primary source with no locator cannot verify; no source may be bundled |
| `TestRegistryValidation` | Unidentified `primary` is invalid; unobtainable `primary` is incomplete, not invalid |
| `TestIngestion` | Import produces `provisional` only, and refuses rows that self-declare as `verified` |
| `TestComparison` | Discrepancies are reported and never resolved; agreement promotes nothing |
| `TestPromotionGates` | Each gate fails for its own reason; a refused outcome changes nothing |
| `TestPromotionRefusesUnreadRows` | A row nobody has read is not promotable: placeholder, conflicting or deprecated state, a reviewer name that names nobody, a date that is not a date, and every queue status meaning "not read yet" |

Three of these are worth knowing about:

- `test_exactly_one_source_can_verify_and_it_is_the_ueb_rulebook` asserts
  `can_verify == 1`. When that number changes, a real source has moved — gained
  or lost the locatability that lets it verify — and the documentation and
  verified counts need revisiting, not just the test.
- `test_a_full_review_of_a_primary_source_is_approved` is the **positive**
  case. Without it, a suite that only checked refusals would pass just as well
  with no promotion logic at all. Its fixture states `verification=PROVISIONAL`
  explicitly, because `SymbolEntry` defaults to `placeholder` and a placeholder
  is not promotable — which is the next point.
- `test_a_refused_outcome_carries_no_citation` asserts the citation is built
  only after every gate has passed. A citation attached to a refusal is the
  dangerous artefact: it is the thing a later step might copy forward.

### `test_review_queues.py`

Reads the committed workpapers and the reviewer tool:

| Test class | What it protects |
| --- | --- |
| `TestTheQueuesVerifyNothing` | No queue row and no dataset row says `verified`; the tool's own state vocabulary excludes a verified state |
| `TestRowsAreReviewable` | Every queued row carries a location, disagreements are queued rather than resolved, extraction gaps stay visible, and missing locations are counted rather than dropped |
| `TestBatchesReconcile` | Batches partition their queue exactly once, carry no reviewer or date, and their counts equal the rows on their pages |
| `TestTheToolReadsWhatTheQueuesSay` | The tool loads both queues, filters narrow without mutating, and writing a note touches only the sidecar |
| `TestTheWindowCanBeBuilt` | The window constructs, filters and navigates offscreen, including in its own interpreter where no `QApplication` exists yet |

That last one is not ceremony. `build_window` used to construct the window and
only then create the application, which works under a test that made one for you
and aborts on the launch a reviewer actually performs. The test runs a fresh
interpreter because a `QApplication` cannot be torn down in-process.

### `test_arabic_source.py`

Asserts against the real Arabic 2002 workpapers rather than a fixture:

- the scan is still `UNVERIFIED_REFERENCE` and refuses promotion even though the
  file is present and checksummed;
- every page is classified, no page claims OCR, and every flagged table page
  needs a visual check;
- all 117 rows are queued as `CURRENT_PLACEHOLDER` / `NEEDS_VISUAL_CHECK` with
  null candidate dots, so the queue says *where to look* and never *what the
  source says*;
- `build_all()` reproduces the committed documents byte for byte, which is the
  assertion that would notice a stale queue;
- official **and** development policy both refuse every Arabic row.

### `test_human_review.py`

The Phase 3D workflow — read a batch, record a decision, promote one row —
tested against the real committed files rather than fixtures. The classes follow
the assertions the specification asks for, one class each:

| Test class | What it protects |
| --- | --- |
| `TestBatchScope` | `UEB-BATCH-001` is the foundational alphabet and nothing else: 26 rows, all `letters`, all `grade1`, symbols a–z, none pre-approved |
| `TestViewingDoesNotPromote` | Printing the sheet and building the window leave `standards/ueb/letters.json` byte-identical, and create no decision log; the sheet prints all fourteen required fields |
| `TestApprovalRecordsEvidence` | An approval carries the ten required fields, preserves the previous value, appends rather than overwrites, writes only the sidecar, and refuses empty reviewers, placeholder reviewers, future dates, malformed dates and unknown decisions |
| `TestOnlyPromotionChangesVerification` | Recording an approval leaves the entry `provisional`; promotion refuses until the *matching* approval exists; a wrong reviewer or a wrong date does not count; an outcome that never consulted the log cannot be applied |
| `TestRejectedMappingsStayUnverified` | `REJECT`, `NEEDS_REVIEW` and `CONFLICTING` each refuse promotion, a later rejection supersedes an earlier approval, and a refusal carries no citation |
| `TestUnresolvedMappingsStayBlocked` | Even with an approval on file, a queue status meaning "unread" refuses; a placeholder entry refuses too |
| `TestBatchApprovalIsImpossible` | `ReviewLog` exposes exactly one mutating method, `record`, taking one `ReviewRecord`; there is no bulk method by any name and no approve-all control in the tool |
| `TestArabicRemainsBlocked` | All 117 rows stay `NEEDS_VISUAL_CHECK`/`CURRENT_PLACEHOLDER`, and an Arabic approval cannot invent the value it never read |
| `TestThePromotionCliConsultsTheLog` | `promote_verified.py` end-to-end refuses and names `review_decision_approved`, without writing anything |

The positive case is worth singling out, as in `test_sources.py`: a suite where
every approval test only asserted *refusal* would pass just as well if the
approval path did not exist. `test_promotion_is_allowed_once_the_matching_approval_exists`
and `test_a_promotion_that_clears_every_gate_writes_verified` are the ones that
would fail if the workflow could never succeed.

Two tests are deliberately structural rather than behavioural.
`test_the_review_log_exposes_exactly_one_mutating_method` inspects the
signature, and `test_the_tool_offers_no_approve_all_control` parses the tool
with `ast` — a text search for `"approve all"` would trip over a comment
saying *this is not approve all*, and prose is allowed to discuss the thing it
forbids.

### `test_phase4c.py`

The Phase 4C pipeline, machine side: the parts a computer can build while the
human review itself still waits on a person. Nothing here writes to the
repository — promotion persistence runs against a temporary payload, and the
CLI resolution reads the real dataset without changing it.

- `TestOfficialLessonRequiresDeclaredMappings` — an official mapping-dependent
  lesson that declares no `required_mappings` is rejected by the validator and
  kept closed by the engine; declaring them passes; foundational material is
  exempt; development lessons are untouched.
- `TestRequiredMappingStateGate` — every non-verified state (`provisional`,
  `placeholder`, `conflicting`, `deprecated` — via stub standards) blocks a
  declared row, a fully verified declaration is not blocked, a mixed
  VERIFIED/non-VERIFIED declaration stays blocked naming exactly the missing
  rows, and the same gate fires against real rows in the shipped dataset.
- `TestPromotionCliBranchUsesQueueRowIds` — the promotion CLI resolves
  `ueb/letters/a` to the datasets row id `letters-000-a`, so a genuine APPROVE
  recorded under that id clears every gate; the old spelling would miss it
  (`review_decision_approved` fails), which is the bug the bridge fixes.
- `TestPromotionPersistence` — a successful promotion writes one row back into
  the table file (`verification: verified` plus the structured citation), leaves
  neighbouring rows untouched, is idempotent, raises on a foreign row id, and
  raises on a file with no `symbols` — in every failure case the file is left
  byte-identical.
- `TestMissingCitationFieldsRefuse` — missing reviewer, missing review date, and
  missing source location each fire their own gate and nothing else.

## Tests that encode a policy decision

Some tests exist to pin a decision that could otherwise be reversed by accident.
They are worth knowing before you change the behaviour they describe:

| Test | The decision it protects |
| --- | --- |
| `test_official_allows_only_cited_verified_rows` | A `verified` row with no citation is **not** official. The status is a claim; the citation is the evidence. |
| `test_official_mode_maps_only_verified_rows` | Only the five Phase 4C rows (a-e) map in official mode; anything else yields the 8-dot "not a mapping" cell and an issue per character — never a guess. |
| `test_usable_entry_for_refuses_a_blocked_row` | `standard.find()` returns blocked rows. Only `usable_entry_for()` is safe for a learner-facing lookup. |
| `test_an_exercise_cannot_describe_a_blocked_row` | An exercise must not speak a placeholder's name or show its invented cell. |
| `test_practice_refuses_a_blocked_track` | A blocked track raises rather than returning an empty session that reads as "finished, 0 of 0". |
| `test_dot_seven_is_invalid_when_the_table_says_nothing` | An undeclared notation defaults to six-dot, not to permissive. |
| `test_dot_nine_is_still_invalid` | Dots the cell layer cannot render are refused, and reported rather than crashed on. |
| `test_the_report_states_the_verified_count_plainly` | The report says `verified=5` in plain text, so nobody has to infer it. |
| `test_every_verification_status_is_reported_separately` | All eight named statuses get a count of their own on screen. The report splits queue states from dataset states across two headings, but never drops one. |
| `test_the_shipped_data_passes_the_gate` | An honest *incomplete* dataset is shippable: the report exits 0. |
| `test_a_row_still_waiting_for_a_reviewer_is_refused` | Every queue status meaning "nobody has read this" refuses promotion — including `PROVISIONAL`, `PLACEHOLDER` and `CONFLICTING`, and including the reassuringly-named `SOURCE_MATCH_READY_FOR_REVIEW`. |
| `test_pedagogical_source_marked_primary_still_cannot_verify` | The interlock: a workbook with `authority_level: primary` still cannot verify, because `can_verify` also requires a primary *document class*. |
| `test_no_batch_promotion_api_exists` | `promotion.py` has no `promote_all`, `promote_many` or `bulk`. One request, one entry, or nothing. |
| `test_no_bulk_mutation_method_exists` | `ReviewLog` has no `record_many`, `record_all`, `approve_all`, `approve_batch` or `promote_all`. The decision log cannot be filled in wholesale. |
| `test_printing_the_review_sheet_changes_nothing` | Displaying a batch is read-only against the real files, checked by byte comparison rather than by status, so a rewrite that preserved the status would still fail. |
| `test_an_outcome_that_never_consulted_the_log_cannot_be_applied` | `approved == True` is not the same as *checked*. Without a log the approval gate reports as un-checked and `apply_promotion` refuses rather than writing a citation that looks like a completed review. |
| `test_a_later_rejection_supersedes_an_earlier_approval` | History is append-only, so the latest decision is the one that counts — an approval cannot be resurrected by pointing at an older entry. |
| `test_a_reviewer_name_must_be_a_person` | `"unknown"`, `"auto"`, `"n/a"` and friends are refused as reviewer names; a fabricated identity is worse than a missing one. |
| `test_only_phase4c_rows_claim_verification` | Exactly the five reviewed rows a-e say `verified`. Nothing else is pre-approved by construction; the other 119 UEB rows and all 117 Arabic rows are untouched. |
| `test_a_supplied_question_replaces_the_translated_one` | An author-written exercise `question` overrides the translated `question_key` — the mechanism that lets mapping-free lessons ask "Which cell…?" without a transcription. |
| `test_foundational_track_starts_with_zero_mappings_and_refuses_practice` | A `foundational` track is *available* (its lessons matter) but `practice_session` refuses it with `error.noMappingsToPractise`, so it can never be misread as an empty "finished" track. |
| `test_an_unverified_required_mapping_blocks_the_lesson` | The `required_mappings` gate: a lesson that declares a row not `VERIFIED` — missing, wrong-standard, or placeholder — is refused by `safety_for`. Draft lessons declare nothing; the one official lesson names only its verified row. |
| `test_every_planned_mapping_names_a_real_row_in_the_dataset` | `docs/curriculum/*.json` map-dependent stages name real rows and say `blocked_until: "verification"`; the five Phase 4C rows may legitimately be verified, and `scripts/curriculum_report.py` reports the blocked count in plain numbers. |
| `test_an_official_lesson_must_declare_its_required_mappings` | An `official` mapping-dependent lesson with an empty declaration fails validation and is refused by `safety_for`; official material that cannot name its rows may never be shown. |
| `test_mixed_verified_and_unverified_required_mappings_stay_blocked` | One unverified row among several verified ones keeps the whole declaration blocked; the gate names exactly the rows still missing. |
| `test_the_promotion_cli_uses_the_queue_row_id` | The CLI promotes under the dataset row id (`letters-000-a`), the same key the queue and the decision log use, so a real human APPROVE is visible to it. |
| `test_a_successful_promotion_persists_that_one_row` | Promotion now writes the `verified` row back into `standards/`, atomically and one row at a time — before 4C a green promotion was only a printed claim. |
| `test_every_foundational_exercise_self_grades` | A foundational exercise must grade its own expected answer correct and a distinct wrong answer incorrect, so a lesson cannot silently stop teaching. |
| `test_the_answer_is_one_of_the_choices_and_they_are_distinct` | A multiple-choice exercise in a foundational lesson answers from its own written choices; there is no hidden symbol behind it. |
| `test_every_write_solution_is_parseable_dot_notation` | A foundational write exercise spells out a parseable cell (`"2-5"`), because there is no transcription to derive the dots from. |
| `test_english_mapping_dependent_lessons_pass_the_gate` / `test_arabic_mapping_dependent_lessons_are_blocked` | Today the safety of a shipped mapping-dependent lesson is a pure function of language (EN rows provisional, AR rows placeholder); the split changes by design the moment a row is verified, and both tests will say so. |
| `test_arabic_practice_says_the_data_is_not_verified` | The practice screen explains a blocked track (`error.sampleDataset` / `error.noMappingsToPractise`) instead of crashing or showing a translation key. |

### Promotion rejection coverage

`test_sources.py::TestPromotionGates` exercises every gate the specification
requires, each as its own case: missing reviewer, invented reviewer, missing
review date, malformed and future review dates, missing source, missing source
location, secondary-only evidence, pedagogical-only evidence, curriculum
evidence, `NEEDS_VISUAL_CHECK`, `OCR_CANDIDATE`, `PROVISIONAL`, `PLACEHOLDER`,
`CONFLICTING`, `SOURCE_MATCH_PENDING_REVIEW`, plus `PLACEHOLDER`, `CONFLICTING`
and `DEPRECATED` *entry* states.

Each is checked three ways: the request is not approved, the failure names the
gate, and `apply_promotion` raises while leaving the entry's verification
untouched. A test that only asserted "not approved" would still pass if a
rejection silently rewrote the row.

`test_human_review.py` adds the eleventh gate, `review_decision_approved`, in
the same three ways: with no approval on file the gate fails; with an approval
by the wrong reviewer, or dated differently, it fails; with the matching
approval it passes and the citation is built.

## Fixtures

`tests/conftest.py` provides most of what a test needs.

Session scoped, built once because they are expensive:

| Fixture | What it is |
| --- | --- |
| `repo_root`, `standards_root`, `content_root` | Paths into the checkout |
| `registry` | Every bundled standard, loaded and validated |
| `content` | The content library, indexed |
| `ueb`, `arabic` | A `BrailleEngine` for each language |
| `qapp` | One `QApplication` for the whole session |

Function scoped, because tests must not see each other's writes:

| Fixture | What it is |
| --- | --- |
| `database` | A SQLite database in `tmp_path` |
| `repositories` | The repositories over that database |
| `settings_manager`, `tracker`, `review_engine`, `lesson_engine` | The application services |

`database` is function scoped deliberately. A session-scoped database would let
one test's recorded progress change another test's expected numbers, which is the
kind of failure that passes locally and fails in a different order.

## Qt tests without pytest-qt

`pytest-qt` is listed as a development dependency but is not currently
installed, so the suite provides its own `qapp` fixture and drives widgets
directly:

```python
def test_it_lists_the_shipped_lessons(window) -> None:
    window.navigate("home")
    assert _screen(window, "home")._list.count() > 0
```

Two rules for these tests:

- **Assert on behaviour, not on private state where a public path exists.** The
  window and screens do expose some internals, and tests use them, but a test
  that calls `button.click()` or `action.trigger()` is testing what a learner
  does. A test that only calls a private method is not.
- **Do not assert a tautology.** `assert x or True` passes when the feature is
  broken. If a test cannot fail, it should be deleted.

## Widget lifetime, and why the suite used to crawl

`tests/conftest.py` creates windows that are closed but never destroyed. Qt only
frees a widget when the underlying object is destroyed, so closed windows
accumulated, and `apply_theme` — which calls `QApplication.setStyleSheet` —
re-styles every live widget. Building the Nth window cost the work of styling all
N, so the suite got quadratically slower and eventually appeared to hang.

`apply_theme` now remembers the last applied state on the application and returns
early when nothing changed, so an unchanged call is free. A window build went
from growing without bound to a flat 0.03 s, and the full suite from over ten
minutes to under two.

The lesson generalises: do not call `setStyleSheet` on a `QApplication` in a path
that runs per widget.

## Content and data tests

Tests that read `content/` and `standards/` check the data, not the code. They
are what stop a hand-edited JSON file from shipping broken.

`lesson_files()` in `tests/test_content.py` skips `schema/` and `help/`, because
those hold JSON that is not a lesson. It mirrors `_NON_LESSON_DIRS` in
`app/lessons/loader.py`. If you add a new kind of content folder, update both.

## Accessibility testing

`test_window.py` and `test_ui.py` assert that controls have accessible names,
that names are not raw translation keys, and that keyboard-reachable paths work.
They check what the code declares.

They cannot check what a screen reader says. No test runs NVDA or JAWS, and no
test drives a Braille display. The manual script in
[ACCESSIBILITY.md](ACCESSIBILITY.md) is what covers that. Iman ran it with NVDA
and a Braille Emotion display on 13 and 14 December 2026 (version 1.0.1).
Run it again after any change to the interface. JAWS has not been tested.

## Scripts that are also checks

These are not unit tests but they fail loudly and are worth running before a
build:

```bash
python scripts/audit_message_keys.py   # every used key is in both locales
python scripts/validate_content.py     # lessons match the schema
python scripts/standards_report.py     # standards counts, provenance and conflicts
python scripts/source_report.py        # source registry is consistent
python scripts/smoke_check.py          # the engine works end to end
python scripts/migrate_standards.py --check  # legacy data is already reconciled
python scripts/index_arabic_2002.py --check  # the Arabic page index is current
python scripts/review_arabic_2002.py --check # the Arabic queue is current
python scripts/review_queue_tool.py --check # both queues load and validate
python scripts/curriculum_report.py   # shipped vs planned vs blocked stages
python -m compileall -q app scripts
```

Each exits non-zero on failure, so they can be wired into a pipeline.

The two queue checks fail when the workpaper on disk no longer matches what its
generator would produce, which is how a reviewer avoids working from a queue that
quietly went stale.

`standards_report.py` exits non-zero only when a dataset is **invalid**. Being
incomplete is a legitimate state to ship and exits zero, so that an honest
partial dataset is not blocked by its own honesty — but its `RESULT:` line and
the `verified=` count still have to be read, because a green exit code is not a
claim that the data is good.

`source_report.py` follows the same rule: **invalid** means the registry makes a
claim it cannot support (a `primary` source naming no author, title, or year)
and fails the gate. A `primary` source with no URL or local path yet is
**incomplete** and exits zero. Its `can_verify=` count is the one that matters
most: a green exit code there does not mean anything can be verified, only that
the registry does not lie about why not.

`migrate_standards.py --check` must report that it would write nothing. If it
reports a change, run the migration and commit the result rather than leaving the
legacy files to be rewritten on someone's machine.

`scripts/build_windows.py` additionally launches the built executable, confirms
the source registry, `standards/` and `content/` shipped, and confirms that
`source_material/`, `braille references/`, the extra files under `sources/`, any
reference PDF or DOCX and any review workpaper did **not**. Pass `--skip-run` to
check the contents without starting the window.
