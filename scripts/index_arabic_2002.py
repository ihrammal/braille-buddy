"""Render the Arabic 2002 candidate scan and build its visual page index.

The registry records this file as an ``UNVERIFIED_REFERENCE``: an
80-page image-only scan whose identity nobody has confirmed, with zero
extractable text and braille dots drawn as raster graphics.  So there is
nothing here an extraction step could honestly produce — what there is,
is an *index*: which page holds what, decided by looking at rendered
pages, so a human reader can be sent to a page instead of to the whole
document blind.

Four products come out of a run:

=========================================== =================================
``arabic_2002_page_index.json``             per-page content index
``images/arabic_2002/pNNN.png``             one render per source page
``images/arabic_2002/contact_sheet_NN.png`` grids for a visual triage pass
=========================================== =================================

Every content claim in the index records how it was decided: ``automated``
for computed render facts, ``render_triage`` for a page a visual pass
classified.  ``ocr_used`` stays false on every page because no OCR engine
runs here — and OCR could not read these dots anyway.

Nothing in this script touches ``standards/``, the registry, or the
source PDF.  Placeholders stay placeholders.

Usage::

    python scripts/index_arabic_2002.py                # render + sheets + index
    python scripts/index_arabic_2002.py --no-render    # reuse existing renders
    python scripts/index_arabic_2002.py --triage PATH  # merge a visual triage pass
    python scripts/index_arabic_2002.py --check        # fail if the index would change
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.review import (  # noqa: E402
    ARABIC_CONTENT_TYPES,
    ARABIC_PAGE_FLAGS,
    build_arabic_page_index,
    json_text,
)

__all__ = ["main", "page_facts", "build_index"]

SOURCE_ID = "arabic_braille_2002_reference"
SOURCE_PDF = "braille references/arabic-brail.pdf"

REVIEW_DIR = REPO_ROOT / "source_material" / "review"
IMAGE_DIR = REVIEW_DIR / "images" / "arabic_2002"
INDEX_PATH = REVIEW_DIR / "arabic_2002_page_index.json"
TRIAGE_PATH = REVIEW_DIR / "arabic_2002_triage.json"

#: The scan's own resolution is 150 dpi (1275x1650 px on a 612x792 pt
#: page).  Rendering above it invents no detail and rendering below it
#: throws away dots a reviewer has to count.
RENDER_DPI = 150

#: Contact-sheet layout: four columns, five rows, twenty pages a sheet.
GRID = (4, 5)
THUMB_WIDTH = 340
MARGIN = 12
LABEL_HEIGHT = 34


def render_path(page: int) -> Path:
    return IMAGE_DIR / f"p{page:03d}.png"


def relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _pixmap(page, zoom: float):
    import pymupdf

    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)


def render_pages() -> list[dict]:
    """Render every source page and return one fact record per page."""
    import pymupdf

    source = REPO_ROOT / SOURCE_PDF
    if not source.is_file():
        raise SystemExit(f"error: {SOURCE_PDF} not found")

    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    zoom = RENDER_DPI / 72.0
    facts: list[dict] = []
    document = pymupdf.open(source)
    try:
        for number in range(1, len(document) + 1):
            page = document[number - 1]
            pixmap = _pixmap(page, zoom)
            path = render_path(number)
            pixmap.save(path)
            facts.append({
                "page": number,
                "render": relative(path),
                "text_layer_chars": len(page.get_text().strip()),
                "image_count": len(page.get_images(full=True)),
                "render_width": pixmap.width,
                "render_height": pixmap.height,
            })
    finally:
        document.close()
    return facts


def existing_facts() -> list[dict] | None:
    """Facts for pages already rendered, or ``None`` if any are missing."""
    import pymupdf

    source = REPO_ROOT / SOURCE_PDF
    if not source.is_file():
        raise SystemExit(f"error: {SOURCE_PDF} not found")

    zoom = RENDER_DPI / 72.0
    facts: list[dict] = []
    document = pymupdf.open(source)
    try:
        for number in range(1, len(document) + 1):
            path = render_path(number)
            if not path.is_file() or path.stat().st_size == 0:
                return None
            page = document[number - 1]
            pixmap = _pixmap(page, zoom)
            facts.append({
                "page": number,
                "render": relative(path),
                "text_layer_chars": len(page.get_text().strip()),
                "image_count": len(page.get_images(full=True)),
                "render_width": pixmap.width,
                "render_height": pixmap.height,
            })
    finally:
        document.close()
    return facts


def contact_sheets() -> list[Path]:
    """Build the contact sheets from the page renders.

    Twenty pages a sheet, numbered in the margin of each cell, so a
    triage pass can name a page without counting.  Missing renders are
    reported rather than skipped: a sheet that silently omits a page is
    a triage that silently omits a page.
    """
    from PIL import Image, ImageDraw, ImageFont

    cols, rows = GRID
    per_sheet = cols * rows
    try:
        font = ImageFont.load_default(size=26)
    except TypeError:  # pragma: no cover - older Pillow
        font = ImageFont.load_default()

    pages = sorted(IMAGE_DIR.glob("p*.png"))
    if not pages:
        raise SystemExit(f"error: no renders in {IMAGE_DIR}; run without --no-render first")

    made: list[Path] = []
    for start in range(0, len(pages), per_sheet):
        chunk = pages[start : start + per_sheet]
        thumbs = []
        for path in chunk:
            with Image.open(path) as image:
                image = image.convert("RGB")
                width, height = image.size
                thumb_height = max(1, round(THUMB_WIDTH * height / width))
                thumbs.append((path, image.resize((THUMB_WIDTH, thumb_height))))

        cell_height = max(im.height for _, im in thumbs) + LABEL_HEIGHT
        sheet = Image.new(
            "RGB",
            (
                MARGIN + cols * (THUMB_WIDTH + MARGIN),
                MARGIN + rows * (cell_height + MARGIN),
            ),
            "white",
        )
        draw = ImageDraw.Draw(sheet)
        for index, (path, thumb) in enumerate(thumbs):
            column, row = index % cols, index // cols
            left = MARGIN + column * (THUMB_WIDTH + MARGIN)
            top = MARGIN + row * (cell_height + MARGIN)
            page_number = int(path.stem[1:])
            draw.rectangle(
                (left, top, left + THUMB_WIDTH, top + LABEL_HEIGHT), fill="black"
            )
            draw.text(
                (left + 10, top + 4), f"page {page_number}", fill="white", font=font
            )
            sheet.paste(thumb, (left, top + LABEL_HEIGHT))

        index = start // per_sheet + 1
        out = IMAGE_DIR / f"contact_sheet_{index:02d}.png"
        sheet.save(out)
        made.append(out)
    return made


def load_triage(path: Path) -> dict | None:
    """The visual triage overrides, or ``None`` when no pass has run."""
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    pages = payload.get("pages")
    if not isinstance(pages, dict):
        raise SystemExit(f"error: {path} must contain a 'pages' object keyed by page number")
    for page, overrides in pages.items():
        content_type = overrides.get("content_type")
        if content_type is not None and content_type not in ARABIC_CONTENT_TYPES:
            raise SystemExit(
                f"error: {path}: page {page} has unknown content_type {content_type!r}; "
                f"expected one of {', '.join(ARABIC_CONTENT_TYPES)}"
            )
        flags = overrides.get("content_flags")
        if flags is not None:
            if not isinstance(flags, dict):
                raise SystemExit(
                    f"error: {path}: page {page} content_flags must be an object"
                )
            for name in flags:
                if name not in ARABIC_PAGE_FLAGS:
                    raise SystemExit(
                        f"error: {path}: page {page} has unknown content_flag {name!r}; "
                        f"expected one of {', '.join(ARABIC_PAGE_FLAGS)}"
                    )
    return pages


def build_index(facts: list[dict], triage: dict | None, source: dict) -> dict:
    return build_arabic_page_index(source, facts, triage)


def load_source_record() -> dict:
    """The registry's own record for the scan — read, never rewritten."""
    registry_path = REPO_ROOT / "sources" / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    for entry in registry.get("sources", []):
        if entry.get("source_id") == SOURCE_ID:
            return entry
    raise SystemExit(f"error: {SOURCE_ID} not found in {registry_path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="Exit non-zero if the index or renders would change.")
    parser.add_argument("--no-render", action="store_true",
                        help="Reuse the page renders already on disk.")
    parser.add_argument("--triage", default=None, metavar="PATH",
                        help="Visual triage overrides (default: arabic_2002_triage.json).")
    parser.add_argument("--no-sheets", action="store_true",
                        help="Skip rebuilding the contact sheets.")
    args = parser.parse_args(argv)

    triage_path = Path(args.triage) if args.triage else TRIAGE_PATH
    if args.triage and not triage_path.is_absolute():
        triage_path = REPO_ROOT / triage_path

    if args.no_render:
        facts = existing_facts()
        if facts is None:
            raise SystemExit(
                "error: page renders are missing; run without --no-render first"
            )
    elif args.check:
        facts = existing_facts()
        if facts is None:
            print(
                f"error: page renders under {relative(IMAGE_DIR)}/ are missing",
                file=sys.stderr,
            )
            return 1
    else:
        facts = render_pages()

    triage = load_triage(triage_path)
    source = load_source_record()
    index = build_index(facts, triage, source)
    text = json_text(index)

    if args.check:
        problems: list[str] = []
        if not INDEX_PATH.is_file() or INDEX_PATH.read_text(encoding="utf-8") != text:
            problems.append(f"{INDEX_PATH} is stale")
        for fact in facts:
            path = REPO_ROOT / fact["render"]
            if not path.is_file() or path.stat().st_size == 0:
                problems.append(f"{path} is missing or empty")
        expected_sheets = (len(facts) + GRID[0] * GRID[1] - 1) // (GRID[0] * GRID[1])
        if len(list(IMAGE_DIR.glob("contact_sheet_*.png"))) != expected_sheets:
            problems.append(
                f"expected {expected_sheets} contact sheets in {IMAGE_DIR}"
            )
        if problems:
            for problem in problems:
                print(f"error: {problem}", file=sys.stderr)
            return 1
        print("the Arabic 2002 page index is current")
        return 0

    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(text, encoding="utf-8")

    sheets: list[Path] = []
    if not args.no_sheets:
        sheets = contact_sheets()

    totals = index["totals"]
    method = "render_triage (triage file merged)" if triage else "automated (no triage yet)"
    print("ARABIC 2002 PAGE INDEX")
    print("=" * 72)
    print(f"  source            : {index['source_file']}")
    print(f"  authority         : {index['source_authority']} (UNVERIFIED_REFERENCE: not a standard)")
    print(f"  pages             : {index['page_count']}")
    print(f"  classification    : {method}")
    print(f"  text layer chars  : {sum(f['text_layer_chars'] for f in facts)}")
    print(f"  ocr used          : no (braille dots are raster graphics, not glyphs)")
    print()
    print("  CONTENT")
    print(f"    braille table pages        {totals['braille_tables']}")
    print(f"    explanation pages          {totals['arabic_text_explanation']}")
    print(f"    pages still unclassified   {sum(1 for p in index['pages'] if p['content_type'] == 'unclassified')}")
    print(f"    visual review required     {totals['visual_review_required']}")
    print()
    print("  FLAGGED PAGE COUNTS")
    for flag in ARABIC_PAGE_FLAGS:
        print(f"    {flag:26} {totals[flag]}")
    print()
    print(f"wrote {INDEX_PATH}")
    if sheets:
        print(f"wrote {len(sheets)} contact sheet(s) under {relative(IMAGE_DIR)}/")
    print(f"renders under {relative(IMAGE_DIR)}/")
    print()
    print("  The source stays an unverified reference. This index decides where")
    print("  a human looks; it decides nothing about what the dots say.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
