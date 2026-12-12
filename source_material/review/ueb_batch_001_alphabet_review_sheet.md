# UEB-BATCH-001 alphabet review sheet (Phase 4C evidence)

The rows below are the Phase 4C review set: the five letters a–e from
`UEB-BATCH-001` ("Braille cell + alphabet"). Every row carries a
`SOURCE_MATCH_READY_FOR_REVIEW` queue status, an `EXACT_MATCH` comparison
against the extracted rulebook, and a page pointer a reviewer can turn to. That
is **lead evidence**, not verification: a machine agreeing with the dataset is a
reason for a person to look, never a substitute for the look.

Source: `ueb_rules_2024` — registered `primary`, `PRIMARY_STANDARD`, held
locally at `braille references/Rules-of-Unified-English-Braille-2024.pdf`
(checksummed, no redistribution right).

Authority cited on every row: **section 4.1 "English alphabet", printed page
45, pdf page 73**.

| entry_id | symbol | braille | dots | verification | comparison | queue status | source_page | conflict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `letters-000-a` | a | ⠁ | [1] | provisional | EXACT_MATCH | SOURCE_MATCH_READY_FOR_REVIEW | 45 | none |
| `letters-001-b` | b | ⠃ | [1, 2] | provisional | EXACT_MATCH | SOURCE_MATCH_READY_FOR_REVIEW | 45 | none |
| `letters-002-c` | c | ⠉ | [1, 4] | provisional | EXACT_MATCH | SOURCE_MATCH_READY_FOR_REVIEW | 45 | none |
| `letters-003-d` | d | ⠙ | [1, 4, 5] | provisional | EXACT_MATCH | SOURCE_MATCH_READY_FOR_REVIEW | 45 | none |
| `letters-004-e` | e | ⠑ | [1, 5] | provisional | EXACT_MATCH | SOURCE_MATCH_READY_FOR_REVIEW | 45 | none |

Queue note on each row reads: *"source: 4.1 English alphabet (printed p.45, pdf
p.73) | project cells and source cells are identical | SOURCE MATCH — READY
FOR REVIEW: the extraction agrees with the project row; a person still opens
the cited section and confirms the cell."*

## What being "ready" does not mean

`SOURCE_MATCH_READY_FOR_REVIEW` is a *blocking* queue status for promotion
(`BLOCKING_REVIEW_STATUSES` in `app/standards/promotion.py`). A row may leave it
only when a reviewer records a real decision through
`scripts/review_queue_tool.py --decide ...` and the CLI is later run with
`--review-status REVIEWED`. None of the five rows has a recorded decision;
`source_material/review/review_records.json` does not exist yet.

## How to verify one of these rows

Follow *How to verify one UEB mapping* in `BRAILLE_STANDARDS.md` — sheet, read
the cited page, `--decide letters-000-a --as APPROVE ...`, then
`scripts/promote_verified.py --entry ueb/letters/a --source ueb_rules_2024
--location "4.1 English alphabet, printed p.45" --by "Your Name" --date
<today> --review-status REVIEWED`. On success exactly one row becomes
`verified` in `standards/ueb/letters.json` with the structured citation.