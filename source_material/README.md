# Source material

Development-only storage for the documents the source registry names.

**Nothing in this directory is shipped.** It is excluded from the runtime
bundle and from the wheel. See `BRAILLE_STANDARDS.md` for the reasoning: a
copyrighted rulebook cannot be redistributed inside an application, so the
application ships the *structured facts* extracted from it and keeps the
document itself here, out of the build.

## Current contents

The original supplied references are held locally under `braille references/`.
`sources/document_inventory.json` inventories 57 files and `sources/registry.json`
registers 14 source records. This directory holds structured extraction and
review workpapers. The public source excludes PDFs, DOCX, audio, Braille books
and rendered reference-page images; the executable excludes the workpapers too.

## Where a document goes

Place the file under the subdirectory for the standard it belongs to:

| Directory | Standard | Authority required |
| --- | --- | --- |
| `ueb/` | `ueb` | ICEB, *Rules of Unified English Braille*, Third Edition, 2024 |
| `arabic_2002/` | `arabic_2002` | The Arab League Arabic Braille publication/system adopted after the Riyadh conference, October 2002 |
| `technical/` | `ueb` (technical notation) | A primary technical source, kept separate per subdirectory: `mathematics/`, `science/`, `computer/` |

Literary UEB does **not** establish technical notation. A technical mapping
needs its own registered primary source; see `ueb_technical_mathematics`,
`ueb_technical_science`, and `ueb_technical_computer` in the registry.

## Naming

Name the file so the version is unambiguous, since the whole point of the
registry is knowing which edition a mapping came from:

```
ueb/Rules-of-Unified-English-Braille-Third-Edition-2024.pdf
arabic_2002/Arabic-Braille-2002-Riyadh-Conference.pdf
technical/mathematics/<primary-technical-source>.pdf
```

Then record it in `sources/registry.json`:

```jsonc
{
  "source_id": "ueb_rules_2024",
  "local_path": "source_material/ueb/Rules-of-Unified-English-Braille-Third-Edition-2024.pdf",
  "checksum": "<sha256 of the file exactly as supplied>",
  "checksum_algorithm": "sha256",
  "retrieval_date": "<date the file was obtained>",
  "redistribution_permitted": false
}
```

Paths are relative to the repository root. The registry validates that a file
named here exists and that its checksum matches, and `standards_report.py`
reports the ones that do not.

## License field

`redistribution_permitted` is `false` for all current sources. That is the
default and the safe assumption: do not set it to `true` without a licence or
permission that says so in writing. The build excludes this directory
regardless, so the flag documents intent rather than controlling the build.