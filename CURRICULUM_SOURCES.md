# Curriculum and pedagogical evidence

This is a separation layer, not a source of authority.  It documents what exists
in ``braille references/`` so that teaching materials are never confused with
the standard.

- **PRIMARY_STANDARD** (may verify): `Rules-of-Unified-English-Braille-2024.pdf` (UEB, Third Edition 2024, ICEB). Its licence does not allow redistribution inside the application; the app ships only derived structured facts.
- **UNVERIFIED_REFERENCE** (blocked): `arabic-brail.pdf` is an image-only JBIG2 scan. No text layer. No identification can be read from inside the document; the filename is not evidence. Requires manual transcription before use. The four other Arabic PDFs registered for the Phase 4A curriculum are the same story: `تعليم المكفوفين طريقة برايل.pdf` (317 pp), `شكل خلية برايل.pdf` (48 pp) and `منهج الصف الأول برايل.pdf` (170 pp) have zero extractable text and no fonts; `تعلم فن القراءة.pdf` (94 pp) yields only scattered fragments (~2000 chars total). All four are image scans, so no claim can be attributed to a page until a human transcribes them.
- **SECONDARY_REFERENCE**: `ueb_braille_chart.pdf` (Aroga cheat sheet) is a cross-check, never a standard. 
- **CURRICULUM_REFERENCE**: `braille brain - UEB Foundation.docx` is a unit-by-unit UEB literacy workbook (Units 1-17) with reading and writing workouts. It may inform lesson sequencing, never mapping verification.
- **PEDAGOGICAL_REFERENCE**: reading practice (15 paired `.brl`/`.txt` files), Code Master audio and Duxbury charts, and encrypted DAISY archives. The DAISY `.3gp` payloads are encrypted; they cannot be machine-read. `هام جدا developing-skills-necessary-for-learning-to-read-and-produce-braille.pdf` is six machine-readable pages of readiness skills from the Scottish Sensory Centre (page 7 is empty, so the inventory probe conservatively labels it *image_only*); it informs readiness teaching, never mappings. 

No mapping from any pedagogical, curriculum, or unverified document may be promoted to VERIFIED. The inventory is in `sources/document_inventory.json`. The registry is in `sources/registry.json`. Extracted UEB page-cited evidence is in `source_material/extracted/ueb_2024/`.

## Draft curriculum (Phase 4A)

Phase 4A ships **draft** lessons only. Lesson files in
`content/{en,ar}/foundational/` use `curriculum_class: draft_foundational` and
map nothing; lesson files in `content/{en,ar}/{other categories}/` that would
need symbols stay `draft_mapping_dependent` and are blocked by the
`required_mappings` gate until those rows are `VERIFIED`. The teaching evidence
behind the draft lessons is cited per lesson via `pedagogical_sources`
(`braille_brain_ueb_foundation` for the language-neutral cell content); the
blueprints in `docs/curriculum/*.json` declare the planned rows and why the
mapping-dependent stages are blocked (`blocked_until: "verification"`).

Run `python scripts/curriculum_report.py` to see what ships, what is planned,
and how many staged rows stay blocked.

Phase 4B hardened the shipped drafts in the same directory. Foundational
lessons may use only the two exercise types that work without a transcription
(`multiple_choice` with an author `question` and `answer` among distinct
`choices`; `write` with a parseable dot-notation `solution`), and every exercise
must be self-grading. The pedagogical citations are now a contract too: every
lesson's `pedagogical_sources` must name a `source_id` present in
`sources/registry.json`. The dependency line is explicit rather than decorative —
blueprints name the real rows each planned stage needs, shipped lessons declare
nothing in `required_mappings`, and `curriculum_report.py` audits every shipped
mapping-dependent lesson through the engine's per-symbol gate, so the 18
startable English lessons and 13 blocked Arabic ones are reported, not assumed.

Phase 4C extends the report's vocabulary so the "how far has it actually gone"
question has one answer. `curriculum_report.py` prints `official lessons` and
`standard rows VERIFIED` on their own lines, and `standards_report.py` prints a
VERIFICATION PIPELINE block counting human decisions from
`source_material/review/review_records.json` against the dataset's VERIFIED
rows — "approved but not promoted" is the gap the explicit promotion step
exists for, and when there are no decisions at all it says so plainly. The
promotion CLI and its one-row persistence are documented in
[BRAILLE_STANDARDS.md](BRAILLE_STANDARDS.md) under *How to verify one UEB
mapping*.

The Phase 4C cycle has now run once end to end: the five English alphabet
rows `letters-000-a`..`letters-004-e` were read against the printed rulebook by
a human, recorded as `APPROVE`, and promoted one at a time to `VERIFIED` with
their citation persisted. That makes `en-g1-10`
(`content/en/grade1/10_letter_a_official.json`) the first lesson that may
target official material: it is `release_class: "official"` and names exactly
that one verified row in `required_mappings`. Every other shipped lesson still
declares nothing and stays draft material.

## Curriculum safety

Phase 3C generates **no lessons and no official exercises**. Its outputs are
review queues, workpapers and reports — all held under
`source_material/review/`, all excluded from the bundle by
`scripts/build_windows.py`'s `FORBIDDEN_ROOTS`.

| Artefact | Reaches a learner? |
| --- | --- |
| `arabic_2002_verification_queue.json/.csv` (117 rows) | no — review material |
| `ueb_verification_queue.json/.csv` (127 rows) | no — review material |
| `arabic_2002_batches.json`, `ueb_batches.json` | no — reviewer's worklist |
| `ueb_extraction_qa.json`, `ueb_project_vs_source.json` | no — parser diagnostics |
| `source_material/review/reviewer_notes.json` | no — the tool's own sidecar |

Only `VERIFIED` rows may enter official learner lessons. The five alphabet rows
a-e are the only ones that have earned that status; every Arabic row is
`CURRENT_PLACEHOLDER` and every other UEB queue row is `SOURCE_MATCH_*`,
`DISAGREEMENT_REVIEW` or `SOURCE_LOCATION_MISSING`, so the verified count is
exactly 5 and official mode maps only those five rows.
`tests/test_only_phase4c_rows_claim_verification` holds that line.