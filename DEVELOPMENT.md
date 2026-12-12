# Development

## Setting up

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.main
```

Python 3.12 or newer. The application has one runtime dependency, PySide6;
`pyttsx3` is optional and Windows-only, and the application starts without it.

## Before you finish

Run all of these. Each catches a different class of mistake.

```bash
python -m pytest tests/                            # tests
python scripts/audit_message_keys.py               # untranslated UI strings
python scripts/validate_content.py                 # lessons match the schema
python scripts/standards_report.py                 # standards data is consistent
python scripts/source_report.py                    # source registry is consistent
python scripts/smoke_check.py                      # engine end to end
python scripts/index_arabic_2002.py --check        # Arabic page index is current
python scripts/review_arabic_2002.py --check       # Arabic queue is current
python scripts/review_queue_tool.py --check        # both queues load
python -m compileall -q app scripts                # syntax
```

The message key audit is not optional. Adding a `self.tr("...")` key without
adding it to both `locales/en.json` and `locales/ar.json` will show a raw key to
a learner, and the audit exists to stop that reaching a build.

## Conventions

- **Type hints on everything public.** Functions and module-level constants.
- **Docstrings say why, not what.** A comment restating the line below it is
  noise. Explain the reason a choice was made and the constraint that forced it.
- **No magic numbers in the UI.** Sizes and limits are named constants.
- **User-visible strings go through `tr()`.** No literal English in a screen.
- **Do not invent Braille mappings.** If a mapping is uncertain, it is
  `provisional` or `placeholder`, never `verified`. A row is only `verified`
  when it also carries a complete `SourceRecord`; the status alone is a claim,
  the citation is the evidence. See
  [BRAILLE_STANDARDS.md](BRAILLE_STANDARDS.md).
- **Never reach past the policy.** `standard.find()` and `iter_entries()` return
  whatever is in the data file, including rows the policy has refused. Anything
  a learner sees must come from `BrailleEngine.usable_entry_for()`,
  `entry_pool()` or `policy.filter_entries()`.
- **Accessibility is not optional.** New controls need an accessible name, must
  be keyboard reachable, and must have a test. See
  [ACCESSIBILITY.md](ACCESSIBILITY.md).
- **Layers only depend downwards.** `app/braille` and `app/standards` never
  import Qt. If you find yourself wanting to, the logic is in the wrong layer.

## Adding a screen

1. Subclass `app.ui.screens.base.Screen`, give it a unique `screen_id`, and
   implement `build()`.
2. Add it to `SCREEN_CLASSES` in `app/ui/screens/__init__.py`. The navigation
   list and the `Alt+<number>` shortcuts are generated from that tuple, in order.
3. Add `nav.<screen_id>` to both locale files.
4. If it needs a new service, add it to `ScreenContext`. Do not pass extra
   arguments to the constructor: every screen has the same signature so the
   window can build them uniformly.
5. Add a test that shows the screen, checks its accessible names, and exercises
   its primary action.

Screens refresh in `became_active()`, never on a timer. Progress, settings and
the review queue can all change while a screen is hidden.

`retranslate()` takes no argument and must leave the screen usable, so it is
written as clear-and-rebuild. Remember that rebuilding emits `changed`; the
window guards against that turning into a language switch loop, but do not
depend on the guard.

## Adding a setting

Settings are declarative. Add a `SettingSpec` to `SETTINGS` in
`app/settings/settings.py`:

```python
SettingSpec("my_setting", "bool", False, "section", "settings.mySetting"),
```

Then add `settings.mySetting` to both locale files. The Settings window
(`app/ui/settings_dialog.py`) builds its control from the spec, so there is nothing else to wire up, and
`test_it_shows_a_control_for_every_setting` will fail if the control is missing.

Settings are stored in the SQLite settings table, so a new setting needs no
migration.

## Adding or changing a lesson

Lessons live in `content/<language>/<level>/<id>.json` and must match
`content/schema/lesson.schema.json`.

```bash
python scripts/validate_content.py
```

`content/` also holds `schema/`, which documents the format, and `help/`, which
holds the Help prose. Neither is a lesson, and the content index skips both. If
you add another kind of content folder, add its name to `_NON_LESSON_DIRS` in
`app/lessons/loader.py` and to `lesson_files()` in `tests/test_content.py`, or the
content tests will try to read it as a lesson and fail.

### Draft foundational lessons (Phase 4A)

Writing a lesson that teaches the braille cell itself (no transcription):

- Put it in `content/{en,ar}/foundational/`; give it `category: "foundational"`
  and `curriculum_class: "draft_foundational"`.
- `symbols` must be `[]`. Exercises may omit `symbol`/`text` and use `question`
  (an author-supplied wording that overrides the translated `question_key`) with
  explicit `solution` strings in dot notation such as `"2-5"` or
  `"1-2-3-4-5-6"`. Keep English multiple-choice answers in plain ASCII words so
  `BrailleEngine(...).convert(answer)` stays clean.
- `prerequisites` are lesson IDs only (`["en-fnd-01"]` or `[]`), never lesson
  keys or symbols.
- A lesson that needs the standard must instead stay `draft_mapping_dependent`,
  declare nothing in `required_mappings` today, and remain blocked until its
  rows are `VERIFIED` (see `_blocked_required_mappings` in `app/lessons/engine.py`).

`python scripts/validate_content.py` enforces all of the above, and
`tests/test_curriculum.py` covers the pairing, the track behaviour and the
required-mappings gate.

Phase 4B tightened the same lessons into a contract that is also machine-checked:

- **Exercise contract.** A foundational lesson may use only `multiple_choice`
  and `write`. The former must carry its own `question`, an `answer` that is one
  of its `choices`, and distinct choices; the latter must spell out `solution`
  in dot notation (`"2-5"`) that parses. Every exercise must be self-grading:
  the expected answer grades correct and a distinguishable wrong answer grades
  incorrect. See `TestFoundationalExerciseQuality`.
- **Teacher fields.** Every foundational lesson needs non-empty `objectives`,
  `assessment_criteria` and `teacher_guidance`, and its `pedagogical_sources`
  must reference `source_id`s that exist in `sources/registry.json`. See
  `TestFoundationalTeacherFields`.
- **Mapping-dependent invariants.** A shipped mapping-dependent lesson must
  teach at least one symbol; an English one must pass `safety_for` (its rows
  are `provisional`), an Arabic one must be blocked (its rows are all
  `placeholder`), and nothing shipped may claim `official`. See
  `TestMappingDependentShipments`.

The tracker's symbol cache writes through the settings repositories' internal
keys. Both `SettingsManager` and `SettingsRepository` expose
`put_internal`/`get_internal`/`remove_internal`, so `scripts/smoke_check.py`
(tested with the bare repository) and the application (wired to the manager)
behave identically.

### Adding a planned stage

Planned (not yet shippable) lessons go into
`docs/curriculum/blueprint_ueb_2024.json` or
`docs/curriculum/blueprint_arabic_2002.json`, naming their real
`required_mappings` rows. Mapping-dependent stages are `blocked_until:
"verification"`. `python scripts/curriculum_report.py` reports how many staged
rows stay blocked.

## Adding a help topic

Help is content, in `content/help/<language>.json`. Add a section with an `id`, a
`heading` and a list of `body` paragraphs, in both languages.

The Help screen shows the first topic by default and lists them in a combo box,
so ordering is the order in the file. Shortcuts go in the `shortcuts` list. A
language with no help file falls back to English and the learner is told.

Do not add a help topic in Python. The point of the file is that a translator
does not have to read Python.

## Working on the Braille engine

`app/braille/` is pure Python with no Qt import. If you find yourself wanting a
widget there, the cell model does not know about widgets, and should not.

A cell is a frozen dataclass. `cells` is canonical for multi-cell signs and
`dots` is the single-cell convenience view; keep them consistent when you add a
constructor or a converter.

## Working on the standards data

Read [BRAILLE_STANDARDS.md](BRAILLE_STANDARDS.md) first. The short version: edit
JSON, set `verification` honestly, run `scripts/standards_report.py`, and never
promote a mapping to `verified` without a published source to name.

Two mechanical points catch people out:

- **`level` and `category` are often empty on a row** and inherited from its
  table. Filter or label them through `Standard.iter_pairs()` or
  `search_pairs()`, which resolve the inheritance. Comparing against the row's
  own blank value matches nothing and looks exactly like an empty dataset.
- **Tables declare `notation`**, defaulting to `six_dot`. Only `computer`
  notation may use dots 7-8. Rendering tolerates them anywhere so that an invalid
  row stays visible to a reviewer, but validation does not.

## Getting a source and verifying against it

Read [`sources/README.md`](sources/README.md) for the registry format and
[BRAILLE_STANDARDS.md](BRAILLE_STANDARDS.md) for the policy. The workflow:

```bash
# 1. Register the document, then check the registry.
python scripts/source_report.py

# 2. Import a transcription. Always provisional, always.
python scripts/import_standard_source.py \
    --source ueb_rules_2024 --input build/ueb_letters.json \
    --output build/imports/ueb_letters_import.json

# 3. Compare against the project data. Reports; does not resolve.
python scripts/compare_standard_sources.py \
    --source ueb_rules_2024 --import build/imports/ueb_letters_import.json \
    --outdir build/reports

# 4. Open the batch the row belongs to, and read the source at the cited page.
python scripts/review_queue_tool.py --sheet UEB-BATCH-001

# 5. Record your decision about ONE row. Writes only the decision log.
python scripts/review_queue_tool.py --decide letters-000-a \
    --as APPROVE --by "Your Name" --date 2026-09-30 \
    --method VISUAL_READ_OF_PRIMARY_SOURCE

# 6. Promote ONE entry, now that the approval exists to back it.
python scripts/promote_verified.py \
    --entry ueb/letters/a --source ueb_rules_2024 \
    --location "Rule 2.1" --by "Your Name" --date 2026-09-30 \
    --review-status REVIEWED
```

Step 3's output is work; the review queue turns it into work somebody opens.
`scripts/review_ueb.py` writes the UEB queue and `scripts/review_arabic_2002.py`
writes the Arabic queue, both under `source_material/review/`. A reviewer works
through them with `scripts/review_queue_tool.py`, which never writes to
`standards/`.

### Recording the decision

`--decide` appends one `ReviewRecord` to `source_material/review/review_records.json`.
The decision is `APPROVE`, `REJECT`, `NEEDS_REVIEW` or `CONFLICTING`, and the
record carries who read it, when, by what method, what the reviewed value was,
where in the source it came from, and what the row said beforehand.

Recording a decision changes nothing about verification. Step 6 is where that
happens, and it now reads the log: the `review_decision_approved` gate wants an
`APPROVE` filed against the same entry, by the same reviewer, on the same date.
No approval on file, and the write is refused. There is no bulk variant of
step 5 — `ReviewLog` has a single mutating method, `record`, for one row.

Step 6 speaks the queue's vocabulary: although you type `--entry ueb/letters/a`,
the script loads the row first and promotes it under its dataset row id
(`letters-000-a`), the same id the decision in step 5 was filed under. On
success it persists **one row** back into `standards/ueb/letters.json`
(`verification: "verified"` plus the structured citation), atomically staged,
so the green run is the actual dataset changing — and a refusal writes nothing
at all. Phase 4C added that persistence; before it, a successful promotion
printed a citation nobody could audit against the data.

Useful variants:

```bash
python scripts/review_queue_tool.py --sheet AR-BATCH-001   # print another batch
python scripts/review_queue_tool.py --check                # both queues still load
```

### Working through the Arabic queue

The Arabic scan has no text layer, so nothing here is scripted. Rebuild the
page index first if the PDF changed, then open a batch:

```bash
python scripts/index_arabic_2002.py        # classify the 80 pages
python scripts/review_arabic_2002.py       # 117 rows over 8 batches
python scripts/review_queue_tool.py        # open the reviewer window
```

Open `braille references/arabic-brail.pdf` at the batch's page range, read the
cells with the section heading printed above them as your check that you are on
the right table, and type what you read into the notes. Then transcribe that
one row into `standards/arabic_2002/` by hand and promote it through step 6
above, one row at a time. There is no step that queues all 117 for promotion.

Five things that will stop you, by design:

- **You cannot promote against an unlocatable source.** A `primary` source that
  records no URL or local path fails `source_is_locatable`. See
  `source_material/README.md`.
- **You cannot promote a row you did not read.** `--by` and `--date` are
  required, have no defaults, and `--date` must be a real ISO date that is not
  in the future. Do not pass a name to get past the check.
- **You cannot promote a row nobody has read.** Any queue status other than
  `REVIEWED` or `SOURCE_REVIEWED` fails `review_status_allows_promotion`,
  including `SOURCE_MATCH_READY_FOR_REVIEW` — a machine agreeing with our row is
  a reason to look, not a look.
- **You cannot promote a row with no decision on file.** Step 6 consults
  `review_records.json` and refuses while `review_decision_approved` is
  un-checked. An outcome that never consulted the log cannot be applied at all,
  so a gate that merely *looks* green is not a gate.
- **You cannot promote a placeholder.** The row's cells must first be replaced
  with the mapping read from the source. The refusal says so.

## The gates

Run all of these before calling a change done. Each is a separate failure mode,
so run them all:

```bash
python -m pytest tests/ -q
python scripts/audit_message_keys.py    # untranslated UI strings
python scripts/validate_content.py      # lesson schema and structure
python scripts/smoke_check.py           # build, load and translate
python scripts/standards_report.py      # standards data and provenance
python scripts/source_report.py         # source registry is consistent
python scripts/migrate_standards.py --check   # legacy data is reconciled
python scripts/index_arabic_2002.py --check   # the Arabic page index is current
python scripts/review_arabic_2002.py --check  # the Arabic queue is current
python scripts/review_ueb.py --check         # the UEB queue and workpapers are current
python scripts/review_queue_tool.py --check   # both queues load and validate
python scripts/curriculum_report.py          # shipped vs planned vs blocked
python -m pytest tests/test_phase4c.py       # Phase 4C pipeline: promotion bridge, persistence, official-declaration gate
python -m compileall -q app scripts
```

The two `review_*` checks rebuild the workpapers in memory and compare them to
the committed files, so a hand-edited queue fails loudly rather than drifting.

`standards_report.py` exits non-zero only for an *invalid* dataset. Being
incomplete is a legitimate state to ship and exits zero, so that an honest
partial dataset is not blocked by its own honesty. `migrate_standards.py
--check` must report that it would write nothing.

`source_report.py` works the same way: *invalid* means the registry makes a claim
it cannot support (a `primary` source naming no author, title, or year) and
fails. A `primary` source with no URL or local path yet is *incomplete* and
exits zero — the registry is supposed to be able to name an authority the
project does not yet hold.


## Building

```bash
python scripts/build_windows.py --clean
python scripts/build_windows.py --onefile --console   # for diagnosing
python scripts/build_windows.py --startup-check       # build, launch, report
```

When a build fails at start-up rather than at build time, the cause is almost
always a resource folder that is not in the spec. `app/config/paths.py`
`check_resources()` names the missing folder, and the spec's `RESOURCE_DIRS` is
the list of folders that get bundled.

## Git

The source is published at https://github.com/ihrammal/braille-buddy. `build/` and `dist/` are ignored; `data/` is
local state and should stay untracked.
