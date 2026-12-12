"""What each document in ``braille references/`` actually is.

Every entry below was reached by reading the document, not by trusting its
name.  Where the evidence is quoted, it is quoted from the file.

The single most important judgement here is the negative one:
``ueb_braille_chart.pdf`` contains a Braille alphabet and a punctuation list,
and it is **not** an ICEB publication.  It is a one-page cheat sheet by a third
party.  A file that contains Braille tables is not thereby a standard, and
classifying by content-that-looks-like-a-table is how a project ends up
"verifying" its mappings against someone's infographic.
"""

from __future__ import annotations

from typing import Any

from app.standards.documents import DocumentClass

REFERENCE_ROOT = "braille references"


def _match(relative_path: str) -> str:
    """Identify which source entry a file belongs to."""
    path = relative_path.replace("\\", "/")

    if path == "Rules-of-Unified-English-Braille-2024.pdf":
        return "ueb_rules_2024"
    if path == "arabic-brail.pdf":
        return "arabic_braille_2002"
    if path == "ueb_braille_chart.pdf":
        return "ueb_chart_aroga"
    if path.endswith(".docx"):
        return "braille_brain_ueb_foundation"
    if "/reading practice/" in f"/{path}":
        return "braille_brain_reading_practice"
    if path.startswith("ueb code master/"):
        return "code_master_instruction"

    if path == "تعلم فن القراءة.pdf":
        return "arabic_curriculum_art_of_reading"
    if path == "تعليم المكفوفين طريقة برايل.pdf":
        return "arabic_curriculum_teaching_braille"
    if path == "شكل خلية برايل.pdf":
        return "arabic_curriculum_cell_shape"
    if path == "منهج الصف الأول برايل.pdf":
        return "arabic_curriculum_grade1_syllabus"
    if path.endswith("developing-skills-necessary-for-learning-to-read-and-produce-braille.pdf"):
        return "arabic_curriculum_developing_skills"
    return "unclassified"


#: Evidence quotes, read from the files themselves.
_EVIDENCE: dict[str, dict[str, Any]] = {
    "ueb_rules_2024": {
        "document_class": DocumentClass.PRIMARY_STANDARD.value,
        "classification_evidence": (
            "Title page (PDF p.1) states 'The Rules of Unified English Braille / "
            "Third Edition 2024' and 'Published by / International Council on English "
            "Braille'. Copyright page (PDF p.2) states 'Third Edition (c) 2024, "
            "International Council on English Braille'. Running header on 398 of 408 "
            "pages reads 'Third Edition 2024'. Full text layer with Unicode Braille "
            "Patterns present."
        ),
        "notes": (
            "Licence printed on PDF p.2: Creative Commons "
            "Attribution-Noncommercial-NoDerivativeWorks 2.5 Australia. Noncommercial "
            "and No-Derivatives: must NOT be redistributed inside the application."
        ),
    },
    "arabic_braille_2002": {
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "classification_evidence": (
            "NOT CONFIRMED. The file is an 80-page image-only scan: every page is a "
            "single JBIG2Decode image (1275x1650, DeviceGray), there are no fonts, and "
            "extracting text from all 80 pages yields 0 characters. PDF metadata shows "
            "Adobe Acrobat 6.0 Image Conversion Plug-in and a creation date of "
            "2005-07-27. Its identity therefore cannot be read from inside the document, "
            "and the filename alone is not evidence of what it contains."
        ),
        "notes": (
            "BLOCKED: no text layer, no OCR engine available, and OCR would not help "
            "because the mappings are Braille dot patterns in raster graphics rather "
            "than rendered characters. Requires manual transcription by a human reader. "
            "The 2005 PDF creation date is the date of the SCAN, not evidence of the "
            "publication year, so publication_year is left null."
        ),
    },
    "ueb_chart_aroga": {
        "document_class": DocumentClass.SECONDARY_REFERENCE.value,
        "classification_evidence": (
            "One page. PDF metadata: title 'Braille Cheat Sheet NEW.indd', author "
            "'rmineault', created 2014-08-05. Page body begins 'Aroga / Braille Chart'. "
            "No ICEB attribution anywhere in the document."
        ),
        "notes": (
            "Useful only for cross-checking. Must not verify anything. Note its "
            "punctuation list conflates 'apostrophe' and 'opening inner quotation mark' "
            "on the same glyph, which is exactly the kind of shortcut a standards "
            "database must not inherit."
        ),
    },
    "braille_brain_ueb_foundation": {
        "document_class": DocumentClass.CURRICULUM_REFERENCE.value,
        "classification_evidence": (
            "DOCX, 4782 paragraphs. Contents list a numbered unit progression: 'Unit 1 "
            "Braille Letters and Numbers', 'Unit 2 Alphabetic Wordsigns', 'Unit 3 Strong "
            "Contractions (and, for, of, the, with)', 'Unit 4 Signs of Operation and "
            "Comparison', 'Unit 5 More Single-Cell Punctuation' ... each with practice "
            "and 'Reading Workout'/'Writing Workout' sections."
        ),
        "notes": (
            "A student workbook with a skill progression, hence CURRICULUM_REFERENCE "
            "rather than PEDAGOGICAL_REFERENCE. May inform lesson sequence; may not "
            "verify a mapping."
        ),
    },
    "braille_brain_reading_practice": {
        "document_class": DocumentClass.PEDAGOGICAL_REFERENCE.value,
        "classification_evidence": (
            "30 files: 15 ASCII-braille '.brl' plus 15 matching print '.txt' files. "
            "Sample (unit1.txt): 'happy is a dragonfly / breezy is a blue sky / valiant "
            "is a fox'. The paired .brl shows grade-1 and numeric indicators, e.g. "
            "'#e crickets jump'."
        ),
        "notes": (
            "Decodable reading practice, not a definition of anything. Cannot verify."
        ),
    },
    "code_master_instruction": {
        "document_class": DocumentClass.PEDAGOGICAL_REFERENCE.value,
        "classification_evidence": (
            "Filenames and archive metadata identify 'Code Master - Adult Braille "
            "Instruction System Version 9.1 Unified English Braille' and 'Code Master "
            "Study Guide', author Emily Wharton, distributor PTD (Per Navigating The "
            "Darkness). Contents: 9 MP3 audio lessons, 7 Duxbury '.dxb' charts (magic "
            "FF 'DSI'), and 2 DAISY packages whose '.3gp' payloads are encrypted."
        ),
        "notes": (
            "Audio plus proprietary/encrypted formats; no machine-readable text. The "
            ".dxb files contain print labels ('=1 comma', \"=' apo/rophe\") alongside "
            "braille cells, but are a teaching aid for UEB and remain secondary."
        ),
    },
    "arabic_curriculum_art_of_reading": {
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "classification_evidence": (
            "NOT CONFIRMED. 94 pages, no /Font resources anywhere. Text extraction "
            "yields only ~2000 scattered characters across the whole document (a mean "
            "of ~21 per page, mostly word fragments), i.e. there is no usable text "
            "layer and the lecture is effectively page images. Identity cannot be "
            "read from inside the document; the filename alone is not evidence of "
            "what it contains."
        ),
        "notes": (
            "BLOCKED: no usable text layer to attribute any claim to a page. Requires "
            "manual transcription by a human reader before it can be cited."
        ),
    },
    "arabic_curriculum_teaching_braille": {
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "classification_evidence": (
            "NOT CONFIRMED. 317 pages, no /Font resources anywhere, and text "
            "extraction from every page yields 0 characters: a pure page-image scan. "
            "Identity cannot be read from inside the document; the filename alone is "
            "not evidence of what it contains."
        ),
        "notes": (
            "BLOCKED: no text layer, and OCR would not help because Braille content "
            "is dot patterns in raster graphics rather than rendered characters. "
            "Requires manual transcription by a human reader."
        ),
    },
    "arabic_curriculum_cell_shape": {
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "classification_evidence": (
            "NOT CONFIRMED. 48 pages, no /Font resources anywhere, and text "
            "extraction from every page yields 0 characters: a page-image scan. "
            "Identity cannot be read from inside the document; the filename alone is "
            "not evidence of what it contains."
        ),
        "notes": (
            "BLOCKED: no text layer to attribute any claim to a page. Requires manual "
            "transcription by a human reader before it can be cited."
        ),
    },
    "arabic_curriculum_grade1_syllabus": {
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "classification_evidence": (
            "NOT CONFIRMED. 170 pages, no /Font resources anywhere, and text "
            "extraction from every page yields 0 characters: a page-image scan. "
            "Identity cannot be read from inside the document; the filename alone is "
            "not evidence of what it contains."
        ),
        "notes": (
            "BLOCKED: no text layer to attribute any claim to a page. Requires manual "
            "transcription by a human reader before it can be cited."
        ),
    },
    "arabic_curriculum_developing_skills": {
        "document_class": DocumentClass.PEDAGOGICAL_REFERENCE.value,
        "classification_evidence": (
            "READ BY THIS PROJECT. Seven pages, of which six carry a real text "
            "layer (page 1 ~2,072 chars, totalling ~11,000) and page 7 is empty, "
            "so the inventory's probe classifies the file ``image_only`` "
            "(partly-scanned rule) and lists it for manual inspection even though "
            "the readable pages were examined directly. Page 1 title reads "
            "'Developing skills necessary for learning to read and produce "
            "braille. The Early Stages'. Page 2 footer reads "
            "'http://www.ssc.education.ed.ac.uk/courses/vi&multi/brail05LH.html' "
            "(Scottish Sensory Centre, University of Edinburgh). Despite the "
            "Arabic filename prefix the content is English course material about "
            "braille readiness."
        ),
        "notes": (
            "PEDAGOGICAL ONLY. Describes readiness skills (motor development, bead "
            "stringing, sorting, hole punching, hand movements); contains no symbol "
            "mapping tables, so it can inform curriculum sequencing but must never "
            "verify a mapping."
        ),
    },
}


def classify(relative_path: str) -> dict[str, Any]:
    """Return the classification for one file.

    Unknown files are reported as ``UNVERIFIED_REFERENCE`` rather than being
    assigned to whatever class their folder suggests.  Defaulting a new document
    into a higher class because of where it was filed is how an unreviewed file
    becomes an authority.
    """
    source_id = _match(relative_path)
    if source_id == "unclassified":
        return {
            "source_id": "",
            "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
            "classification_evidence": "no classification rule matched this path",
            "notes": "Unclassified: needs a human decision before it is used.",
        }
    entry = _EVIDENCE[source_id]
    return {
        "source_id": source_id,
        "document_class": entry["document_class"],
        "classification_evidence": entry["classification_evidence"],
        "notes": entry["notes"],
    }


#: The registered source entries, one per document family.
SOURCE_SUMMARY: tuple[dict[str, Any], ...] = (
    {
        "source_id": "ueb_rules_2024",
        "document_class": DocumentClass.PRIMARY_STANDARD.value,
        "title": "The Rules of Unified English Braille",
        "authority": "International Council on English Braille",
        "edition": "Third Edition",
        "publication_year": 2024,
        "language": "en",
        "scope": "English literary and technical notation defined by UEB",
    },
    {
        "source_id": "arabic_braille_2002",
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "title": None,
        "authority": None,
        "edition": None,
        "publication_year": None,
        "language": "ar",
        "scope": "Unknown: the supplied file has no readable text layer",
    },
    {
        "source_id": "ueb_chart_aroga",
        "document_class": DocumentClass.SECONDARY_REFERENCE.value,
        "title": "Braille Chart",
        "authority": "Aroga",
        "edition": None,
        "publication_year": 2014,
        "language": "en",
        "scope": "One-page quick-reference chart of English Braille",
    },
    {
        "source_id": "braille_brain_ueb_foundation",
        "document_class": DocumentClass.CURRICULUM_REFERENCE.value,
        "title": "Braille Brain - UEB Foundation",
        "authority": None,
        "edition": None,
        "publication_year": None,
        "language": "en",
        "scope": "Unit-by-unit UEB literacy workbook, Units 1-17 with reading and writing workouts",
    },
    {
        "source_id": "braille_brain_reading_practice",
        "document_class": DocumentClass.PEDAGOGICAL_REFERENCE.value,
        "title": "Braille Brain Reading Practice",
        "authority": None,
        "edition": None,
        "publication_year": None,
        "language": "en",
        "scope": "30 grade-1 decodable reading passages in paired ASCII-braille and print",
    },
    {
        "source_id": "code_master_instruction",
        "document_class": DocumentClass.PEDAGOGICAL_REFERENCE.value,
        "title": "Code Master - Adult Braille Instruction System",
        "authority": None,
        "edition": "Version 9.1 / 9.2",
        "publication_year": None,
        "language": "en",
        "scope": "Adult UEB instruction audio, Duxbury reference charts, and encrypted DAISY packages",
    },
    {
        "source_id": "arabic_curriculum_art_of_reading",
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "title": None,
        "authority": None,
        "edition": None,
        "publication_year": None,
        "language": "ar",
        "scope": "Unknown: 94-page lecture PDF with no usable text layer",
    },
    {
        "source_id": "arabic_curriculum_teaching_braille",
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "title": None,
        "authority": None,
        "edition": None,
        "publication_year": None,
        "language": "ar",
        "scope": "Unknown: 317-page scan with no text layer",
    },
    {
        "source_id": "arabic_curriculum_cell_shape",
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "title": None,
        "authority": None,
        "edition": None,
        "publication_year": None,
        "language": "ar",
        "scope": "Unknown: 48-page scan with no text layer",
    },
    {
        "source_id": "arabic_curriculum_grade1_syllabus",
        "document_class": DocumentClass.UNVERIFIED_REFERENCE.value,
        "title": None,
        "authority": None,
        "edition": None,
        "publication_year": None,
        "language": "ar",
        "scope": "Unknown: 170-page scan with no text layer",
    },
    {
        "source_id": "arabic_curriculum_developing_skills",
        "document_class": DocumentClass.PEDAGOGICAL_REFERENCE.value,
        "title": "Developing Skills Necessary for Learning to Read and Produce Braille",
        "authority": "Scottish Sensory Centre (University of Edinburgh)",
        "edition": None,
        "publication_year": None,
        "language": "en",
        "scope": "Braille readiness skills for children, readiness teaching material",
    },
)