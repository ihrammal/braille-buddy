"""Who is allowed to see which rows.

The user's requirement is blunt: *the application must not teach unverified
Braille data as though it were official.*  That needs one more distinction
beyond the five verification states, because "verified" alone does not say
whether a given screen is making an official claim.

:class:`ReleaseClass` records what a piece of material is:

``OFFICIAL``
    Presents the standard as the standard.  Every symbol it teaches must be
    ``VERIFIED`` against a complete citation.  This is the only class that may
    be presented without a warning.
``DEVELOPMENT``
    Material that exists so the application can be built and demonstrated.  It
    may use ``PROVISIONAL`` rows, but the screen must carry a persistent
    "not verified against a published source" label, and it may never claim
    certification.  This is the class every shipped lesson currently belongs
    to, because no lesson in this project has been reviewed by a braille
    authority.

:class:`ContentPolicy` then enforces the arithmetic.  Its important property is
that ``DEVELOPMENT`` is *not* a loophole: placeholder, conflicting and
deprecated rows are excluded under every policy, because a stand-in cell is
not a weaker claim, it is not a claim at all.

This is deliberately a module with no Qt dependency so the policy can be
tested, and reused by the report script, without starting a GUI.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Iterable, Sequence

from app.standards.models import (
    Standard,
    StandardTable,
    SymbolEntry,
    Verification,
)
from app.utils.errors import ContentError
from app.utils.logging_setup import get_logger

__all__ = [
    "ReleaseClass",
    "ContentPolicy",
    "OFFICIAL_POLICY",
    "DEVELOPMENT_POLICY",
    "REFERENCE_POLICY",
    "get_policy",
    "check_lesson_safety",
    "LessonSafetyReport",
]

_LOG = get_logger("standards.policy")


class ReleaseClass(str, Enum):
    """What a piece of learner-facing material claims to be."""

    OFFICIAL = "official"
    DEVELOPMENT = "development"

    @classmethod
    def parse(cls, value: str) -> "ReleaseClass":
        """Read a release class, defaulting to :attr:`DEVELOPMENT`.

        Defaulting matters: content that does not declare a class must not be
        able to opt itself into the official class by omission.

        An enum member of this class is accepted and returned unchanged.
        ``str()`` of a ``str``-mixin enum yields ``"ReleaseClass.OFFICIAL"``
        rather than ``"official"``, so a caller that round-tripped a member
        through here would silently fall back to ``DEVELOPMENT``.  That fell in
        the safe direction, which is why it went unnoticed, but it quietly
        discarded the caller's intent.
        """
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip().casefold())
        except ValueError:
            return cls.DEVELOPMENT

    @property
    def requires_warning(self) -> bool:
        """Whether material of this class must be labelled on screen."""
        return self is not ReleaseClass.OFFICIAL


@dataclass(frozen=True, slots=True)
class ContentPolicy:
    """Which verification states a given audience may receive."""

    name: str
    release_class: ReleaseClass
    #: Verification states permitted, most permissive last.
    allowed_statuses: tuple[str, ...]
    #: Whether a row must also carry a complete citation.
    #:
    #: The official policy sets this, and the distinction is the point of the
    #: whole phase: "verified" is a *claim*, and only a citation turns the
    #: claim into evidence.  A policy that checked the status alone would let a
    #: row into official material because somebody typed "verified" into it,
    #: which is exactly the failure the source layer exists to prevent.
    require_complete_citation: bool = False

    # ------------------------------------------------------------ predicates
    def allows(self, entry: SymbolEntry) -> bool:
        """Whether *entry* may be shown to this audience.

        Rows with no cell data are refused under every policy: there is nothing
        to show, and a row that looks teachable but renders blank is worse
        than an honest gap.
        """
        if not entry.cells:
            return False
        if entry.verification not in self.allowed_statuses:
            return False
        return not self.require_complete_citation or entry.is_official

    @property
    def allows_official_claims(self) -> bool:
        """Whether this policy's material may be presented as official."""
        return self.release_class is ReleaseClass.OFFICIAL

    # -------------------------------------------------------------- filtering
    def filter_entries(
        self, entries: Iterable[SymbolEntry]
    ) -> tuple[SymbolEntry, ...]:
        """Keep only the entries this audience may receive."""
        return tuple(entry for entry in entries if self.allows(entry))

    def filter_table(self, table: StandardTable) -> StandardTable:
        """Return *table* restricted to this audience's rows.

        The table keeps its identity, so a screen showing an empty filtered
        table can still say which table became empty and why.
        """
        from dataclasses import replace

        return replace(table, entries=self.filter_entries(table.entries))

    def filter_standard(self, standard: Standard) -> Standard:
        """Return *standard* with every table restricted to this audience."""
        from dataclasses import replace

        return replace(
            standard,
            tables={name: self.filter_table(table) for name, table in standard.tables.items()},
        )

    def usable_entries(
        self, standard: Standard, *, level: str | None = None, category: str | None = None
    ) -> tuple[SymbolEntry, ...]:
        """Every row of *standard* this audience may use, optionally filtered."""
        rows: list[SymbolEntry] = []
        for table in standard.iter_tables():
            if category and table.category != category:
                continue
            for entry in table:
                if level and entry.level and entry.level != level:
                    continue
                # A reviewed abbreviation cell can be retained as reference
                # before its context rules are approved. Such rows deliberately
                # have no contraction type and cannot back generated practice.
                if table.name == "grade2" and not entry.is_contraction:
                    continue
                # These reviewed element labels are isolated reference targets,
                # not text tokens that the generic converter can transcribe.
                if entry.entry_id.startswith(("arabic-chemical-elements-review-", "mada-reference-", "arabic-word-reference-", "reviewed-context-")):
                    continue
                if self.allows(entry):
                    rows.append(entry)
        return tuple(rows)

    def describe(self) -> dict[str, object]:
        """Machine-readable form for the report and the About screen."""
        return {
            "name": self.name,
            "release_class": self.release_class.value,
            "allowed_statuses": list(self.allowed_statuses),
            "requires_warning": self.release_class.requires_warning,
        }


#: Official instruction: verified rows only, no label needed.
OFFICIAL_POLICY = ContentPolicy(
    name="official",
    release_class=ReleaseClass.OFFICIAL,
    allowed_statuses=(Verification.VERIFIED,),
    require_complete_citation=True,
)

#: Demonstration and development: verified or provisional, always labelled.
#: Placeholders, conflicts and deprecated rows stay excluded.
DEVELOPMENT_POLICY = ContentPolicy(
    name="development",
    release_class=ReleaseClass.DEVELOPMENT,
    allowed_statuses=(Verification.VERIFIED, Verification.PROVISIONAL),
)

#: The Reference screen: shows everything, because its whole job is to let a
#: reviewer see unverified and rejected rows *with their status attached*.
REFERENCE_POLICY = ContentPolicy(
    name="reference",
    release_class=ReleaseClass.DEVELOPMENT,
    allowed_statuses=Verification.ALL,
)

_POLICIES: dict[str, ContentPolicy] = {
    policy.name: policy for policy in (OFFICIAL_POLICY, DEVELOPMENT_POLICY, REFERENCE_POLICY)
}


def get_policy(name: str) -> ContentPolicy:
    """Look a policy up by name, defaulting to :data:`DEVELOPMENT_POLICY`."""
    return _POLICIES.get(str(name).strip().casefold(), DEVELOPMENT_POLICY)


@dataclass(frozen=True, slots=True)
class LessonSafetyReport:
    """The result of checking one lesson against a policy."""

    lesson_id: str
    release_class: str
    policy: str
    allowed_symbols: tuple[str, ...] = ()
    rejected_symbols: tuple[tuple[str, str], ...] = ()
    is_safe: bool = True
    reason: str = ""

    def describe(self) -> dict[str, object]:
        """Machine-readable form."""
        return {
            "lesson_id": self.lesson_id,
            "release_class": self.release_class,
            "policy": self.policy,
            "is_safe": self.is_safe,
            "reason": self.reason,
            "allowed_symbols": list(self.allowed_symbols),
            "rejected_symbols": [list(pair) for pair in self.rejected_symbols],
        }


def check_lesson_safety(
    lesson_id: str,
    symbols: Sequence[str],
    entries: Iterable[SymbolEntry],
    *,
    release_class: str | ReleaseClass = ReleaseClass.DEVELOPMENT,
    policy: ContentPolicy | None = None,
    converter: Callable[[str], Any] | None = None,
) -> LessonSafetyReport:
    """Decide whether *lesson_id* may be shown, given the rows it needs.

    Args:
        lesson_id: Identifier used in the report.
        symbols: Print symbols the lesson teaches.  These are whole strings
            exactly as the lesson writes them, so they may be single cells,
            words or sentences.
        entries: Candidate rows for those symbols.  Only a single-cell string
            can match a row; anything longer is a translation, not a lookup.
        release_class: What the lesson claims to be.
        policy: Audience policy; defaults to the one implied by
            ``release_class``.
        converter: Translates a string with the same policy the engine uses,
            returning a result whose ``issues`` list is non-empty when
            something in it cannot be rendered.  Anything with no matching row
            is checked this way, so a capital letter, a word or a sentence is
            judged by what it will actually display.

    Returns:
        A :class:`LessonSafetyReport`.  ``is_safe`` is ``False`` when the
        lesson's release class is stricter than what the available rows
        support, when a taught string cannot be rendered under the policy, or
        when it has no usable rows at all.
    """
    resolved_class = (
        release_class if isinstance(release_class, ReleaseClass) else ReleaseClass.parse(release_class)
    )
    active = policy or (OFFICIAL_POLICY if resolved_class is ReleaseClass.OFFICIAL else DEVELOPMENT_POLICY)
    by_symbol: dict[str, SymbolEntry] = {}
    for entry in entries:
        by_symbol.setdefault(entry.symbol, entry)

    allowed: list[str] = []
    rejected: list[tuple[str, str]] = []
    for symbol in symbols:
        entry = by_symbol.get(symbol)
        if entry is None and converter is not None:
            # No row of that exact text.  That is not by itself a problem: a
            # sentence, a word, or a capital letter that is rendered from its
            # lower-case cell has no row of its own and does not need one.  Ask
            # the engine, which indexes only rows the policy allows and folds
            # case, so an unmappable character here means exactly "this would
            # have shown something the policy forbids".
            issues = tuple(str(issue) for issue in getattr(converter(symbol), "issues", ()))
            if issues:
                rejected.append((symbol, f"unmappable: {', '.join(issues[:3])}"))
            else:
                allowed.append(symbol)
        elif entry is None:
            rejected.append((symbol, "no mapping in the dataset"))
        elif not active.allows(entry):
            rejected.append((symbol, entry.verification))
        else:
            allowed.append(symbol)

    reason = ""
    safe = True
    if rejected and resolved_class is ReleaseClass.OFFICIAL:
        safe = False
        reason = (
            f"{len(rejected)} of {len(symbols)} symbol(s) are not verified, but the "
            "lesson is marked official"
        )
    elif rejected:
        # A blocked symbol is blocked whether it is the lesson's only symbol or
        # one of ten.  Allowing the lesson on the grounds that *some* of its
        # symbols are fine would put a placeholder on a learner's display the
        # moment the exercise reached it, which is exactly what the block
        # exists to prevent.  Under the official class this branch is
        # unreachable; it is the development class that needs it.
        safe = False
        reason = (
            f"{len(rejected)} of {len(symbols)} symbol(s) this lesson teaches are "
            f"not usable under the '{active.name}' policy: "
            + ", ".join(f"{symbol} ({why})" for symbol, why in rejected[:5])
        )
    elif not symbols:
        # No symbols means nothing unverified can be reached, so there is
        # nothing to refuse.
        reason = ""
    return LessonSafetyReport(
        lesson_id=lesson_id,
        release_class=resolved_class.value,
        policy=active.name,
        allowed_symbols=tuple(allowed),
        rejected_symbols=tuple(rejected),
        is_safe=safe,
        reason=reason,
    )


def require_safe_lesson(report: LessonSafetyReport) -> None:
    """Raise :class:`ContentError` when *report* says the lesson is unsafe.

    This is the programmatic half of the learner-safety policy: screens call
    it before building a session, so an unsafe lesson cannot be started by
    navigating to it.
    """
    if not report.is_safe:
        raise ContentError(
            f"Lesson '{report.lesson_id}' cannot be shown: {report.reason}",
            message_key="error.unverifiedLesson",
            detail=", ".join(f"{symbol}={status}" for symbol, status in report.rejected_symbols[:8]),
        )
