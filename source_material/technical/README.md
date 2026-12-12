# Technical notation source material

Technical notation needs its own primary source per area. **Literary UEB does
not establish it.** A letter and a mathematical sign are governed by different
parts of different documents, and treating them as one source is how a project
ends up teaching a sign pattern that is correct in one context and wrong in the
other.

Subdirectories, one per area, matching the registry entries:

| Subdirectory | Registry `source_id` | Current level |
| --- | --- | --- |
| `mathematics/` | `ueb_technical_mathematics` | `unverified` |
| `science/` | `ueb_technical_science` | `unverified` |
| `computer/` | `ueb_technical_computer` | `unverified` |

All three are `unverified` because **no technical source has been supplied**.

## Before importing anything here

- Register the document in `sources/registry.json` with its own `source_id`,
  `authority`, `title`, `publication_year`, and a locator.
- Keep the registry entry's `technical_area` matching the subdirectory.
  `app/standards/ingest.py` refuses a row categorised for a different area than
  the source it came from, on the grounds that technical provenance is the one
  thing that must not blur.
- Only a `primary` technical source can verify a technical mapping.

## Existing project data

`standards/ueb/tables/math.json`, `science.json`, and `computer.json` already
exist as `provisional`. They are unverified against any technical authority, and
`standards_report.py` says so. They are not evidence of anything and should not
be described as checked.