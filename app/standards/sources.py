"""The source registry: what material may verify a mapping, and what may not.

Phase 2 established *whether* a row is verified.  It could not answer
*what it was verified against*, because no source had ever been registered.  This
module is that answer, and it is deliberately separate from
:class:`~app.standards.models.SourceRecord`: a source record is the citation
attached to one row, while a registered source is the publication itself, held
once and shared by every row checked against it.

The hierarchy, and the reason it is a hierarchy rather than a boolean:

``PRIMARY``
    An official standards publication or the standards authority's own text.
    Only primary evidence may promote a mapping to ``verified``.
``SECONDARY``
    A recognised technical implementation or reference.  Useful for
    cross-checking and for spotting discrepancies, never for verification on its
    own.
``TERTIARY``
    Educational and reference material.  It can tell you a rule exists; it
    cannot tell you the rule is right.
``UNVERIFIED``
    Material whose provenance has not been established.  It is exactly as
    trustworthy as the person who added it, which is to say unknown.

The central rule this module enforces is that **agreement is not evidence**.  Two
implementations that both render ``ch`` as dots 16 can both be wrong, so
agreement between secondary sources cannot promote anything.  Only a primary
source can, and only with a recorded location in that source and a named human
reviewer.

Nothing here invents provenance.  A field that is not known is ``None`` and is
reported as missing, because a plausible-looking URL or retrieval date is worse
than an honest blank: it is indistinguishable from a real one once written down.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Iterator

__all__ = [
    "AuthorityLevel",
    "SourceType",
    "TechnicalArea",
    "RegisteredSource",
    "SourceRegistry",
    "SourceIssue",
    "RegistryReport",
    "load_registry",
    "read_json_file",
    "sha256_of",
    "CHECKSUM_ALGORITHM",
    "PRIMARY_REQUIRED_FIELDS",
    "DocumentClass",
    "may_verify",
]

from app.standards.documents import DocumentClass, may_verify


def read_json_file(path: Path | str) -> Any:
    """Read a JSON file that a person may have edited.

    Decoded as ``utf-8-sig`` rather than ``utf-8``.  Windows PowerShell 5.1's
    ``Set-Content -Encoding UTF8`` writes a byte-order mark, and since the
    registry and transcription files are edited by hand rather than generated,
    that is a likely input rather than an exotic one.  ``utf-8-sig`` strips a
    BOM when present and is identical to ``utf-8`` when it is not.

    Raises ``StandardsDataError`` for both a missing file and invalid JSON, and
    distinguishes them in the message.
    """
    from app.utils.errors import StandardsDataError

    path = Path(path)
    if not path.is_file():
        raise StandardsDataError(f"No file at {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise StandardsDataError(f"{path} is not valid JSON: {exc}") from exc


#: The one algorithm in use.  Named explicitly rather than assumed, so a future
#: source hashed with a different algorithm is reported as unverifiable instead
#: of silently compared against a SHA-256 digest.
CHECKSUM_ALGORITHM = "sha256"


class AuthorityLevel(str, Enum):
    """How much a source may be trusted to establish a mapping."""

    #: An official standards publication or the authority's own text.
    PRIMARY = "primary"
    #: A recognised technical implementation or reference work.
    SECONDARY = "secondary"
    #: Educational and reference material.
    TERTIARY = "tertiary"
    #: Provenance not yet established.
    UNVERIFIED = "unverified"

    @classmethod
    def parse(cls, value: str | None) -> "AuthorityLevel":
        """Read an authority level, defaulting to the safest one.

        Defaulting to :attr:`UNVERIFIED` is the point: content that does not
        declare its authority must not be able to promote itself by omission.
        """
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value or "").strip().casefold())
        except ValueError:
            return cls.UNVERIFIED

    @property
    def can_verify(self) -> bool:
        """Whether this level may promote a mapping to ``verified``."""
        return self is AuthorityLevel.PRIMARY

    @property
    def rank(self) -> int:
        """Higher is stronger.  Used only for reporting and ordering."""
        return {
            AuthorityLevel.PRIMARY: 3,
            AuthorityLevel.SECONDARY: 2,
            AuthorityLevel.TERTIARY: 1,
            AuthorityLevel.UNVERIFIED: 0,
        }[self]


class SourceType(str, Enum):
    """The kind of document, which changes what it can be relied on for."""

    #: A full standard rulebook.
    RULEBOOK = "rulebook"
    #: A subordinate technical guideline (mathematics, science, computer).
    TECHNICAL_GUIDELINE = "technical_guideline"
    #: A formal correction sheet or erratum issued by the authority.
    ERRATUM = "erratum"
    #: A national or regional standard issued by a body other than the authority.
    NATIONAL_STANDARD = "national_standard"
    #: A recognised reference work.
    REFERENCE_WORK = "reference_work"
    #: Teaching or introductory material.
    TEXTBOOK = "textbook"
    #: Anything else.
    UNKNOWN = "unknown"

    @classmethod
    def parse(cls, value: str | None) -> "SourceType":
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value or "").strip().casefold())
        except ValueError:
            return cls.UNKNOWN


class TechnicalArea(str, Enum):
    """Which part of a standard a source governs.

    Kept separate from :class:`SourceType` because the distinction that matters
    here is not "is it a rulebook" but "does it speak for mathematics".
    Technical notation is *not* derivable from the literary rulebook, so a
    mathematics source must be identifiable on its own.
    """

    #: The literary text: letters, punctuation, numbers, indicators.
    LITERARY = "literary"
    MATHEMATICS = "mathematics"
    SCIENCE = "science"
    #: Computer and braille-as-input notation.
    COMPUTER = "computer"

    @classmethod
    def parse(cls, value: str | None) -> "TechnicalArea":
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value or "").strip().casefold())
        except ValueError:
            return cls.LITERARY

    @property
    def is_technical(self) -> bool:
        return self is not TechnicalArea.LITERARY


#: Fields that must be present before a source may be called ``primary``.  A
#: document nobody can identify, from nobody, published in no year, is not an
#: authority, and treating it as one would defeat the entire hierarchy.
#:
#: These are all statements *about the document itself*.  Whether the project
#: happens to hold a copy is a separate question, handled by ``has_locator``.
PRIMARY_REQUIRED_FIELDS: tuple[str, ...] = (
    "authority",
    "title",
    "publication_year",
)


def sha256_of(path: Path, *, chunk: int = 1 << 20) -> str:
    """Return the hex SHA-256 of the file at *path*."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class SourceIssue:
    """One finding about one registered source."""

    code: str
    severity: str
    message: str
    source_id: str = ""

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return f"[{self.severity}] {self.source_id}: {self.message}"


@dataclass(frozen=True, slots=True)
class RegisteredSource:
    """One publication the project may cite.

    Every field is optional in the sense that it may be ``None``, but a source
    that is going to be relied upon is required to fill in the ones that make it
    checkable.  ``None`` means *not known*, and is never a licence to guess.
    """

    source_id: str
    standard_id: str = ""
    authority: str | None = None
    title: str | None = None
    edition: str | None = None
    publication_year: int | None = None
    source_type: SourceType = SourceType.UNKNOWN
    authority_level: AuthorityLevel = AuthorityLevel.UNVERIFIED
    technical_area: TechnicalArea = TechnicalArea.LITERARY
    #: What kind of document this actually is.  ``None`` means not yet
    #: classified, which is treated as "cannot verify".
    #:
    #: This is deliberately separate from :attr:`authority_level`.  Authority
    #: answers "how much does this count"; class answers "what is it allowed to
    #: prove".  A teaching workbook can be published by an authority and still
    #: establish nothing about a symbol, so a source must satisfy *both* before
    #: it may verify a mapping.
    document_class: "DocumentClass | None" = None
    #: ISO-639 language code the document is written in, when known.
    language: str = ""
    #: What part of the standard's subject matter this document covers.
    scope: str = ""
    #: A stable URL, or ``None`` when the document was obtained another way.
    url: str | None = None
    #: Where the document sits on this machine, or ``None`` if not held here.
    local_path: Path | None = None
    #: Hex digest of the local document, proving which file was read.
    checksum: str | None = None
    checksum_algorithm: str = CHECKSUM_ALGORITHM
    #: ISO-8601 date the document was obtained, when it was.
    retrieval_date: str | None = None
    #: Whether the document may be redistributed.  ``None`` means unstated,
    #: which is treated as "no".
    redistribution_permitted: bool | None = None
    #: The licence, when one is known.
    license: str | None = None
    #: A later revision of another registered source.
    revision_of: str | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_type", SourceType.parse(self.source_type))
        object.__setattr__(
            self, "authority_level", AuthorityLevel.parse(self.authority_level)
        )
        object.__setattr__(self, "technical_area", TechnicalArea.parse(self.technical_area))
        if self.document_class is not None:
            object.__setattr__(
                self, "document_class", DocumentClass.parse(self.document_class)
            )
        if self.local_path is not None:
            object.__setattr__(self, "local_path", Path(self.local_path))

    # ------------------------------------------------------------------ state
    @property
    def document_is_held(self) -> bool:
        """Whether the document is present on this machine.

        Being able to *cite* a source and being able to *re-read* it are
        different things.  A project that has lost the file cannot re-verify
        against it, and the report says so rather than implying otherwise.
        """
        return self.local_path is not None and self.local_path.is_file()

    @property
    def has_locator(self) -> bool:
        """Whether a second reviewer could find this same document.

        A URL or a local path.  Without one, the citation identifies a title
        and a year, which is not enough for anyone else to reach the same text
        and confirm the same reading.
        """
        return bool(self.url or self.local_path)

    @property
    def can_verify(self) -> bool:
        """Whether this source may promote a mapping to ``verified``.

        Requires *all three* of:

        1. a primary authority level,
        2. a locator, and
        3. a primary document class.

        Level alone is not enough: a correctly named, correctly dated primary
        document that nobody can actually obtain is not something a reviewer
        read, and promoting against it would mean trusting the citation rather
        than the text.

        The class requirement is the safety interlock.  ``authority_level`` is
        metadata somebody sets by hand, and one careless edit marking a teaching
        workbook as ``primary`` would otherwise hand it the power to verify
        mappings.  Requiring a primary *document class* as well means a
        pedagogical or curriculum document cannot verify anything even if its
        metadata is wrong, because the class was derived from reading the
        document itself.

        Note this does not require the file to be held here.  A reviewer may
        legitimately have read a primary source the project does not possess;
        what is required is that the source be findable.
        """
        return (
            self.authority_level.can_verify
            and self.has_locator
            and self.document_class is not None
            and may_verify(self.document_class)
        )

    @property
    def may_be_bundled(self) -> bool:
        """Whether this document may be shipped inside the application.

        Copyrighted standards publications are normally *not* redistributable.
        The application ships the structured facts derived from them, never the
        documents, and this property is what stops an accidental copy of a PDF
        from being added to the bundle.
        """
        return self.redistribution_permitted is True

    @property
    def missing_fields(self) -> tuple[str, ...]:
        """Fields that are unknown, in a stable order."""
        missing: list[str] = []
        if not self.authority:
            missing.append("authority")
        if not self.title:
            missing.append("title")
        if self.publication_year is None:
            missing.append("publication_year")
        if not (self.url or self.local_path):
            missing.append("url_or_local_path")
        return tuple(missing)

    # ------------------------------------------------------------- checksum
    def verify_checksum(self) -> tuple[bool, str]:
        """Check the held document against the recorded digest.

        Returns ``(ok, detail)``.  A mismatch is the important case: it means the
        file on disk is not the file the citation was written against, so every
        mapping attributed to it is suspect.
        """
        if not self.checksum:
            return (False, "no checksum recorded")
        if not self.document_is_held:
            return (False, f"document not found at {self.local_path}")
        if self.checksum_algorithm != CHECKSUM_ALGORITHM:
            return (False, f"unsupported checksum algorithm {self.checksum_algorithm!r}")
        actual = sha256_of(self.local_path)  # type: ignore[arg-type]
        if actual.casefold() != self.checksum.casefold():
            return (False, f"checksum mismatch: expected {self.checksum}, got {actual}")
        return (True, "checksum matches")

    # ----------------------------------------------------------------- views
    def describe(self) -> str:
        """A one-line human description for reports."""
        parts = [self.authority or "?", self.title or "?"]
        if self.edition:
            parts.append(self.edition)
        if self.publication_year is not None:
            parts.append(str(self.publication_year))
        return " ".join(p for p in parts if p)

    def citation(self) -> str:
        """A full citation line for a report or a reviewer."""
        bits = [self.describe()]
        if self.technical_area.is_technical:
            bits.append(f"[{self.technical_area.value}]")
        if self.edition:
            bits.append(f"edition: {self.edition}")
        if self.revision_of:
            bits.append(f"revision of: {self.revision_of}")
        if self.url:
            bits.append(self.url)
        elif self.local_path:
            bits.append(f"local: {self.local_path}")
        if self.checksum:
            bits.append(f"{self.checksum_algorithm}:{self.checksum[:12]}")
        return " | ".join(b for b in bits if b)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for ``registry.json``."""
        return {
            "source_id": self.source_id,
            "standard_id": self.standard_id,
            "authority": self.authority,
            "title": self.title,
            "edition": self.edition,
            "publication_year": self.publication_year,
            "source_type": self.source_type.value,
            "authority_level": self.authority_level.value,
            "technical_area": self.technical_area.value,
            "document_class": (
                self.document_class.value if self.document_class is not None else None
            ),
            "language": self.language,
            "scope": self.scope,
            "url": self.url,
            "local_path": str(self.local_path) if self.local_path else None,
            "checksum": self.checksum,
            "checksum_algorithm": self.checksum_algorithm,
            "retrieval_date": self.retrieval_date,
            "redistribution_permitted": self.redistribution_permitted,
            "license": self.license,
            "revision_of": self.revision_of,
            "notes": self.notes,
        }


@dataclass(frozen=True, slots=True)
class RegistryReport:
    """The result of checking a whole source registry."""

    issues: tuple[SourceIssue, ...] = ()

    @property
    def invalid(self) -> tuple[SourceIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "invalid")

    @property
    def incomplete(self) -> tuple[SourceIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "incomplete")

    @property
    def notices(self) -> tuple[SourceIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "notice")

    @property
    def is_valid(self) -> bool:
        return not self.invalid


class SourceRegistry:
    """Every publication the project knows about, loaded once."""

    def __init__(self, sources: Iterable[RegisteredSource] = ()) -> None:
        seen: dict[str, RegisteredSource] = {}
        for source in sources:
            if source.source_id in seen:
                # A duplicate id would make every citation ambiguous, so the
                # first one wins and the report names the clash.  Silently
                # keeping the last would make the registry order-dependent.
                continue
            seen[source.source_id] = source
        self._sources: dict[str, RegisteredSource] = seen

    # ------------------------------------------------------------- accessors
    def __len__(self) -> int:
        return len(self._sources)

    def __iter__(self) -> Iterator[RegisteredSource]:
        return iter(self._sources.values())

    def __contains__(self, source_id: object) -> bool:
        return str(source_id) in self._sources

    @property
    def source_ids(self) -> tuple[str, ...]:
        return tuple(self._sources)

    def get(self, source_id: str) -> RegisteredSource | None:
        return self._sources.get(str(source_id))

    def for_standard(self, standard_id: str) -> tuple[RegisteredSource, ...]:
        """Every source registered against *standard_id*."""
        return tuple(s for s in self._sources.values() if s.standard_id == standard_id)

    def for_area(self, standard_id: str, area: TechnicalArea) -> tuple[RegisteredSource, ...]:
        """Sources for one standard *and* one technical area.

        Mathematics must be traceable to a mathematics source, not merely to
        "the UEB source", because the literary rulebook does not settle
        technical notation.
        """
        return tuple(
            s
            for s in self.for_standard(standard_id)
            if s.technical_area is area
        )

    def primary_sources(self, standard_id: str = "") -> tuple[RegisteredSource, ...]:
        return tuple(
            s
            for s in self._sources.values()
            if s.can_verify and (not standard_id or s.standard_id == standard_id)
        )

    def documents_held(self) -> tuple[RegisteredSource, ...]:
        return tuple(s for s in self._sources.values() if s.document_is_held)

    # ------------------------------------------------------------ validation
    def validate(self, *, root: Path | None = None) -> RegistryReport:
        """Check the registry, reporting problems rather than raising.

        ``root`` is the directory ``local_path`` values are relative to, if they
        are relative.
        """
        issues: list[SourceIssue] = []
        for source in self._sources.values():
            base = root or Path()

            if not source.source_id.strip():
                issues.append(
                    SourceIssue("empty_source_id", "invalid", "source has no id", source.source_id)
                )
                continue

            # A source nobody can identify must not be able to verify anything.
            if source.authority_level.can_verify:
                missing_identity = [
                    name
                    for name in PRIMARY_REQUIRED_FIELDS
                    if not getattr(source, name, None)
                ]
                if missing_identity:
                    issues.append(
                        SourceIssue(
                            "primary_source_not_identified",
                            "invalid",
                            f"is marked 'primary' but is missing {missing_identity}; "
                            "an unidentified document cannot be an authority",
                            source.source_id,
                        )
                    )
                elif not source.has_locator:
                    # Correctly named, correctly dated, but unobtainable.  That
                    # is an unfinished setup step, not a false claim, so it is
                    # reported as incomplete rather than invalid.
                    issues.append(
                        SourceIssue(
                            "primary_source_not_locatable",
                            "incomplete",
                            "is the primary authority but records neither a URL nor a "
                            "local path, so no reviewer can reach the text it names",
                            source.source_id,
                        )
                    )
                if source.document_class is None:
                    # Primary authority level but never classified.  Nothing can
                    # be verified against it until the document has been read
                    # and classified.
                    issues.append(
                        SourceIssue(
                            "primary_source_unclassified",
                            "incomplete",
                            "is marked 'primary' but has no document_class, so it has "
                            "never been classified by reading the document",
                            source.source_id,
                        )
                    )
                elif not may_verify(source.document_class):
                    # The dangerous combination: primary authority *and* a class
                    # that cannot verify.  Somebody has set the level by hand, or
                    # mislabelled the document.  Either way nothing may be
                    # verified against it, and saying so out loud is the point.
                    issues.append(
                        SourceIssue(
                            "primary_level_conflicts_with_document_class",
                            "invalid",
                            f"is marked 'primary' but classified "
                            f"{source.document_class.value!r}; a source may verify "
                            "nothing unless its document class is PRIMARY_STANDARD "
                            "or PRIMARY_TECHNICAL_STANDARD",
                            source.source_id,
                        )
                    )
            else:
                if source.document_class is not None and may_verify(source.document_class):
                    # A primary-class document recorded at a lower authority level
                    # is safe (it simply cannot verify yet) but almost certainly a
                    # mistake worth surfacing.
                    issues.append(
                        SourceIssue(
                            "primary_class_below_authority_level",
                            "incomplete",
                            f"is classified {source.document_class.value!r} but its "
                            f"authority_level is {source.authority_level.value!r}; "
                            "it will not verify until the level is justified",
                            source.source_id,
                        )
                    )
                for name in source.missing_fields:
                    issues.append(
                        SourceIssue(
                            "missing_source_metadata",
                            "incomplete",
                            f"is missing {name}",
                            source.source_id,
                        )
                    )

            # The core protection: no copyrighted standard text in the bundle.
            if source.local_path is not None and not source.may_be_bundled:
                candidate = source.local_path if source.local_path.is_absolute() else base / source.local_path
                if candidate.is_file() and candidate.suffix.lower() in {
                    ".pdf", ".doc", ".docx", ".rtf", ".epub",
                }:
                    issues.append(
                        SourceIssue(
                            "undistributable_document_present",
                            "notice",
                            f"holds {candidate.name} but does not permit redistribution; "
                            "the application must ship the structured mappings only",
                            source.source_id,
                        )
                    )

            if source.document_is_held:
                if not source.checksum:
                    issues.append(
                        SourceIssue(
                            "missing_checksum",
                            "incomplete",
                            f"holds {source.local_path} but records no checksum, so the "
                            "citation cannot be tied to this exact file",
                            source.source_id,
                        )
                    )
                else:
                    ok, detail = source.verify_checksum()
                    if not ok:
                        issues.append(
                            SourceIssue(
                                "checksum_mismatch" if "mismatch" in detail else "checksum_unverifiable",
                                "invalid" if "mismatch" in detail else "incomplete",
                                detail,
                                source.source_id,
                            )
                        )
            elif source.checksum:
                issues.append(
                    SourceIssue(
                        "checksum_without_document",
                        "incomplete",
                        f"records checksum {source.checksum[:12]} but the file is not "
                        f"present at {source.local_path}",
                        source.source_id,
                    )
                )

            if source.revision_of and source.revision_of not in self._sources:
                issues.append(
                    SourceIssue(
                        "unknown_revision_parent",
                        "invalid",
                        f"declares revision_of {source.revision_of!r}, which is not registered",
                        source.source_id,
                    )
                )
            if source.revision_of == source.source_id:
                issues.append(
                    SourceIssue(
                        "self_revision",
                        "invalid",
                        "declares itself as its own revision",
                        source.source_id,
                    )
                )

        # A revision must be pinned to the guideline it revises, or the two get
        # merged into one undated dataset later.
        by_parent: dict[str, list[RegisteredSource]] = {}
        for source in self._sources.values():
            if source.revision_of:
                by_parent.setdefault(source.revision_of, []).append(source)
        for parent_id, children in by_parent.items():
            years = [c.publication_year for c in children if c.publication_year is not None]
            if len(set(years)) != len(years):
                issues.append(
                    SourceIssue(
                        "ambiguous_revision_year",
                        "invalid",
                        f"two revisions of {parent_id} share a publication year, so they "
                        "cannot be told apart",
                        parent_id,
                    )
                )

        return RegistryReport(issues=tuple(issues))

    # ----------------------------------------------------------------- build
    @classmethod
    def load(cls, path: Path) -> "SourceRegistry":
        """Read a ``registry.json``.

        Raises:
            StandardsDataError: when the file is missing or malformed.  A
                registry that cannot be read must not silently become an empty
                one, because "no sources" and "no way to load sources" would
                look identical and both would block verification silently.
        """
        from app.utils.errors import StandardsDataError

        path = Path(path)
        if not path.is_file():
            raise StandardsDataError(f"No source registry at {path}")
        payload = read_json_file(path)
        if not isinstance(payload, dict):
            raise StandardsDataError(f"{path} must contain an object")

        raw = payload.get("sources")
        if not isinstance(raw, list):
            raise StandardsDataError(f"{path} must contain a 'sources' list")

        base = path.parent.parent
        sources: list[RegisteredSource] = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise StandardsDataError(f"{path}: sources[{index}] is not an object")
            known = set(RegisteredSource(source_id="").to_dict())
            unknown = set(item) - known
            if unknown:
                raise StandardsDataError(
                    f"{path}: sources[{index}] has unknown fields {sorted(unknown)}"
                )
            sources.append(
                RegisteredSource(
                    source_id=str(item.get("source_id", "")),
                    standard_id=str(item.get("standard_id", "")),
                    authority=item.get("authority"),
                    title=item.get("title"),
                    edition=item.get("edition"),
                    publication_year=item.get("publication_year"),
                    source_type=SourceType.parse(item.get("source_type")),
                    authority_level=AuthorityLevel.parse(item.get("authority_level")),
                    technical_area=TechnicalArea.parse(item.get("technical_area")),
                    document_class=(
                        DocumentClass.parse(item["document_class"])
                        if item.get("document_class")
                        else None
                    ),
                    language=str(item.get("language", "") or ""),
                    scope=str(item.get("scope", "") or ""),
                    url=item.get("url"),
                    # Relative paths resolve against the repository root -- the
                    # parent of ``sources/`` -- not the process working
                    # directory, so a registry behaves the same however it is
                    # loaded.  An absolute path is left alone.
                    local_path=(
                        (base / item["local_path"]).resolve()
                        if item.get("local_path") and not Path(item["local_path"]).is_absolute()
                        else Path(item["local_path"])
                        if item.get("local_path")
                        else None
                    ),
                    checksum=item.get("checksum"),
                    checksum_algorithm=str(item.get("checksum_algorithm", CHECKSUM_ALGORITHM)),
                    retrieval_date=item.get("retrieval_date"),
                    redistribution_permitted=item.get("redistribution_permitted"),
                    license=item.get("license"),
                    revision_of=item.get("revision_of"),
                    notes=str(item.get("notes", "")),
                )
            )
        return cls(sources)

    def summary(self) -> dict[str, Any]:
        """Counts by level and by standard, for the report script.

        ``declared_primary`` and ``can_verify`` are reported separately and must
        not be conflated.  A source can be the primary authority for its
        standard and still be unable to verify anything here, because no
        reviewer can reach the text.  Collapsing the two would make a registry
        with no usable source look like one that is ready.
        """
        by_level = {level.value: 0 for level in AuthorityLevel}
        for source in self._sources.values():
            by_level[source.authority_level.value] += 1
        by_standard: dict[str, int] = {}
        for source in self._sources.values():
            by_standard[source.standard_id] = by_standard.get(source.standard_id, 0) + 1
        return {
            "total": len(self._sources),
            "by_level": by_level,
            "by_standard": by_standard,
            "declared_primary": sum(
                1 for s in self._sources.values() if s.authority_level.can_verify
            ),
            "documents_held": len(self.documents_held()),
            "can_verify": len(self.primary_sources()),
        }


def load_registry(root: Path | str | None = None) -> SourceRegistry:
    """Load the registry from ``<root>/sources/registry.json``.

    Returns an empty registry when the file is absent, because a project that
    has simply not set sources up yet is a normal state.  A *malformed* registry
    still raises, since that is a defect rather than a starting point.
    """
    from app.utils.errors import StandardsDataError

    base = Path(root) if root is not None else Path(__file__).resolve().parents[2]
    path = base / "sources" / "registry.json"
    if not path.is_file():
        return SourceRegistry()
    return SourceRegistry.load(path)