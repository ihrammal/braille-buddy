# Local notation corrections — 14 October 2026

The current working copy includes 128 source-backed draft UEB corrections for
numbers, punctuation, maths and science. Every corrected row has a page locator
and remains provisional pending individual human review. The 26 English alphabet
rows are still the only verified mappings. No new reviewer approval is implied.
Arabic number/punctuation candidates are review workpapers; production Arabic
placeholders remain blocked. See RELEASE_READINESS.md for the publication hold.

# Braille standards and the bundled data

This document is about honesty. The application ships Braille tables so it is
useful out of the box, and **all 26 UEB alphabet mappings (a-z) are currently verified against a
published rulebook.** The 45 Arabic alphabet and diacritic mappings approved by Iman are usable in development lessons; Arabic publication metadata and unreviewed technical mappings still await review. This file says exactly what is in the
repository, why most rows cannot be taught as verified material, and how to replace it.

Nothing in this repository is an authoritative Braille standard. Where an entry
is unverified, the application says so on screen rather than presenting it as
fact.

## Current verification state

Reproduce these numbers at any time:

```bash
python scripts/standards_report.py
```

| Standard | Entries | verified | provisional | placeholder | conflicting | deprecated |
| --- | --- | --- | --- | --- | --- | --- |
| `ueb` (English) | 207 | **26** | 155 | 24 | 2 | 0 |
| `arabic_2002` (Arabic) | 130 | **0** | 45 | 85 | 0 | 0 |
| `nemeth` (Nemeth Code 2022, mathematics) | 120 | **120** | 0 | 0 | 0 | 0 |
| **Total** | **337** | **146** | **80** | **109** | **2** | **0** |

The report prints `RESULT: valid-but-incomplete`, meaning the data is
structurally sound and usable for development, but is **not** safe to teach as an
official standard. That distinction is the whole point of the phase.

### What this means for the curriculum

Phase 4A keeps the promise in [CURRICULUM_SOURCES.md](CURRICULUM_SOURCES.md):
the 18 shipped `foundational` lessons (9 English, 9 Arabic) teach the braille
cell itself and map nothing, and every mapping-dependent lesson is blocked
until its rows are `VERIFIED`. The plans in
`docs/curriculum/blueprint_ueb_2024.json` and
`docs/curriculum/blueprint_arabic_2002.json` declare the exact rows each
planned stage needs and mark those stages `blocked_until: "verification"`.
`scripts/curriculum_report.py` prints the shipped/planned/blocked numbers, and
`tests/test_curriculum.py` pins that only `official` lessons may declare
`required_mappings` — and that the single official lesson today
(`content/en/grade1/10_letter_a_official.json`) declares exactly one verified
row.

Phase 4B made the shipping state explicit in the same report. Every shipped
mapping-dependent lesson (all 31) teaches at least one symbol, and its safety is
a pure function of the language under the development policy: all 18 English
lessons pass `safety_for` because their rows are `provisional` (usable as draft,
never official), and all 13 Arabic lessons are blocked because their rows are
`placeholder`. `curriculum_report.py` audits each lesson individually, so the
**18 startable / 13 blocked** split is reported rather than assumed, and this
file's counts stay in step with what a learner can actually open.

### The one unresolved conflict

Two UEB punctuation rows claim the same cell and no source adjudicates between
them:

```
:  dots [2, 3, 5, 6]   (punctuation-010-")
"  dots [3, 5, 6]      (punctuation-011-")
```

Both are kept and both are marked `conflicting`. The migration deliberately
**did not** pick a winner: choosing between them requires the published rulebook,
and a guess would be a fabricated rule. They are excluded from teaching by the
policy layer in the meantime.

## The two standards

| Language | Standard id | Target authority |
| --- | --- | --- |
| English | `ueb` | International Council on English Braille, *Rules of Unified English Braille*, Third Edition, 2024 |
| Arabic | `arabic_2002` | The Arab League Arabic Braille 2002 publication |

Each lives in its own folder under `standards/`, named after the standard rather
than after the application or the language:

```
standards/
  ueb/
    standard.json
    metadata.json
    letters.json
    numbers.json
    ...
  arabic_2002/
    standard.json
    metadata.json
    ...
```

The English alphabet has 26 verified mappings with complete UEB 2024 citations. The Arabic letters table has 45 human-reviewed, corrected provisional mappings, usable in development lessons. Other Arabic tables remain placeholders. The mixed dataset is not a sample, but it cannot back official Arabic instruction until the remaining provenance gates pass.

## Verification states

Every entry carries a `verification` field. The five states are defined in
`app/standards/models.py`:

| State | Meaning | Taught? |
| --- | --- | --- |
| `verified` | Checked against a named, fully cited published source | Yes, in every policy |
| `provisional` | A working mapping believed to be correct but **not** confirmed against a source | Development only |
| `placeholder` | The shape is right; the mapping is not known to be right. **No cells** | No |
| `deprecated` | Superseded by a later rule. Kept for audit, not for teaching | No |
| `conflicting` | Two rows claim the same cell and no source decides between them | No |

The legacy spelling `requires_verification` is migrated to `placeholder` on read,
so no caller has to know the old name existed.

### `verified` requires a citation, not just a status

A row is only treated as verified when it is *both* marked `verified` **and**
carries a complete `SourceRecord`: an identified source with a title, authority,
version, year and a page or section. `ContentPolicy` enforces this for the
official policy through `require_complete_citation`, so a row cannot enter
official material merely because somebody typed `verified` into the JSON.

This distinction is the core of the phase. "Verified" is a *claim*; a citation is
the *evidence*. Only the second makes the first checkable.

### Policies

`app/standards/policy.py` defines what each audience may receive:

| Policy | Allows | Requires citation | Used by |
| --- | --- | --- | --- |
| `OFFICIAL_POLICY` | `verified` only | Yes | Official material |
| `DEVELOPMENT_POLICY` | `verified`, `provisional` | No | The app as shipped |
| `REFERENCE_POLICY` | everything | No | The Reference screen |

All three additionally refuse any row with no cells, so a row that would render
blank never looks teachable.

All 26 approved alphabet rows a–z are verified, so `OFFICIAL_POLICY` maps exactly
those and no more. That is the intended state, not a bug: a row without a
checked source has no official output, and every other row still gets none.

## How the application shows this

- **Reference screen.** A banner states how many of the rows *actually on show*
  are not verified against a published source. Every row carries its status and
  its source in their own columns, as words, never colour alone. Braille and dot
  numbers are both shown, because a reviewer needs to see the cell a screen
  reader will speak, not only the dot numbers behind it. Placeholders keep their
  cells visible on purpose: hiding them would make a row unreviewable, and the
  status column is what tells the reader the cell is not a claim.
- **Home screen.** A track with nothing usable is not listed as lessons. It
  reports `error.sampleDataset`, `error.noVerifiedData` or
  `error.missingStandard` and says why.
- **Lesson and practice start.** Both go through the same gate. A blocked track
  raises rather than producing an empty session, because an empty session reaches
  the learner as "practice finished, 0 of 0" — indistinguishable from a real
  session they had failed.
- **Exercises.** `BrailleEngine.usable_entry_for()` is the only sanctioned
  lookup. `standard.find()` reaches past the policy and returns rows the policy
  has refused, so it must not be used to build anything a learner sees.
- **Unmappable text.** The engine emits its 8-dot "this is not a mapping" cell
  and reports an issue. It never guesses a cell, because a wrong guess in
  Braille is worse than an honest failure.

Arabic is visible in the interface and blocked from instruction. A learner
choosing Arabic is told the project does not hold the 2002 table, rather than
being shown invented cells as if they were a standard.

## The entry schema

`app/standards/models.py` defines `SymbolEntry`. The fields are:

| Field | Purpose |
| --- | --- |
| `symbol` | The print character or groupsign |
| `dots` | Dot numbers of a single cell |
| `cells` | Every cell, for multi-cell signs. Canonical |
| `name` | Short human name, used in the reference and in speech |
| `language`, `level`, `category` | Curriculum axes; may be inherited from the table |
| `pronunciation` | How to read it aloud |
| `description` | One-line explanation, used as the reference Usage column |
| `examples` | Example words |
| `notes` | Free text |
| `verification` | One of the five states above |
| `entry_id` | Stable row id, so citations can be attached to a row |
| `source_records` | `SourceRecord` tuples: the evidence |
| `sources` | Legacy free-text citation list, kept for export compatibility |
| `variant` | Distinguishes a variant from the primary form |
| `contraction_type`, `condition` | Grade 2 contraction metadata |
| `join_previous` / `join_next` | Whether the sign may join its neighbour |
| `notation` | Dot notation; usually inherited from the table |

`dots` and `cells` overlap on purpose: `cells` is canonical because a
contraction can be more than one cell, and `dots` is kept because a single cell
is what most callers want.

`level` and `category` are frequently empty on a row and inherited from its
table. Code that filters or labels by them must use `Standard.iter_pairs()`,
which resolves the inheritance, or the filter silently matches nothing.

### Dot notation

Tables declare a `notation`, defaulting to `six_dot`. Only `computer` notation
may use dots 7 and 8; everywhere else a dot 7 is a data error, because UEB and
Arabic Braille 2002 have no such cell. Dots 9 and 10 are not yet permitted even
in computer notation, because the Braille Patterns block this project renders
cannot represent them — permitting them would let a row pass validation and then
fail to display.

Rendering deliberately tolerates dots 7-8 in *any* table, and clips an
unrenderable cell to the not-a-mapping marker. Validation is the gate, not
display: the Reference screen has to be able to draw a bad row for a reviewer to
see what is wrong with it, and the validator has to be able to describe one in
order to report it. A data defect that crashes the tool hiding it is worse than
the defect.

## Grade 1 and Grade 2

The two levels are kept strictly separate, and the translator is greedy: at each
position it takes the longest print symbol whose rule is in scope *and* whose own
conditions hold for the surrounding text, so a groupsign that may not stand at a
word start is skipped in favour of the letters underneath it. Grade 2
contractions are unavailable in Grade 1, and `TranslationResult` records the
verification of everything it applied so a caller can check what it is showing.

## Sources and the verification workflow

### The source registry

`sources/registry.json` records every document this project claims a mapping
from. It ships in the bundle; the documents it names do not.

```bash
python scripts/source_report.py
```

A source has an **authority level**, and the level decides what it may be used
for:

| Level | What it is | May verify a mapping? |
| --- | --- | --- |
| `primary` | The issuing body's own published rules | **Yes** |
| `secondary` | A commentary, guide, or textbook | No — cross-check only |
| `tertiary` | Community tables, software, blog posts | No — leads to a source |
| `unverified` | Anything not yet classified | No |

Only `primary` can promote a mapping. This is deliberate and it is the rule that
keeps the rest of the workflow honest: a `secondary` or `tertiary` source is
allowed to *disagree* with the project data (that is useful, and it is what the
comparison step is for), but never allowed to *override* it. A mapping is a
claim about a rulebook, so only the rulebook's publisher can settle it.

Agreement between implementations is **not** evidence. If four published
transcribers map a character the same way, that is four transcriptions, not a
citation; three agreeing readings of a misread page are still misread. The
registry has no "consensus" level for this reason.

### A primary source still has to be locatable

A source is marked `primary` because of what it *is* — the ICEB 2024 third
edition is the authority on UEB whether or not this project owns a copy. Whether
a mapping can be *promoted* is a separate question, and it needs a **locator**: a
URL or a local path a second reviewer could follow. A perfectly named, perfectly
dated primary document that nobody here can actually open is not something a
reviewer read, so promoting against it would mean trusting the citation instead
of the text.

That is why the registry reports three numbers separately:

- `declared_primary` — how many sources are the primary authority (currently 1)
- `documents_held` — how many are actually on disk (currently 0)
- `can_verify` — how many could promote a mapping right now (currently **0**)

`can_verify` is 0 because no source document has been supplied to this project.
See [Known gaps](#known-gaps).

### Getting from a document to verified data

Three scripts, run in order. Each one refuses to do the next one's job.

```bash
# 1. Import a transcription as PROVISIONAL.
python scripts/import_standard_source.py \
    --source ueb_rules_2024 \
    --input  build/ueb_letters.json \
    --output build/imports/ueb_letters_import.json

# 2. Compare it against the project data and report discrepancies.
python scripts/compare_standard_sources.py \
    --source ueb_rules_2024 \
    --import build/imports/ueb_letters_import.json \
    --outdir build/reports

# 3. Promote one mapping, after a named human has read the source.
python scripts/promote_verified.py \
    --entry ueb/letters/a --source ueb_rules_2024 \
    --location "Rule 2.1" --by "A. Reviewer" --date 2026-09-30 \
    --review-status REVIEWED
```

The separation is the point:

- **Import never verifies.** It writes `provisional` rows, always. A row that
  claims to be `verified` is rejected, not honoured — importing a mapping is
  not the same as checking one, and a pipeline that could be talked into
  emitting `verified` rows would not be a control at all.
- **Compare reports, it does not resolve.** It cannot pick a winner, because a
  winner can only come from reading the source. Disagreements are the output.
- **Promote is one row at a time, with a name on it.** There is no batch
  promotion and no default reviewer or date.

### A promotion must clear every gate

```
source_registered            the cited source exists in the registry
source_is_primary            only a primary source may verify a mapping
source_is_primary_document_class
                             and its document class must be PRIMARY_STANDARD or
                             PRIMARY_TECHNICAL_STANDARD — a workbook marked
                             "primary" by hand still cannot verify
source_is_locatable          a second reviewer must be able to reach the text
source_location_recorded     the exact page/rule/cell was recorded
reviewer_recorded            a named human read it; no default identity
reviewer_identity_plausible  "unknown", "auto", "n/a" and friends name nobody
verification_date_recorded   the date of the real check; not "today" assumed
review_date_well_formed      a real date, not in the future, not "30/09/2026"
citation_complete            the resulting citation has no missing field
entry_not_deprecated         a replacement is promoted instead
entry_not_placeholder        the cells are a stand-in, not a claim about the standard
entry_not_conflicting        the disagreement is adjudicated first, not chosen here
review_status_allows_promotion the queue says somebody read the source
```

Every gate is reported with the reason it exists, because a gate that silently
fails looks like a bug and a gate that never fires is not a gate.

There is **no batch verification API**. `app/standards/promotion.py` exposes
`evaluate_promotion` (one request, nothing written) and `apply_promotion` (one
entry, refuses an unapproved outcome). Nothing in the module promotes a
collection of rows; an array of mappings is a list of individually reviewed
decisions, not one decision made 117 times.

The last gate is what makes the review queues meaningful rather than
decorative. `--review-status` carries the status the promotion came out of, and
every status meaning *nobody has read this* — `NEEDS_VISUAL_CHECK`,
`OCR_CANDIDATE`, `SOURCE_MATCH_PENDING_REVIEW`, `EXTRACTION_UNCERTAIN`,
`PENDING_REVIEW`, `SOURCE_LOCATION_MISSING`, `DISAGREEMENT_REVIEW`,
`PROVISIONAL`, `PLACEHOLDER`, `CONFLICTING`, `REJECTED` — is refused.
`SOURCE_MATCH_READY_FOR_REVIEW` is refused too, on purpose: a machine finding
our row matches an extracted source is a reason for a person to look, not a
substitute for one. Only `REVIEWED` and `SOURCE_REVIEWED` pass, and `VERIFIED`
does not — that is the state this call would be *setting*, not a review it may
start from. An unrecognised status is refused rather than ignored.

Secondary, pedagogical and curriculum evidence is refused earlier still, at the
source gates: `ueb_chart_aroga`, `braille_brain_ueb_foundation`,
`braille_brain_reading_practice` and `code_master_instruction` can describe a
symbol beautifully and establish nothing about it.

The citation is assembled only after every other gate has passed, so a refusal
never carries a citation. A citation attached to a refused promotion is exactly
the kind of artefact that later gets mistaken for evidence.

### Source triage: what each supplied document is

Phase 3B added `braille references/` — 52 files, 125 MB. Every file is
checksummed and classified in `sources/document_inventory.json`, and every
classification records the evidence that produced it (a title page, embedded
metadata, the document's own words). Filenames are not evidence: the one file
in the folder named `ueb_braille_chart.pdf` is a third-party cheat sheet, not a
standard.

| Source | Class | May verify |
| --- | --- | --- |
| `Rules-of-Unified-English-Braille-2024.pdf` | `PRIMARY_STANDARD` | **yes** — the only one |
| `arabic-brail.pdf` | `UNVERIFIED_REFERENCE` | no |
| `ueb_braille_chart.pdf` | `SECONDARY_REFERENCE` | no |
| `braille brain - UEB Foundation.docx` | `CURRICULUM_REFERENCE` | no |
| reading practice (30 files) | `PEDAGOGICAL_REFERENCE` | no |
| Code Master (18 files) | `PEDAGOGICAL_REFERENCE` | no |

The class is a second gate independent of the registry's `authority_level`.
`can_verify` requires a primary authority level **and** a primary document
class, so a teaching workbook marked `primary` by a careless edit still cannot
verify anything — one metadata field cannot hand a document that power on its
own.

### The Arabic 80-page triage

`arabic-brail.pdf` is an 80-page image-only scan: one JBIG2 image per page,
1275×1650, no fonts, **zero extractable characters**. Its identity cannot be
read from inside the document, so it stays `UNVERIFIED_REFERENCE` with a null
title, authority and publication year. The 2005 date in its PDF metadata is the
date of the *scan*, not of the publication, and is not recorded as
`publication_year`.

Because there is no text layer, every page was triaged by rendering it and
classifying what is on the page. The index is
`source_material/review/arabic_2002_triage.json`, rebuilt with
`python scripts/index_arabic_2002.py`:

| Content type | Pages |
| --- | --- |
| Braille table pages | 62 (61 `braille_table` + 1 `mixed_text_and_table`) |
| Explanation pages | 14 |
| Cover and front matter | the remainder |
| Still unclassified | 0 |

**OCR was not used and is not a path here** (`ocr_used: false`). Ordinary OCR
would not recover these mappings, because the symbols are Braille dot patterns
drawn in raster graphics rather than rendered characters. Every table page is
flagged for *visual* review by a human who can read the dots.

### Arabic review batches

Each of the 117 rows is assigned to a batch naming the pages a reviewer opens
and the section heading printed on them. Batch IDs are `AR-BATCH-001` …
`AR-BATCH-008`:

| Batch | Pages | Rows | Section (from the document) |
| --- | --- | --- | --- |
| `AR-BATCH-001` | 14–16 | 61 | الفصل الأول: الرموز الأساسية — جدول (١) الحروف العربية |
| `AR-BATCH-002` | 17 | 19 | جدول (٤) علامات الترقيم |
| `AR-BATCH-003` | 18 | 10 | جدول (٥) الأرقام الحاسبة |
| `AR-BATCH-004` | 20–31 | 1 | الفصل الثاني: الاختصارات |
| `AR-BATCH-005` | 34–59 | 13 | الفصل الثالث: الرياضيات |
| `AR-BATCH-006` | 61–76 | 13 | الفصل الرابع: العلوم الطبيعية |
| `AR-BATCH-007` | 78 | 0 | جدول (١) العلامات التي تستخدم برايلي وليس لها شكل بالخط العادي |
| `AR-BATCH-008` | 79–80 | 0 | جدول (١) وجدول (٢) رموز إضافية على لوحة مفاتيح الحاسوب |

Section titles are reproduced from the document rather than invented, and a
test asserts every row's `source_page` falls inside its batch's page range.

### Visual verification

A page pointer is not a reading. All 117 Arabic rows carry
`review_status: NEEDS_VISUAL_CHECK` and `dataset_state: CURRENT_PLACEHOLDER`,
and `candidate_dots`/`candidate_braille_unicode` are `null` because no page has
been transcribed. The queue therefore says **where to look and never what the
source says**. A row moves only when a named person has read the cells on the
cited page, at which point it becomes a transcription for one entry at a time.

### UEB extraction review

The UEB rulebook is a genuine text layer, so `scripts/extract_ueb.py` reads it
directly and stamps every mapping with printed page, PDF page and section
(printed page = PDF page − 28, verified against the folio on each page read).

`scripts/review_ueb.py` turns that extraction into three workpapers:

| Workpaper | Contents |
| --- | --- |
| `ueb_extraction_qa` | 110 extracted records, 14 unparsed rows — the parser's own failures, kept visible as gaps rather than guessed |
| `ueb_project_vs_source` | 207 project rows against the source: 34 exact match, 8 differ, 160 project-only, 64 source-only |
| `ueb_verification_queue` | the 127 rows a human still has to read |

Of the 127 queued rows: 47 are source-backed, 80 have no source location
because the rulebook sections behind those tables were never extracted. That
80 is reported as `SOURCE_LOCATION_MISSING`, not hidden.

### Review queue states

| Status | Means | May promote |
| --- | --- | --- |
| `VERIFIED` | a named human promoted it against a primary source | — (the result) |
| `SOURCE_MATCH_PENDING_REVIEW` / `SOURCE_MATCH_READY_FOR_REVIEW` | extraction matched; nobody read the page | no |
| `NEEDS_VISUAL_CHECK` | page identified; nobody has read the cells | no |
| `OCR_CANDIDATE` | an OCR reading exists; never evidence on its own | no |
| `PROVISIONAL` | plausible, uncited, and says so | no |
| `PLACEHOLDER` | a stand-in with no source behind it | no |
| `CONFLICTING` | two sources disagree, nothing chosen | no |
| `DEPRECATED` | withdrawn, kept so ids stay resolvable | no |
| `REVIEWED` / `SOURCE_REVIEWED` | a person read the cited page | **yes** |

"Ready" is a reason to look, not a substitute for looking, so
`SOURCE_MATCH_READY_FOR_REVIEW` refuses exactly like the others.

### What may reach a learner

Only `VERIFIED` rows may enter official lessons. The five English alphabet rows
a–e are the only rows with that status; everything else — `PROVISIONAL`,
`PLACEHOLDER`, `OCR_CANDIDATE`, `NEEDS_VISUAL_CHECK`,
`SOURCE_MATCH_PENDING_REVIEW`, `CONFLICTING` — is review material: it may be
read, compared and discussed by a reviewer, and it may not be taught as a fact.
That is why `en-g1-10` teaches the letter `a` and could not teach `f`.

The queue workpapers and the reviewer tool are development artefacts. They are
not built into the bundle, and no lesson content is generated from them. A
queue row moving to `REVIEWED` makes a *transcription* available; the promotion
to `verified` is still a separate, explicit act with a citation on it.

### The queues a promotion comes out of

Two workpapers hold the rows that still need a human, both under
`source_material/review/` and neither shipped in a learner bundle:

| Queue | Rows | State |
| --- | --- | --- |
| `ueb_verification_queue.json` | 127 queued, 80 excluded for no verifiable location | `SOURCE_MATCH_READY_FOR_REVIEW` 34, `DISAGREEMENT_REVIEW` 13, `SOURCE_LOCATION_MISSING` 80 |
| `arabic_2002_verification_queue.json` | 117 queued | all `NEEDS_VISUAL_CHECK`, all `CURRENT_PLACEHOLDER` |

Rebuild and check them with:

```bash
python scripts/review_ueb.py                 # UEB workpapers
python scripts/review_arabic_2002.py         # Arabic workpapers
python scripts/review_arabic_2002.py --check  # they match their generators
python scripts/index_arabic_2002.py --check   # the page index is current
python scripts/review_queue_tool.py --check   # both queues load
python scripts/review_queue_tool.py           # the reviewer window
```

The reviewer tool is read-only about project data: it never writes to
`standards/`. Its own sidecars are `reviewer_notes.json` (free-form notes) and
`review_records.json` (decision history), both under `source_material/review/`.
It has no verified state and no promote action; promotion stays a separate,
explicit act with a citation on it.

### Recording a human decision

Phase 3D adds the missing middle step. The queue says *read this*; promotion
says *this is verified*. Between them sits one permanent record of one person's
decision about one row.

Two files live in `source_material/review/`:

| File | Written by | Holds |
| --- | --- | --- |
| `reviewer_notes.json` | the reviewer | free-form notes, per entry |
| `review_records.json` | `ReviewLog` | append-only decision history, per entry |

A decision carries the ten fields the specification names: `entry_id`,
`standard`, `reviewed_value`, `source_id`, `source_location`, `reviewer`,
`review_date`, `review_method`, `decision`, `notes` — plus the previous
verification and value, so what the row said before the decision survives it.

The vocabulary is fixed:

| Decision | Meaning |
| --- | --- |
| `APPROVE` | the mapping matches the source at the cited location |
| `REJECT` | it does not match |
| `NEEDS_REVIEW` | not resolvable yet |
| `CONFLICTING` | two sources disagree |

Recording a decision changes **nothing** about verification. Only
`scripts/promote_verified.py` writes a verification state, and it consults the
decision log first: an `APPROVE` recorded by the same reviewer, on the same
date, against the same entry is the `review_decision_approved` gate. Without it
the gate reports as *not checked* and the write is refused outright — a green
result that never consulted the log is not a result.

```bash
# print the review sheet for one batch (read-only)
python scripts/review_queue_tool.py --sheet UEB-BATCH-001

# record one decision (writes only the sidecar)
python scripts/review_queue_tool.py --decide letters-000-a \
  --as APPROVE --by "A. Reviewer" --date 2026-10-06 \
  --method VISUAL_READ_OF_PRIMARY_SOURCE

# promote, which now requires the approval to exist
python scripts/promote_verified.py --entry ueb/letters/a \
  --source ueb_rules_2024 --location "4.1 English alphabet, printed p.45" \
  --by "A. Reviewer" --date 2026-10-06 --review-status REVIEWED
```

There is no bulk operation. `ReviewLog` exposes exactly one mutating method,
`record`, taking a single `ReviewRecord`; there is no approve-all button in the
tool. Approval is one row, one person, one reading, always.

### How to verify one UEB mapping

The whole chain, front to back, on one row. Do it with the keyboard; every
step below is typed.

1. **Look at the review sheet for the batch** (read-only):

   ```bash
   python scripts/review_queue_tool.py --sheet UEB-BATCH-001
   ```

   The batch lists the alphabet rows `letters-000-a` … `letters-005-f` with
   their dot numbers, comparison class and the source pointer `4.1 English
   alphabet (printed p.45, pdf p.73)`.

2. **Read the cited page yourself.** The rulebook is held at
   `braille references/Rules-of-Unified-English-Braille-2024.pdf` and is a
   registered `PRIMARY_STANDARD`; a second reviewer can reach the same text.
   Open the PDF, turn to the section the row cites (printed page 45 = pdf
   page 73), and independently verify the cell for the letter — e.g. `a` is
   exactly dot 1, `b` is dots 1-2.

3. **Record your decision** (writes only `source_material/review/`, never
   `standards/`):

   ```bash
   python scripts/review_queue_tool.py --decide letters-000-a \
     --as APPROVE --by "A. Reviewer" --date 2026-10-06 \
     --method VISUAL_READ_OF_PRIMARY_SOURCE \
     --location "4.1 English alphabet, printed p.45"
   ```

   The decision is stored under the *dataset row id* `letters-000-a`. The
   vocabulary is closed (`APPROVE`/`REJECT`/`NEEDS_REVIEW`/`CONFLICTING`);
   there is no batch button and no auto-approve.

4. **Promote that one row**:

   ```bash
   python scripts/promote_verified.py --entry ueb/letters/a \
     --source ueb_rules_2024 --location "4.1 English alphabet, printed p.45" \
     --by "A. Reviewer" --date 2026-10-06 --review-status REVIEWED
   ```

   The script loads the row first and uses its real id (`letters-000-a`), so
   the APPROVE you recorded in step 3 is found. Every gate must pass: the
   source is registered, primary, locatable; the reviewer and the date are
   real; the row is not a placeholder/conflict/deprecated; the queue status is
   `REVIEWED` (a status like `SOURCE_MATCH_READY_FOR_REVIEW` means *nobody has
   read it yet* and is refused on purpose); and `review_decision_approved`
   proves a person actually decided. On success it writes **one row** back into
   `standards/ueb/letters.json` — `verification: "verified"` plus the
   structured citation — atomically staged, and prints:

   ```
   approved: promoted letters-000-a -> verified
   wrote letters-000-a -> verified in standards\ueb\letters.json
   ```

5. **Confirm the right result** (nothing else changed):

   ```bash
   python scripts/standards_report.py
   python scripts/curriculum_report.py
   ```

   The first shows `verified 1` for `ueb` and the VERIFICATION PIPELINE block
   (`approved but not promoted` drops to 0 for that row). The second shows
   `official lessons 0` in this scenario, because a verified *row* is not an
   official *lesson*: a lesson becomes official only when it declares its
   `required_mappings` and every declared row is `verified`. (The one shipped
   official lesson, `en-g1-10`, did exactly that after its row was verified.)

A refusal writes nothing: the script prints the failing gate names and exits
non-zero, and `standards/` is untouched. A promotion attempt with no recorded
decision fails at `review_decision_approved`; an APPROVE under a different
row-id spelling fails the same way, because the queue, the log and the dataset
all key on `letters-000-a`.

## Replacing or extending a dataset

1. Obtain the published source. For UEB that is the ICEB 2024 third edition; for
   Arabic, the Arab League 2002 publication. Record it in `metadata.json` with
   `is_sample: false` once it is genuinely held.
2. Transcribe into the JSON under `standards/<standard>/`. No Python changes are
   needed for a new symbol, a corrected dot pattern, or a new table.
3. Attach a `SourceRecord` to every row you checked, and only then set
   `verification` to `verified`. `entry_id` links the row to its citation.
4. Run the gate:

   ```bash
   python scripts/standards_report.py
   python scripts/validate_content.py
   python -m pytest tests/ -q
   ```

The report exits non-zero only when a dataset is *invalid*. Being incomplete is
a legitimate state to ship and exits zero, so that an honest partial dataset is
not blocked by its own honesty.

## Things deliberately not done

- **No invented mappings were promoted to `verified`.** An entry is `verified`
  only when a published source was actually consulted and cited.
- **No fabricated provenance.** No invented page numbers, reviewers, dates or
  edition statements appear anywhere, including in notes. The promotion script
  requires `--by` and `--date` with no fallback: a citation naming a reviewer who
  did not read the text is worse than a missing field, because it looks complete.
- **No rulebook text is reproduced.** The data carries short descriptions
  written for this application, not copied normative text.
- **No silent fallback.** A character the standard does not cover reports an
  issue rather than guessing a cell.
- **No conflict was auto-resolved.** Where two rows disagree and no source
  decides, both are kept and both are marked `conflicting`.
- **No batch verification.** One reviewer reading a rulebook verifies the rows
  they read, not every row. `promote_verified.py` handles a single entry, and
  there is no `promote_all`.
- **No agreement used as evidence.** Nothing was verified because several
  implementations agree, or because a mapping looked plausible.
- **No source documents or review workpapers bundled.** `source_material/` and
  `braille references/` are development-only and excluded from the bundle
  entirely; from `sources/` only `registry.json` ships, since the inventory of
  reference documents the bundle does not include would be a claim about files
  nobody has. `scripts/build_windows.py` fails the build if any of them appears.
- **No status promoted on its own say-so.** A queue row may not be promoted
  while it still reads `NEEDS_VISUAL_CHECK`, `OCR_CANDIDATE` or any other status
  meaning nobody has read the source. The queue is a list of work, not a
  credential.

## Current gaps (12 October 2026)

- Five UEB alphabet mappings (a-e) are verified; the other UEB mappings
  still need row-by-row evidence and review.
- All 117 Arabic rows remain placeholders. The supplied 80-page scan has
  visible title pages identifying the developed Arabic Braille system and
  the Riyadh conference of 7-10 October 2002. Automated visual inspection
  is recorded in PROJECT_REVIEW.md; this does not substitute for the project's
  named-human-review promotion gate, and no mapping status changed.
- UEB mathematics (39 rows) and science (41 rows) remain provisional.
  The technical source registrations are incomplete. Do not substitute
  national codes, Nemeth, or literary-only mappings for the requested tracks.
- Grade 2 contraction coverage remains incomplete and punctuation conflicts
  still need review. Subscripts/superscripts and computer dot 7/8 tables
  require further implementation and primary-source evidence.
- The preceding phase descriptions document historical decisions. Where a
  historical count disagrees with this snapshot, scripts/standards_report.py
  and the current dataset determine the current status.

## Approval update — 13 October 2026

Iman explicitly approved all 26 English alphabet items unchanged, approved UEB Rules 2024, and approved/corrected all 45 Arabic alphabet and diacritic items. The Arabic corrected values now reach nine Grade 1 development lessons; unreviewed Arabic numbers, punctuation, contractions, maths and science remain blocked. The source scan was visually inspected, its title and adopting conference identified, and its publication year left unresolved. The earlier phase descriptions above are historical; the current counts and this update supersede their older blanket statements about Arabic placeholders.

The next curriculum stage includes 53 lessons. All 45 reviewed Arabic symbols
have learning exercises, including dedicated lessons for additional letter forms,
short vowels, and tanwin/shadda/sukun. Five English lessons use official mapping
policy: the four alphabet groups and the original letter-a lesson. Their explicit
dependencies include every letter rendered in their exercises and examples.
Lesson navigation skips blocked lessons while preserving direct safety checks.
