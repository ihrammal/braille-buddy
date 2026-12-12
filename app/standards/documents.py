"""Inventory and classification of the reference material.

Phase 3B added a folder of real reference documents to this project: two
candidate standards, and a large amount of teaching material.  Treating them
all as sources of truth would be the single most damaging mistake available
here, because a Braille chart found on the internet is not a rulebook, and a
teaching workbook is not either.

So this module draws a line before it draws any conclusions:

* **Every file is inventoried** -- path, size, checksum, real format. Filenames
  are not evidence; ``ueb_braille_chart.pdf`` could be anything, and in fact
  it is a third-party cheat sheet rather than an ICEB publication.
* **Every document is classified** into exactly one class, and the class is
  derived from *content inspection* -- the title page, the embedded metadata,
  the document's own words -- with the evidence recorded alongside it.
* **Only primary standards may support a ``VERIFIED`` mapping.** A pedagogical
  document can teach a symbol perfectly and still establish nothing about it.

The classification vocabulary is deliberately explicit rather than ordinal.  The
question that matters is never "how confident am I" but "what is this allowed to
prove", and an ordinal scale hides that.
"""

from __future__ import annotations

import hashlib
import zipfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Iterable

__all__ = [
    "DocumentClass",
    "ExtractionStatus",
    "FileRecord",
    "detect_format",
    "sha256_of_file",
    "inventory_tree",
    "PRIMARY_CLASSES",
    "MAY_VERIFY",
]


class DocumentClass(str, Enum):
    """What a document is allowed to be used for.

    These are authority classes, not confidence levels.  ``SECONDARY_REFERENCE``
    is not "mostly reliable"; it is "useful for cross-checking and incapable of
    establishing the standard".
    """

    PRIMARY_STANDARD = "PRIMARY_STANDARD"
    PRIMARY_TECHNICAL_STANDARD = "PRIMARY_TECHNICAL_STANDARD"
    SECONDARY_REFERENCE = "SECONDARY_REFERENCE"
    PEDAGOGICAL_REFERENCE = "PEDAGOGICAL_REFERENCE"
    CURRICULUM_REFERENCE = "CURRICULUM_REFERENCE"
    UNVERIFIED_REFERENCE = "UNVERIFIED_REFERENCE"

    @classmethod
    def parse(cls, value: "DocumentClass | str | None") -> "DocumentClass":
        """Coerce *value* to a class, falling back to ``UNVERIFIED_REFERENCE``.

        An unrecognised or absent classification degrades to
        ``UNVERIFIED_REFERENCE`` rather than to the lowest *trusted* class, so
        that a typo cannot accidentally make something verifiable.  It is
        silent, so the registry report also flags unclassified sources
        separately -- see :func:`app.standards.sources.SourceRegistry.validate`.
        """
        if isinstance(value, cls):
            return value
        if value is None:
            return cls.UNVERIFIED_REFERENCE
        try:
            return cls(str(value).strip().upper())
        except ValueError:
            return cls.UNVERIFIED_REFERENCE


#: Classes that may directly support a ``VERIFIED`` standards mapping.  Nothing
#: else may, however authoritative it feels.
PRIMARY_CLASSES: frozenset[DocumentClass] = frozenset(
    {DocumentClass.PRIMARY_STANDARD, DocumentClass.PRIMARY_TECHNICAL_STANDARD}
)


def may_verify(document_class: DocumentClass) -> bool:
    """Whether this class may support a ``VERIFIED`` mapping."""
    return document_class in PRIMARY_CLASSES


#: Rank used only for *reporting* the hierarchy, not for deciding anything.
#: Ordering is meaningful for humans reading the report; authority is decided
#: by :func:`may_verify` alone.
HIERARCHY: tuple[DocumentClass, ...] = (
    DocumentClass.PRIMARY_STANDARD,
    DocumentClass.PRIMARY_TECHNICAL_STANDARD,
    DocumentClass.SECONDARY_REFERENCE,
    DocumentClass.PEDAGOGICAL_REFERENCE,
    DocumentClass.CURRICULUM_REFERENCE,
    DocumentClass.UNVERIFIED_REFERENCE,
)


class ExtractionStatus(str, Enum):
    """Whether a document's content can be read by a machine."""

    TEXT = "text"
    STRUCTURED = "structured"
    IMAGE_ONLY = "image_only"
    ENCRYPTED = "encrypted"
    AUDIO_ONLY = "audio_only"
    BINARY = "binary"
    NOT_APPLICABLE = "not_applicable"


#: Signature probes, in priority order.  Extension is deliberately *not* used:
#: a ``.docx`` is a zip, and ``.3gp`` here is an encrypted DAISY payload, so
#: trusting the extension would misreport both.
_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"%PDF-", "pdf"),
    (b"PK\x03\x04", "zip_container"),
    (b"\xffDSI", "duxbray_braille"),
    (b"\xff\xfb", "mp3"),
    (b"\xff\xf3", "mp3"),
    (b"\xff\xf2", "mp3"),
    (b"ID3", "mp3"),
    (b"RIFF", "wav"),
    (b"\x1aE\xdf\xa3", "matroska"),
)


def detect_format(head: bytes, extension: str = "") -> str:
    """Identify a file from its leading bytes.

    Args:
        head: The first few bytes of the file.
        extension: The extension, consulted only when the signature is
            inconclusive, and reported as ``ext:<ext>`` so a guess is visible
            as a guess rather than dressed up as a detection.
    """
    for signature, name in _SIGNATURES:
        if head.startswith(signature):
            return name
    ext = extension.lower().lstrip(".")
    return f"ext:{ext}" if ext else "unknown"


def sha256_of_file(path: Path) -> str:
    """SHA-256 of a file, read in chunks so a large PDF is not slurped."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class FileRecord:
    """One inventoried file, with the evidence behind its classification."""

    relative_path: str
    size_bytes: int
    detected_format: str
    sha256: str = ""
    source_id: str = ""
    document_class: str = ""
    extraction: str = ""
    #: What was actually read to reach the classification, so a reader can
    #: check the judgement rather than take it on trust.
    classification_evidence: str = ""
    page_count: int | None = None
    title_stated_in_document: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "relative_path": self.relative_path,
            "size_bytes": self.size_bytes,
            "detected_format": self.detected_format,
            "sha256": self.sha256,
            "source_id": self.source_id,
            "document_class": self.document_class,
            "extraction": self.extraction,
            "classification_evidence": self.classification_evidence,
            "page_count": self.page_count,
            "title_stated_in_document": self.title_stated_in_document,
            "notes": self.notes,
        }


#: Filename-prefix patterns for the DAISY media inside the Code Master
#: packages.  Recorded rather than inferred so the probe is auditable.
_ENCRYPTED_EPUB_MAGIC = b"Jk\x92"


def probe_pdf(path: Path) -> tuple[ExtractionStatus, int | None, str]:
    """Determine whether a PDF has a usable text layer.

    Returns the status, page count, and the title the document states for
    itself (empty when it states none).  A scanned PDF reports
    ``IMAGE_ONLY`` here, which is the single most important fact in the whole
    inventory: it decides whether the document can be used at all without a
    human reading it.
    """
    import pymupdf

    document = pymupdf.open(path)
    try:
        title = str(document.metadata.get("title") or "")
        total = len(document)
        sampled = [document[i].get_text().strip() for i in range(min(total, 12))]
        with_text = sum(1 for chunk in sampled if chunk)
        if total and with_text == 0:
            return ExtractionStatus.IMAGE_ONLY, total, title
        # A partly scanned document is worse than either extreme: it looks
        # extractable and then silently yields nothing for the tables.
        if with_text and with_text < len(sampled):
            return ExtractionStatus.IMAGE_ONLY, total, title
        return ExtractionStatus.TEXT, total, title
    finally:
        document.close()


def probe_zip(path: Path) -> tuple[ExtractionStatus, str]:
    """Classify a zip by what is inside it."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        media = [n for n in names if n.lower().endswith((".3gp", ".epub"))]
        if media:
            try:
                head = archive.read(media[0])[:3]
            except KeyError:  # pragma: no cover - defensive
                head = b""
            if head.startswith(_ENCRYPTED_EPUB_MAGIC):
                return (
                    ExtractionStatus.ENCRYPTED,
                    f"zip containing {len(media)} encrypted DAISY/EPUB payloads",
                )
            return ExtractionStatus.STRUCTURED, f"zip containing {len(media)} publications"
    return ExtractionStatus.BINARY, "zip with no recognised media"


def inventory_tree(root: Path, classifier=None) -> list[FileRecord]:
    """Walk *root* and build a record for every file.

    Args:
        root: The folder to inventory.
        classifier: Optional callable ``(relative_path) -> dict`` supplying
            ``source_id``, ``document_class``, ``extraction``,
            ``classification_evidence`` and ``notes``.  Kept injectable so the
            classification can be unit-tested against synthetic trees instead
            of only against this repository's documents.
    """
    root = Path(root)
    records: list[FileRecord] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        head = path.open("rb").read(8)
        detected = detect_format(head, path.suffix)

        extraction = ""
        page_count: int | None = None
        title = ""
        detail = ""
        if detected == "pdf":
            status, page_count, title = probe_pdf(path)
            extraction = status.value
        elif detected == "zip_container":
            status, detail = probe_zip(path)
            extraction = status.value
        elif detected in ("mp3", "wav"):
            extraction = ExtractionStatus.AUDIO_ONLY.value
            detail = "audio; no text layer"
        elif detected == "duxbray_braille":
            extraction = ExtractionStatus.BINARY.value
            detail = "Duxbury braille file; cell data is proprietary binary"
        else:
            extraction = ExtractionStatus.TEXT.value

        assigned = classifier(relative) if classifier else {}
        records.append(
            FileRecord(
                relative_path=relative,
                size_bytes=path.stat().st_size,
                detected_format=detected,
                sha256=sha256_of_file(path),
                source_id=assigned.get("source_id", ""),
                document_class=assigned.get("document_class", ""),
                extraction=extraction,
                classification_evidence=assigned.get("classification_evidence", ""),
                page_count=page_count,
                title_stated_in_document=title,
                notes=assigned.get("notes", "") or detail,
            )
        )
    return records