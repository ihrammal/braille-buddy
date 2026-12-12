# Architecture

BrailleBuddy is a layered application. Each layer may use the layers
below it and nothing above it, so the teaching logic can be tested without Qt
and the data can be replaced without touching Python.

```
app/ui            screens, widgets, theme       (needs everything below)
app/lessons       curriculum loading, lesson engine
app/exercises     exercise generation
app/progress      progress tracking, review queue
app/braille       cell model, Unicode conversion        (no GUI, no data)
app/standards     standards loading and lookup         (no GUI)
app/database      SQLite schema, connection, repositories
app/io_portability progress import and export
app/config        resource paths, translation
app/settings      setting definitions and storage
app/accessibility announcements
app/speech        optional text to speech
app/utils         errors, logging
```

## Why it is built this way

**The Braille engine is independent of the GUI.** `app/braille/cell.py` is a
frozen dataclass describing six or eight raised dots, with no import of Qt
anywhere in the package. A cell can be built from dot numbers, compared, turned
into a Unicode Braille character and diffed against another cell. This is the
part a teacher will want to check, so it is testable on its own.

**Standards data is data, not code.** Tables live in JSON under `standards/`.
`app/standards/models.py` defines the schema, the five verification states and
the structured source records; `loader.py` reads and validates; `registry.py`
holds the loaded standards and answers "what is the standard for this language"
and "search for this symbol". Replacing a dataset is a data edit.

`app/standards/policy.py` is the gate between that data and anything a learner
sees. It answers "may this audience receive this row", and the answer is
`verified` plus a complete citation for official material, `verified` or
`provisional` for development, and everything for the Reference screen. Nothing
in the UI or the exercise layer is allowed to decide this for itself, because
`Standard.find()` will happily return a row the policy has refused. **Every entry
carries a verification state and a citation, and no entry is currently verified** —
see [BRAILLE_STANDARDS.md](BRAILLE_STANDARDS.md).

**Review work is separate from the application.** Getting a row from a document
to `verified` never happens through the running program. `scripts/` runs the
pipeline — import as `provisional`, compare and report, then promote one row with
a citation on it — and `app/standards/review.py` builds the workpapers a human
reads first: page indexes, comparisons, and the UEB and Arabic verification
queues under `source_material/review/`. Those are development-only artifacts,
excluded from the bundle along with `source_material/` and `braille references/`,
so the layer stack above is unchanged by any of it. The promotion path is a
separate script with thirteen gates rather than a screen action, because a button
in the UI would make verification a thing that can be clicked.

**Curriculum is content.** Lessons live in `content/<language>/<level>/` and are
validated against `content/schema/lesson.schema.json` before the index accepts
them. A lesson that does not validate is logged and skipped rather than allowed
to break start-up.

**One place decides appearance.** `app/ui/theme.py` derives the palette, text
size, cell size, contrast and motion from settings. No screen sets a colour or a
font itself, so a change in one place changes the whole application.

## The shape of a screen

Every screen subclasses `app.ui.screens.base.Screen` and is handed a single
`ScreenContext`:

```python
context.tr("nav.reference")          # translate with the installed language
context.settings.get("font_size")    # read and write a setting
context.registry                     # the loaded standards
context.lesson_engine                # start a lesson
context.tracker                      # record and query progress
context.language                     # the *learning* language, not the UI one
context.category                     # the track the learner is working through
```

`context.language` is deliberately separate from the interface language. A
learner can read the interface in English while studying Arabic, and the two
must never be conflated.

Passing one object rather than eight keeps every screen's constructor identical
and makes a new dependency visible. Screens are driven by four hooks:

| Hook | When it runs |
| --- | --- |
| `build()` | Once, after construction |
| `became_active()` | Every time the screen becomes the visible one |
| `retranslate()` | After the interface language changes |
| `is_in_progress()` | Before navigating away, to decide whether to confirm |

A screen never refreshes itself on a timer. Progress, settings and the review
queue can all change while a screen is hidden, so refresh is explicit: a screen
that redraws only when shown can never show stale data.

`retranslate()` must leave the screen usable with no argument, so it is written
as "clear and rebuild" rather than "update the text of each existing label".

## Navigation

`app/ui/main_window.py` owns a `QListWidget` and a `QStackedWidget`. The list is
a real list widget rather than a toolbar or a set of buttons so that tab order,
focus and screen-reader landmark navigation work without custom key handling.
The menu bar holds the actions that belong to the application rather than to one
screen: Settings, Exit, and Help.

Navigation is id-based (`navigate("reference")`), so a screen can ask for another
screen without knowing how it is reached, and tests can assert on the id rather
than on a widget path.

Switching the interface language is a single call to `_install_language`, which
sets the translator, flips the layout direction, re-applies the theme, redoes
the menu and the navigation list, and calls `retranslate()` on every screen.
Screens rebuild during that call and can write a setting on the way, so the
window guards against re-entering the language switch from `changed`.

## Data flow of one answer

1. The lesson screen shows an exercise built by `app/exercises`.
2. The learner types or selects an answer. The Braille input is decoded to cells
   by `app/ui/screens/lesson.py` using the chosen input mode and key map.
3. Cells are compared by `app/braille`. The comparison is cell-by-cell so the
   feedback can name the first cell that differs.
4. `app/progress/tracker.py` records the attempt, updates the lesson and review
   state, and refreshes the roll-ups.
5. `app/database/repositories.py` writes to SQLite in a transaction.
6. The screen announces the result through `app/accessibility/announcer.py`, both
   visibly and to the screen reader.

## Persistence

SQLite, through `app/database/connection.py`, with the schema in
`app/database/schema.sql`: settings, lesson progress, attempts and review items.
The schema is versioned and applied on open, so an older database is migrated
rather than rejected.

Repositories are the only code that writes SQL. The tracker talks to
repositories, and screens talk to the tracker.

Settings are stored one value per row, but small non-settings data also live in
the same table through the internal-storage helpers `put_internal`,
`get_internal` and `remove_internal` — the tracker caches each lesson's symbol
list there. Both `SettingsManager` and `SettingsRepository` expose the helpers,
so the tracker works behind either wiring (the smoke check drives the bare
repository).

## Import and export

`app/io_portability/portability.py` writes the learner's progress to a
versioned JSON document, validates it on the way in, and restores it through the
same repository methods the live application uses. The format carries a schema
version, so a file written by an older build is recognised rather than
misread. The Settings window (Your data tab) offers both directions and reports what was
restored.

## Resource resolution

`app/config/paths.py` finds the resource folders. It prefers a copy next to the
executable, honours `BRAILLEBUDDY_RESOURCE_ROOT`, and falls back to the source tree. It
also exposes the data directory for the database, logs and exports, which are
writable while the resources need only be readable.

`check_resources()` runs at start-up. A missing resource is reported as a
dialog naming the missing folder, not as a traceback, because the most likely
cause is a partial install.

## Source review layer (Phase 3C)

Three layers stand between a supplied document and something a learner sees, and
they are deliberately separate:

```
braille references/            immutable originals, never written to
        |
        v  classify + checksum          sources/document_inventory.json
        |
        v  extract with page cites      source_material/extracted/
        |
        v  queue for a human            source_material/review/*.json + *.csv
        |
        v  promote ONE row, with a citation   standards/<standard>/*.json
```

| Module | Responsibility |
| --- | --- |
| `app/standards/documents.py` | format detection from content, checksums, `DocumentClass` |
| `app/standards/document_index.py` | what each supplied document is, with quoted evidence |
| `app/standards/review.py` | builds the UEB and Arabic queues; assigns batches |
| `app/standards/promotion.py` | the gates; `evaluate_promotion` + `apply_promotion` only |
| `scripts/review_queue_tool.py` | PySide6 reviewer window; read-only except its notes sidecar |

`document_class` is a second, independent gate from the registry's
`authority_level`. `can_verify` requires both a primary authority level and a
primary document class, so no single metadata field can grant verification —
a pedagogical workbook stays incapable of verifying even if someone marks it
`primary`.

The queue files are workpapers, not data: they never enter `standards/` and
never enter a bundle. `scripts/build_windows.py` checks that
`source_material/` and `braille references/` are absent from the built app.

## Curriculum delivery (Phase 4A and 4B)

The same separation continues into the curriculum. A lesson is either mapping
independent or mapping dependent, and that fact is machine-checked, because the
whole point of the safety design is that a lesson must never *become* mapping
dependent without an audit trail.

- **Category gate.** `foundational` lessons (the braille cell itself: layout,
  dot names, description by dots, reading and writing technique) belong to
  `MAPPING_FREE_CATEGORIES` in `app/lessons/models.py`. They may not declare
  `symbols`, exercise `symbol` or exercise `text`, and their track is available
  with zero usable symbols; `practice_session(language, category)` refuses them
  with `error.noMappingsToPractise`, pointing learners at the lessons instead.
- **Class gate.** Every lesson carries `curriculum_class`:
  `draft_foundational`, `draft_mapping_dependent`, or `official`.
  `foundational` ⟺ `draft_foundational`; `official` requires
  `release_class: "official"` in the blueprint. Validated in
  `content/schema/lesson.schema.json` and `scripts/validate_content.py`.
- **Required-mappings gate.** A lesson that *needs* the standard declares
  `required_mappings: ["letters-000-a", ...]` (registry row ids). The lesson
  engine refuses to start it unless every row is `VERIFIED`; a missing row or
  a row from the wrong standard is also refused. No shipped lesson declares it,
  so shipped mapping-dependent lessons are reached only through the legacy
  path whose content-safety checks already block unverified material. This gate
  is `app/lessons/engine.py` `_blocked_required_mappings`.
- **Exercise wording.** Mapping-free lessons can use braille-cell answer forms
  (e.g. cell dot notation like `"2-5"`) because they compare cells, not
  transcriptions. The `question` field on an exercise overrides the translated
  `question_key` — see `app/exercises/base.py` and
  `app/ui/widgets/exercise_view.py` — so a lesson can ask "Which cell is the
  letter A?" without a mapping to transcribe.
- **Plans vs delivery.** `docs/curriculum/blueprint_ueb_2024.json` and
  `blueprint_arabic_2002.json` declare what is planned. Mapping-dependent
  stages (`en-g1-letter-*`, `ar-g1-letter-*`) name the real registry rows they
  need and are `blocked_until: "verification"` because those rows are not
  `VERIFIED`. `scripts/curriculum_report.py` turns the blueprint and the
  shipped lessons into counts, so the gap between "planned" and "safe to ship"
  is visible and reported.

Phase 4B hardened the shipped lessons themselves, all contract-enforced by
`tests/test_curriculum.py`:

- **A foundational exercise must be self-grading.** Foundational lessons may use
  only the two types that work without a transcription — `multiple_choice`
  (author `question`, `answer` among its distinct `choices`) and `write`
  (spelled-out `solution` in dot notation). Every one must grade its own
  expected answer correct and a distinct wrong answer incorrect, so a lesson
  cannot quietly stop teaching.
- **A lesson must be teachable from the file alone.** `objectives`,
  `assessment_criteria` and `teacher_guidance` are present in every foundational
  lesson, and `pedagogical_sources` name only registered sources.
- **The shipped mapping-dependent lessons obey the per-symbol gate.** Every one
  teaches at least one symbol. Under the development policy the safety of a
  shipped lesson is a pure function of its language today — the English rows are
  `provisional` (usable as draft material), the Arabic rows are `placeholder`
  (blocked) — and `curriculum_report.py` audits *each* shipped mapping-dependent
  lesson through `safety_for`, so the "safe vs blocked" split is reported, never
  assumed. When a row is verified the split will change by design, and both the
  report and the tests will say so loudly.
- Only `content/en/grade1/10_letter_a_official.json` ships as
  `release_class: "official"` and `curriculum_class: "official"` — and it is
  the only lesson that may, because it declares exactly the one verified row
  and no other lesson declares `required_mappings`.

Phase 4C closes the last machine-side gap in that chain. Promotion — the one
operation that turns a row `VERIFIED` — now carries the same row-id vocabulary
as the review queue and the decision log: `scripts/promote_verified.py` loads a
row and promotes it under the dataset row id (`letters-000-a`), so the APPROVE
a human recorded in the queue becomes visible to it, and on success it persists
that **one row** back into `standards/<standard>/<table>.json` (atomically
staged; nothing is written on refusal). And an official lesson can no longer
be declared by accident: `official` + mapping-dependent with an empty
`required_mappings` fails validation (`app/lessons/validate.py`) and is refused
by the engine's `_official_declaration_block`, mirroring the validator at
runtime. The cycle has since been proven once: the five rows a–e were recorded
`APPROVE` in `source_material/review/review_records.json`, promoted to
`VERIFIED` with their citations, and backed the creation of `en-g1-10`. The
remaining rows and their lessons still wait on a person, which is why the
phase stays open rather than `COMPLETE` — the pipeline is no longer waiting on
machinery, only on reviews.

## Testing approach

Each layer is tested at its own level: the engine and standards without Qt, the
UI with a real `QApplication` on the offscreen platform. `tests/conftest.py`
provides a session-scoped content library, standards registry and database, so
the expensive fixtures are built once.

See [TESTING.md](TESTING.md).
