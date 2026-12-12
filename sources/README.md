# The source registry

`sources/registry.json` records every document this project claims a mapping
from, so that provenance exists *before* any data cites it.

This file is the format reference. The policy is in
[`BRAILLE_STANDARDS.md`](../BRAILLE_STANDARDS.md).

## Current state

```bash
python scripts/source_report.py
```

14 sources are registered. **1 can verify a mapping**: `ueb_rules_2024`, a
`primary` UEB literary rulebook held locally as
`braille references/Rules-of-Unified-English-Braille-2024.pdf`. Holding it
(with checksum, no redistribution right) means a second reviewer can reach the
same text — which is what makes promotion possible at all. It has simply not
been used yet: no human has walked a row through the gates, so every mapping is
still unverified.

| `source_id` | Standard | Level | Area | Can verify |
| --- | --- | --- | --- | --- |
| `ueb_rules_2024` | `ueb` | primary | literary | yes — held locally as PDF (no redistribution right) |
| `ueb_chart_aroga` | `ueb` | secondary | literary | no |
| `ueb_technical_mathematics` | `ueb` | unverified | mathematics | no |
| `ueb_technical_science` | `ueb` | unverified | science | no |
| `ueb_technical_computer` | `ueb` | unverified | computer | no |
| `braille_brain_ueb_foundation` | `ueb` | tertiary | literary | no |
| `braille_brain_reading_practice` | `ueb` | tertiary | literary | no |
| `code_master_instruction` | `ueb` | tertiary | literary | no |
| `arabic_braille_2002_reference` | `arabic_2002` | unverified | literary | no |
| `arabic_curriculum_art_of_reading` | — | unverified | literary | no |
| `arabic_curriculum_teaching_braille` | — | unverified | literary | no |
| `arabic_curriculum_cell_shape` | — | unverified | literary | no |
| `arabic_curriculum_grade1_syllabus` | — | unverified | literary | no |
| `arabic_curriculum_developing_skills` | — | tertiary | literary | no |

Only a `primary` authority can verify; secondary material cross-checks,
tertiary material suggests where to look, and `unverified` proves nothing.
`arabic_braille_2002_reference` is an image-only scan, so nothing has been read
out of it and it can never verify anything either.

## Fields

| Field | Required | Notes |
| --- | --- | --- |
| `source_id` | yes | Unique, stable, `snake_case`. |
| `standard_id` | yes | `ueb`, `arabic_2002`, … |
| `title` | for `primary` | The document's own title. |
| `authority` | for `primary` | The issuing body, not the author. |
| `publication_year` | for `primary` | Integer. |
| `edition` | no | e.g. `Third Edition`. |
| `url` | no | A URL a reviewer could open. |
| `local_path` | no | Relative to the repo root, or absolute. |
| `checksum` | no | Hex digest of the document as supplied. |
| `checksum_algorithm` | no | Defaults to `sha256`. |
| `retrieval_date` | no | ISO-8601 date the document was obtained. |
| `authority_level` | no | `primary`/`secondary`/`tertiary`/`unverified`. Defaults to `unverified`. |
| `source_type` | no | `rulebook`, `standard`, `guide`, `textbook`, `community_table`, `software`, `other`. |
| `technical_area` | no | `literary`, `mathematics`, `science`, `computer`. |
| `redistribution_permitted` | no | `false` unless a licence says otherwise. |
| `license` | no | Free-text licence note. |
| `revision_of` | no | `source_id` this supersedes. |
| `notes` | no | Free text. |

Unknown fields are **rejected**, not ignored. A typo like
`redistribution_permited: true` on a copyrighted rulebook would otherwise be
read as permission to bundle it.

## Rules the validator enforces

- A `primary` source missing `authority`, `title`, or `publication_year` is
  **invalid**. An unidentified document is not an authority.
- A `primary` source with neither `url` nor `local_path` is **incomplete**.
  Correctly named but unobtainable is unfinished, not dishonest, so it does not
  fail CI.
- Anything else missing metadata is **incomplete**.
- Only `primary` **and** locatable sources may verify a mapping.

## Registering a source

1. Obtain the document.
2. Drop it in `source_material/<standard>/` (see that directory's README).
3. Add the entry, including `local_path` and `checksum`.
4. Run `python scripts/source_report.py` and confirm it exits 0.

Only then may anything cite it. See `BRAILLE_STANDARDS.md` for the import →
compare → promote workflow.

## Sources and the bundle

`sources/` ships in the bundle; `source_material/` must not. The build fails if
`source_material/` appears, because those documents cannot be redistributed
inside an application.