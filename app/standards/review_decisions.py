"""A permanent, append-only record of one human's decision about one mapping.

Phase 3D adds the missing middle step between *looking* at a queued row and
*promoting* it.  Until now the only durable artefacts were the queue (which
says "read this") and the citation written by promotion (which says "this is
verified").  Nothing recorded the review itself: the moment a person opened
printed page 45, agreed with the extraction, and said so.

That moment is the evidence the whole model rests on, so it is recorded here —
with the reviewer's name, the date, the method, the source location, the value
read from the source, and the decision taken.

Three properties are load-bearing:

* **Recording a decision changes nothing in ``standards/``.**  ``record()``
  writes to one file in ``source_material/review/`` and nowhere else.  Opening
  a row, approving it, rejecting it — none of that is promotion.  Promotion
  stays a separate act through :mod:`app.standards.promotion`, with its own
  gates, and this log is one of the things those gates can consult.
* **There is no bulk method.**  ``record()`` takes exactly one
  :class:`ReviewRecord`.  There is no ``record_many``, no ``approve_all`` and
  no ``approve_batch``; a batch of 26 rows is 26 separate decisions by a person
  who read 26 rows, and an API that collapsed them into one call would be
  recording something nobody did.
* **Nothing is overwritten.**  Each entry keeps a list.  A later decision is
  appended, so the previous value survives for audit, and the record carries a
  snapshot of what the row said before the decision was made.
"""

from __future__ import annotations

import datetime as _datetime
import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Iterable

from app.standards.promotion import _identity_is_plausible, _parse_review_date
from app.utils.errors import StandardsDataError

__all__ = [
    "DECISIONS",
    "PROMOTABLE_DECISIONS",
    "BLOCKING_DECISIONS",
    "REVIEW_METHODS",
    "RECORDS_FILENAME",
    "ReviewRecord",
    "ReviewLog",
    "decision_counts",
]

#: The four decisions a reviewer may record.  The vocabulary is closed on
#: purpose: an unrecognised decision is refused rather than stored, because a
#: status nothing interprets is indistinguishable from a status everything
#: interprets differently.
DECISIONS: tuple[str, ...] = ("APPROVE", "REJECT", "NEEDS_REVIEW", "CONFLICTING")

#: The only decision that lets a promotion past
#: ``review_decision_approved``.  "Needs review" is not a soft approval and
#: "conflicting" is not an approval with a caveat.
PROMOTABLE_DECISIONS: frozenset[str] = frozenset({"APPROVE"})

#: The other three.  Each blocks promotion for its own reason: a rejection is a
#: conclusion, "needs review" says the reviewer did not finish, and
#: "conflicting" says nobody has adjudicated.
BLOCKING_DECISIONS: frozenset[str] = frozenset({"REJECT", "NEEDS_REVIEW", "CONFLICTING"})

#: How the reviewer read the source.  Free text is accepted — the vocabulary
#: exists so a CLI and a window can offer the same three choices, not so the
#: field can be restricted to them.
REVIEW_METHODS: tuple[str, ...] = (
    "VISUAL_READ_OF_PRIMARY_SOURCE",
    "TEXT_LAYER_READ_OF_PRIMARY_SOURCE",
    "SECOND_READER_COMPARISON",
)

#: Name of the file holding the records, resolved against the review directory
#: by whatever loads it.  Kept here so the tool and the tests agree.
RECORDS_FILENAME = "review_records.json"

#: Fields section 6 of the Phase 3D specification names.  A record missing any
#: of them is refused at construction time by :meth:`ReviewLog.record`.
REQUIRED_FIELDS: tuple[str, ...] = (
    "entry_id",
    "standard",
    "reviewed_value",
    "source_id",
    "source_location",
    "reviewer",
    "review_date",
    "review_method",
    "decision",
    "notes",
)


@dataclass(frozen=True, slots=True)
class ReviewRecord:
    """One decision about one mapping, exactly as it will be read later.

    ``reviewed_value`` is what the reviewer says the source shows — the dots
    they read — not what the project currently holds.  Keeping both, plus the
    ``previous_*`` snapshot, means a later reader can see what changed and
    argue with the reading rather than with a diff.
    """

    entry_id: str
    standard: str
    #: What the reviewer read at the source, as text (e.g. "dots [1]" or "⠁").
    reviewed_value: str
    source_id: str
    #: The exact page, rule or table cell the reviewer turned to.
    source_location: str
    reviewer: str
    #: ISO-8601 date the review happened.  Never defaulted, never "today".
    review_date: str
    review_method: str
    decision: str
    notes: str = ""
    # --- audit: what the row said before this decision was recorded ---
    previous_verification: str = ""
    previous_value: str = ""
    #: When this record was written to the log, distinct from ``review_date``
    #: so that a decision made on Tuesday and logged on Wednesday is legible.
    recorded_at: str = ""

    @property
    def is_approval(self) -> bool:
        return self.decision in PROMOTABLE_DECISIONS


def _now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).replace(microsecond=0).isoformat()


def _check(record: ReviewRecord) -> None:
    """Refuse a record that cannot be evidence, naming every gap at once."""
    problems: list[str] = []

    for name in REQUIRED_FIELDS:
        value = getattr(record, name)
        if name == "notes":
            continue
        if not str(value).strip():
            problems.append(f"{name} is empty")

    if record.decision and record.decision not in DECISIONS:
        problems.append(
            f"decision {record.decision!r} is not one of {', '.join(DECISIONS)}"
        )
    if record.reviewer and not _identity_is_plausible(record.reviewer):
        problems.append(
            f"reviewer {record.reviewer.strip()!r} names nobody; a decision must be "
            "attributed to the person who made it"
        )
    if record.review_date:
        parsed = _parse_review_date(record.review_date)
        if parsed is None:
            problems.append(
                f"review_date {record.review_date.strip()!r} is not an ISO-8601 date"
            )
        elif parsed > _datetime.date.today():
            problems.append(f"review_date {parsed.isoformat()} is in the future")
    if not record.review_method.strip():
        problems.append("review_method is empty")

    if problems:
        raise StandardsDataError(
            f"refusing to record a decision for {record.entry_id or '(no entry id)'}: "
            + "; ".join(problems)
        )


@dataclass
class ReviewLog:
    """Append-only decisions, one list per entry id.

    The file is a sidecar in the same spirit as ``reviewer_notes.json``: it
    lives beside the queues, is never bundled, and is not part of any dataset.
    The difference is that this one is *evidence*, so it is validated on the
    way in and never rewritten in place.
    """

    path: Path
    #: entry id -> every decision recorded for it, oldest first.
    entries: dict[str, list[ReviewRecord]] = field(default_factory=dict)

    # ------------------------------------------------------------------ io
    @classmethod
    def load(cls, path: Path) -> "ReviewLog":
        """Read the log.  A missing or unreadable file is an empty log."""
        log = cls(path=path)
        if not path.is_file():
            return log
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise StandardsDataError(f"{path} is not valid JSON: {exc}") from exc
        raw = payload.get("records") if isinstance(payload, dict) else None
        if not isinstance(raw, dict):
            return log
        for entry_id, rows in raw.items():
            if not isinstance(rows, list):
                continue
            history: list[ReviewRecord] = []
            known = set(ReviewRecord.__dataclass_fields__)
            for row in rows:
                if isinstance(row, dict):
                    history.append(
                        ReviewRecord(**{k: v for k, v in row.items() if k in known})
                    )
            log.entries[str(entry_id)] = history
        return log

    def save(self) -> None:
        """Write the log.  This is the only file this module ever writes."""
        payload = {
            "generated_by": "app.standards.review_decisions",
            "note": (
                "A permanent record of human review decisions. It is not part "
                "of any dataset and promotes nothing by itself; promotion is a "
                "separate act through scripts/promote_verified.py, which reads "
                "this file as evidence that a decision was actually made."
            ),
            "decisions": list(DECISIONS),
            "records": {
                entry_id: [asdict(record) for record in history]
                for entry_id, history in sorted(self.entries.items())
            },
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    # ------------------------------------------------------------- queries
    def history(self, entry_id: str) -> tuple[ReviewRecord, ...]:
        """Every decision for *entry id*, oldest first.  Never truncated."""
        return tuple(self.entries.get(entry_id, ()))

    def latest(self, entry_id: str) -> ReviewRecord | None:
        """The most recent decision, or ``None`` when nothing was recorded."""
        rows = self.entries.get(entry_id)
        return rows[-1] if rows else None

    def counts(self) -> dict[str, int]:
        """Decisions counted on each entry's **latest** record.

        Counting every record would double-count an entry that was rejected and
        then approved; what a reader wants is where each row stands now.
        """
        totals = {name: 0 for name in DECISIONS}
        totals["unreviewed"] = 0
        for entry_id in self.entries:
            latest = self.latest(entry_id)
            if latest is None or latest.decision not in totals:
                totals["unreviewed"] += 1
            else:
                totals[latest.decision] += 1
        return totals

    def approval_blocker(
        self, entry_id: str, reviewer: str, review_date: str
    ) -> str | None:
        """Why *entry id* has not been approved for promotion, or ``None``.

        This is the interface :func:`app.standards.promotion.evaluate_promotion`
        consumes.  Returning a reason string rather than a bool keeps the
        explanation attached to the refusal, because a promotion that fails
        with "approval missing" and one that fails with "approved by somebody
        else" are different problems for the person reading it.
        """
        rows = self.entries.get(entry_id)
        if not rows:
            return (
                f"no review decision has been recorded for {entry_id}; the review log is "
                "evidence that a person decided, and an entry nobody has decided about "
                "cannot be promoted"
            )
        latest = rows[-1]
        if latest.decision not in PROMOTABLE_DECISIONS:
            return (
                f"the latest decision recorded for {entry_id} is {latest.decision!r}, which "
                "is not an approval; record APPROVE for this entry, or leave the row alone"
            )
        if latest.reviewer.strip().casefold() != reviewer.strip().casefold():
            return (
                f"the approval for {entry_id} was recorded by {latest.reviewer!r}, but this "
                f"promotion names {reviewer.strip()!r}; a citation must be written by the "
                "person who approved the reading, not by somebody else re-stating it"
            )
        if latest.review_date.strip() != review_date.strip():
            return (
                f"the approval for {entry_id} is dated {latest.review_date.strip()!r} but "
                f"this promotion claims {review_date.strip()!r}; the two dates must be the "
                "day the reading actually happened"
            )
        return None

    # ------------------------------------------------------------ mutation
    def record(self, record: ReviewRecord) -> ReviewRecord:
        """Append one decision.  The only mutating method on this class.

        Deliberately takes a single record.  A caller with a batch calls this
        once per row, which is the point: it cannot be made to look like one
        action when it was twenty-six.
        """
        _check(record)
        stamped = record
        if not record.recorded_at.strip():
            stamped = replace(record, recorded_at=_now())
        self.entries.setdefault(record.entry_id, []).append(stamped)
        return stamped


def decision_counts(records: Iterable[ReviewRecord]) -> dict[str, int]:
    """Count the *latest* decision per entry across an arbitrary sequence.

    Used by reports that already hold a flat list of records rather than a
    :class:`ReviewLog`.
    """
    latest: dict[str, ReviewRecord] = {}
    for record in records:
        latest[record.entry_id] = record
    totals = {name: 0 for name in DECISIONS}
    totals["unreviewed"] = 0
    for record in latest.values():
        if record.decision in totals:
            totals[record.decision] += 1
        else:
            totals["unreviewed"] += 1
    return totals
