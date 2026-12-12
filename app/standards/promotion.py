"""Explicit promotion of a single mapping to ``verified``.

Promotion is the one operation in this project that can turn unverified data
into official teaching material, so it is the one operation with no shortcut.
A row is promoted only when all of the following hold:

1. the cited source exists in the registry and is ``primary``;
2. that source is locatable, so a second reviewer can reach the same text;
3. the exact location within the source is recorded;
4. a named, plausible human reviewed it, and said so;
5. the date is a real ISO-8601 date, not a placeholder;
6. the required citation metadata is complete;
7. the row is not a placeholder, a conflict or a deprecated entry;
8. the row was not still sitting in a queue state that means *nobody has read
   the source* — an OCR candidate, a visual check, an unresolved extraction or
   a missing source location can never be promoted.

Every failure mode is reported rather than raised, because a reviewer working
through a batch of decisions needs to see all of them at once, not one per run.

Three things this module will not do, and the reasoning matters more than the
code:

* **It will not promote a batch.** ``promote_all`` is absent by design.  A
  mapping verified by someone who read the text is not thereby verified for
  every mapping; running a script across a whole table converts "a person
  checked this" into "a machine checked this", which is the claim the whole
  verification model exists to avoid.
* **It will not invent a reviewer.** ``verified_by`` and ``verification_date``
  are required, non-empty, and not invented.  There is no default identity and
  no "today" fallback, because a citation naming a reviewer who did not read
  the text is fabricated provenance.  A value like ``unknown`` or ``auto`` is
  rejected for the same reason a blank is: it names nobody.
* **It will not accept agreement as evidence.** The gate is a primary source,
  not a majority of implementations, and not an OCR reading of one.
"""

from __future__ import annotations

import datetime as _datetime
from dataclasses import dataclass, field
from typing import Protocol

from app.standards.models import SourceRecord, SymbolEntry, Verification
from app.standards.documents import may_verify
from app.standards.review import ARABIC_REVIEW_STATUSES, UEB_REVIEW_STATUSES
from app.standards.sources import AuthorityLevel, RegisteredSource, SourceRegistry

__all__ = [
    "PromotionRequest",
    "PromotionOutcome",
    "PromotionReport",
    "ReviewApprovalSource",
    "BLOCKING_REVIEW_STATUSES",
    "REVIEWED_STATUSES",
    "evaluate_promotion",
    "apply_promotion",
]


class ReviewApprovalSource(Protocol):
    """What a review log must expose for the approval gate to run.

    Declared here rather than imported from
    :mod:`app.standards.review_decisions` so this module does not depend on it;
    the review log is the thing that depends on promotion's helpers, and
    reversing that would make the two modules import each other.
    """

    def approval_blocker(
        self, entry_id: str, reviewer: str, review_date: str
    ) -> str | None:
        """Why this entry lacks a matching approval, or ``None`` when it has one."""
        ...


#: The gates, in the order a reviewer is asked about them.  A request must pass
#: every one; the list is the contract, and the reason strings are the argument
#: for why each gate exists.
REQUIRED_GATES: tuple[str, ...] = (
    "source_registered",
    "source_is_primary",
    "source_is_locatable",
    "source_location_recorded",
    "reviewer_recorded",
    "reviewer_identity_plausible",
    "verification_date_recorded",
    "review_date_well_formed",
    "citation_complete",
    "entry_not_deprecated",
    "entry_not_placeholder",
    "entry_not_conflicting",
    "review_status_allows_promotion",
    "review_decision_approved",
)

#: Review-queue statuses that mean *nobody has read the source yet*.  A request
#: carrying one of these is refused: an extraction, an OCR reading or a page
#: pointer is a lead for a reviewer, and promoting on one would turn a machine's
#: guess into a citation.  Derived from the builders' own vocabularies so the
#: gate cannot drift away from the statuses they actually produce.
_BLOCKING = frozenset(
    name
    for name in tuple(UEB_REVIEW_STATUSES) + tuple(ARABIC_REVIEW_STATUSES)
    if name not in {"REVIEWED", "VERIFIED"}
)
BLOCKING_REVIEW_STATUSES: frozenset[str] = _BLOCKING

#: The statuses a reviewer may promote from, because they state that the
#: reviewer read the source themselves rather than that a tool had looked.
REVIEWED_STATUSES: frozenset[str] = frozenset({"REVIEWED", "SOURCE_REVIEWED"})

#: Strings that name nobody.  A reviewer field holding one of these is as empty
#: as a blank, and is refused for the same reason: a citation naming a reviewer
#: who did not read the text is fabricated provenance.
_PLACEHOLDER_IDENTITIES: frozenset[str] = frozenset(
    {
        "unknown", "unspecified", "unnamed", "anonymous", "nobody", "n/a", "na",
        "none", "null", "tbd", "tba", "todo", "pending", "auto", "automatic",
        "system", "bot", "script", "machine", "default", "placeholder", "test",
        "tester", "admin", "user", "me", "self", "someone", "any", "xxx", "x",
        "?", "-", "--", "??", "n.a.", "not applicable", "not known",
    }
)


def _identity_is_plausible(value: str) -> bool:
    """Whether *value* names a person rather than a placeholder.

    Deliberately conservative: it refuses an empty value, a value that reduces
    to one of the placeholder words above, and a value with no letters or digits
    at all.  It does not try to guess whether a real name is *correct* — that is
    not this module's business — only whether anybody was named.
    """
    text = value.strip()
    if not text:
        return False
    if text.casefold() in _PLACEHOLDER_IDENTITIES:
        return False
    return any(character.isalnum() for character in text)


def _parse_review_date(value: str) -> _datetime.date | None:
    """Read an ISO-8601 date, or ``None`` when the value is not one.

    A date is not accepted on a promise.  ``30/09/2026``, ``September 2026``,
    ``today`` and ``0000-00-00`` are all refusals rather than best guesses,
    because a reconstructed date is not evidence of when the check happened.
    """
    text = value.strip()
    if not text:
        return None
    try:
        return _datetime.date.fromisoformat(text)
    except ValueError:
        return None



@dataclass(frozen=True, slots=True)
class PromotionRequest:
    """One reviewer's decision about one mapping.

    ``entry_id`` identifies the row rather than the symbol, because two rows can
    legitimately share a print symbol (an opening and a closing quote, a
    regional variant of a letter) and a decision about one of them says nothing
    about the other.
    """

    entry_id: str
    source_id: str
    #: The page, rule number or table cell the reviewer read.
    source_location: str
    #: Who did the check.  Required, and never defaulted.
    verified_by: str
    #: ISO-8601 date of the check.  Required, and never defaulted.
    verification_date: str
    #: Optional record of what the review concluded.
    notes: str = ""
    #: The standard the row belongs to, for reporting.
    standard_id: str = ""
    #: The review-queue status the row carried, when the decision came out of a
    #: review queue.  It is checked rather than trusted: a row still marked
    #: ``NEEDS_VISUAL_CHECK`` or ``OCR_CANDIDATE`` is refused even when every
    #: other gate passes, because no human has read the source yet.  Empty means
    #: the decision did not come from a queue, and every other gate still
    #: applies.
    review_status: str = ""

    @property
    def symbol(self) -> str:
        return self.entry_id


@dataclass(frozen=True, slots=True)
class PromotionOutcome:
    """The result of checking one request against every gate."""

    request: PromotionRequest
    #: Gate name to why it failed.  Empty means every gate that ran passed.
    failures: dict[str, str] = field(default_factory=dict)
    #: Gates that were not evaluated at all, with why not.  A gate nobody ran
    #: must never be indistinguishable from a gate that passed: the two look
    #: identical in a green result, and only one of them means anything.
    gates_not_checked: tuple[str, ...] = ()
    #: The citation that would be attached, when the gates passed.
    citation: SourceRecord | None = None

    @property
    def approved(self) -> bool:
        return not self.failures

    def describe(self) -> str:
        if self.approved:
            suffix = ""
            if self.gates_not_checked:
                suffix = (
                    f" (not checked: {', '.join(self.gates_not_checked)})"
                )
            return f"{self.request.entry_id}: approved{suffix}"
        reasons = "; ".join(f"{name}: {why}" for name, why in sorted(self.failures.items()))
        return f"{self.request.entry_id}: refused ({reasons})"


@dataclass(frozen=True, slots=True)
class PromotionReport:
    """Every outcome from one promotion run."""

    outcomes: tuple[PromotionOutcome, ...] = ()

    @property
    def approved(self) -> tuple[PromotionOutcome, ...]:
        return tuple(o for o in self.outcomes if o.approved)

    @property
    def refused(self) -> tuple[PromotionOutcome, ...]:
        return tuple(o for o in self.outcomes if not o.approved)

    @property
    def promoted_count(self) -> int:
        """How many rows were actually written as ``verified``.

        Zero unless the caller applied the outcomes.
        """
        return 0


def _check_source(
    request: PromotionRequest, registry: SourceRegistry, failures: dict[str, str]
) -> RegisteredSource | None:
    """Apply gates 1-3, returning the source when all three pass."""
    source = registry.get(request.source_id)

    if source is None:
        failures["source_registered"] = (
            f"source {request.source_id!r} is not in the registry, so the claim cannot be "
            "checked against anything"
        )
        return None
    if not source.authority_level.can_verify:
        failures["source_is_primary"] = (
            f"{source.source_id} is authority level {source.authority_level.value!r}; only a "
            f"{AuthorityLevel.PRIMARY.value!r} source may verify a mapping. Secondary sources "
            "cross-check, tertiary material suggests where to look, and unverified material "
            "proves nothing"
        )
    if not source.has_locator:
        failures["source_is_locatable"] = (
            f"{source.source_id} records neither a URL nor a local path, so no second reviewer "
            "can reach the text this decision rests on"
        )
    if source.document_class is None or not may_verify(source.document_class):
        # Reported separately from the authority level, because they fail for
        # different reasons and the difference matters.  A source can be
        # primary *as metadata* and still be a workbook; a teaching document
        # may describe a symbol perfectly and still establish nothing about it.
        actual = (
            source.document_class.value
            if source.document_class is not None
            else "unclassified"
        )
        failures["source_is_primary_document_class"] = (
            f"{source.source_id} is classified {actual!r}; only a PRIMARY_STANDARD or "
            "PRIMARY_TECHNICAL_STANDARD document may verify a mapping. Secondary references "
            "cross-check, pedagogical and curriculum material inform teaching order, and "
            "unclassified documents have not been read closely enough to be cited"
        )
    if not request.source_location.strip():
        failures["source_location_recorded"] = (
            "no page, rule or table cell was recorded; a reviewer must be able to turn to the "
            "exact place the mapping was read"
        )
    return source


def evaluate_promotion(
    request: PromotionRequest,
    registry: SourceRegistry,
    entry: SymbolEntry | None = None,
    review_log: ReviewApprovalSource | None = None,
) -> PromotionOutcome:
    """Check one promotion request against every gate.

    Nothing is written.  A caller that wants the row changed must pass the
    outcome to :func:`apply_promotion`, which refuses an unapproved outcome.

    ``review_log`` is the permanent record of human decisions from
    :mod:`app.standards.review_decisions`.  When supplied, the
    ``review_decision_approved`` gate requires an ``APPROVE`` for this entry by
    this reviewer on this date.  When omitted that gate does not run, and the
    outcome says so in :attr:`PromotionOutcome.gates_not_checked` — reported
    rather than silently passed, because an unchecked gate and a passed gate
    print the same green and mean opposite things.  ``scripts/promote_verified.py``
    always supplies the log, so the documented workflow never skips it.
    """
    failures: dict[str, str] = {}
    not_checked: list[str] = []
    source = _check_source(request, registry, failures)

    # Gate 4: a human actually did this.  Both fields are required and neither
    # is defaulted, because a citation naming a reviewer who did not read the
    # text is fabricated provenance.
    if not request.verified_by.strip():
        failures["reviewer_recorded"] = (
            "no reviewer named. A promotion must record who read the source; this is not "
            "filled in automatically because an invented name is worse than a missing one"
        )
    elif not _identity_is_plausible(request.verified_by):
        failures["reviewer_identity_plausible"] = (
            f"the reviewer field reads {request.verified_by.strip()!r}, which names nobody. A "
            "citation must name the person who read the source, not a placeholder standing in "
            "for them"
        )
    if not request.verification_date.strip():
        failures["verification_date_recorded"] = (
            "no verification date recorded, and today's date is not assumed: the date has to "
            "be the day the check actually happened"
        )
    elif _parse_review_date(request.verification_date) is None:
        failures["review_date_well_formed"] = (
            f"{request.verification_date.strip()!r} is not an ISO-8601 date (YYYY-MM-DD). The "
            "date is not reconstructed or guessed, because a reconstructed date is not evidence "
            "of when the check happened"
        )
    else:
        recorded = _parse_review_date(request.verification_date)
        if recorded is not None and recorded > _datetime.date.today():
            failures["review_date_well_formed"] = (
                f"the review date {recorded.isoformat()} is in the future, so it cannot be the "
                "day the check happened"
            )

    # Gates 7 and 8 are checked before the citation is assembled, so an outcome
    # that fails them can never carry a citation alongside its failures.  A
    # citation attached to a refused promotion is exactly the kind of artefact
    # that later gets mistaken for evidence.
    if entry is not None:
        if entry.verification == Verification.DEPRECATED:
            failures["entry_not_deprecated"] = (
                "the row is deprecated; promote the replacement instead"
            )
        if entry.verification == Verification.PLACEHOLDER:
            failures["entry_not_placeholder"] = (
                "the row is a placeholder, so its cell data is a stand-in rather than a claim "
                "about the standard. A placeholder cannot be promoted; replace it with the "
                "mapping read from the source first"
            )
        if entry.verification == Verification.CONFLICTING:
            failures["entry_not_conflicting"] = (
                "sources disagree about this row and nothing has been adjudicated. Promote the "
                "chosen mapping instead of promoting the conflict"
            )

    # Gate 8: the row must not still be waiting for somebody to read it.  This
    # is the gate that makes the review queues meaningful rather than decorative:
    # an extraction, an OCR reading or a page pointer is not a review.
    status = request.review_status.strip().upper()
    if status and status not in REVIEWED_STATUSES:
        if status in BLOCKING_REVIEW_STATUSES:
            failures["review_status_allows_promotion"] = (
                f"the row is still {status!r} in the review queue, which means nobody has read "
                "the source. A reviewer must read the actual source evidence and record that "
                f"they did ({' or '.join(sorted(REVIEWED_STATUSES))}); OCR output and page "
                "pointers are leads, never evidence"
            )
        else:
            failures["review_status_allows_promotion"] = (
                f"{request.review_status.strip()!r} does not record that a reviewer read the "
                f"source. Promote from {' or '.join(sorted(REVIEWED_STATUSES))}, which are "
                "the only statuses that mean somebody read it; 'VERIFIED' is a dataset "
                "state this call would be setting, not a review it can start from"
            )

    # Gate 9: somebody recorded a decision before this promotion was attempted.
    # The queue status above says *nobody has read it*; this gate says a person
    # read it and did not merely nod at an extraction.  Approval, rejection and
    # "needs review" all live in the same log, so a row the reviewer rejected
    # cannot be promoted by a later caller who never saw the rejection.
    if review_log is None:
        not_checked.append("review_decision_approved")
    else:
        blocker = review_log.approval_blocker(
            request.entry_id, request.verified_by, request.verification_date
        )
        if blocker is not None:
            failures["review_decision_approved"] = blocker

    citation: SourceRecord | None = None
    if source is not None and not failures:
        citation = SourceRecord(
            source_id=source.source_id,
            source_title=source.title or "",
            source_authority=source.authority or "",
            source_version=source.edition or "",
            source_year=str(source.publication_year or ""),
            source_location=source.url or (str(source.local_path) if source.local_path else ""),
            page_or_section=request.source_location,
            verification_status=Verification.VERIFIED,
            verified_by=request.verified_by.strip(),
            verification_date=request.verification_date.strip(),
            notes=request.notes,
        )
        if not citation.is_complete:
            gaps = list(citation.missing_fields())
            failures["citation_complete"] = (
                f"the resulting citation is incomplete: missing {gaps}. A verified row with an "
                "incomplete citation is exactly the claim this project refuses to publish"
            )
            citation = None

    return PromotionOutcome(
        request=request,
        failures=dict(failures),
        gates_not_checked=tuple(not_checked),
        citation=citation,
    )


def apply_promotion(entry: SymbolEntry, outcome: PromotionOutcome) -> SymbolEntry:
    """Return *entry* promoted to ``verified``, or raise if it is not approved.

    The citation is *added*, not substituted: a row may already carry other
    sources, and losing them would destroy provenance that was already
    recorded.  The promotion citation goes first, so the evidence the promotion
    actually rests on is the one a reader meets.
    """
    from app.utils.errors import StandardsDataError

    if "review_decision_approved" in outcome.gates_not_checked:
        # An outcome that never consulted the review log does not record that
        # anybody approved anything, however many other gates it cleared.  The
        # citation it carries would read like a completed review, which is
        # exactly the artefact this project refuses to create.
        raise StandardsDataError(
            f"refusing to promote {outcome.request.entry_id}: the "
            "review_decision_approved gate was never checked, so this outcome "
            "does not record that a person approved the reading. Pass the "
            "review log to evaluate_promotion() and record an APPROVE first."
        )
    if not outcome.approved or outcome.citation is None:
        raise StandardsDataError(
            f"refusing to promote {outcome.request.entry_id}: {outcome.describe()}"
        )
    existing = tuple(
        source for source in entry.source_records if source.source_id != outcome.citation.source_id
    )
    return SymbolEntry(
        symbol=entry.symbol,
        cells=entry.cells,
        name=entry.name,
        language=entry.language,
        level=entry.level,
        category=entry.category,
        pronunciation=entry.pronunciation,
        description=entry.description,
        examples=entry.examples,
        notes=entry.notes,
        verification=Verification.VERIFIED,
        sources=entry.sources,
        variant=entry.variant,
        contraction_type=entry.contraction_type,
        condition=entry.condition,
        group_indicator=entry.group_indicator,
        join_previous=entry.join_previous,
        join_next=entry.join_next,
        entry_id=entry.entry_id,
        source_records=(outcome.citation,) + existing,
        notation=entry.notation,
    )