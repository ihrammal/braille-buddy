"""The review engine.

A deliberately simple, fully transparent Leitner box system.  No machine
learning, no opaque weighting - a teacher can read the table below and predict
exactly when an item will come back.

===========  =============  ==============================
Box          Interval       Meaning
===========  =============  ==============================
0            immediately    just answered incorrectly
1            1 day          answered correctly once
2            3 days         twice in a row
3            7 days
4            16 days
5            35 days        mastered; no longer scheduled
===========  =============  ==============================

An item leaves the queue when it reaches :data:`MASTERY_BOX`.  An incorrect
answer always returns it to box 0 and increments its lapse count, because a
Leitner box that ignores errors is not a review system.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final, Sequence

from app.database.repositories import ReviewItemRecord, ReviewRepository

__all__ = [
    "ReviewEngine",
    "ReviewItem",
    "BOX_INTERVALS_DAYS",
    "MASTERY_BOX",
    "MAX_DUE_ITEMS",
]

#: Days until an item in each box becomes due again.
BOX_INTERVALS_DAYS: Final[tuple[int, ...]] = (0, 1, 3, 7, 16, 35)

#: Reaching this box marks the item mastered.
MASTERY_BOX: Final = len(BOX_INTERVALS_DAYS) - 1

#: Upper bound on how many items a review session offers at once.
MAX_DUE_ITEMS: Final = 20


@dataclass(frozen=True, slots=True)
class ReviewItem:
    """One scheduled review, ready to be turned into an exercise."""

    key: str
    symbol_text: str
    expected: str
    prompt: str
    category: str
    box_index: int
    wrong_count: int
    item_id: int = 0

    @classmethod
    def from_record(cls, record: ReviewItemRecord) -> "ReviewItem":
        """Adapt a database record to the exercise layer's needs."""
        return cls(
            key=record.symbol_key,
            symbol_text=record.symbol_text or "",
            expected=record.answer or "",
            prompt=record.prompt or record.symbol_text or "",
            category=record.category or "",
            box_index=record.box_index,
            wrong_count=record.wrong_count,
            item_id=record.id,
        )


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


class ReviewEngine:
    """Schedules and reports on review items."""

    def __init__(self, repository: ReviewRepository) -> None:
        self._repo = repository

    # -------------------------------------------------------------- writing
    def register(
        self,
        *,
        track_id: str,
        symbol_key: str,
        symbol_text: str = "",
        prompt: str = "",
        answer: str = "",
        category: str = "",
        correct: bool,
    ) -> ReviewItemRecord:
        """Add or refresh a review item after a graded answer.

        The counters are recorded first, then the item is moved to its next
        Leitner box, so that the documented table holds from the very first
        answer:

        * a correct answer promotes the item one box, so a symbol answered
          correctly the first time becomes due again in 1 day, not immediately;
        * a wrong answer drops it back to box 0 and it is due at once.

        Returns the stored record, whose ``is_due`` flag tells the caller
        whether the symbol will come back in this session.
        """
        record = self._repo.add_or_update(
            track_id=track_id,
            symbol_key=symbol_key,
            symbol_text=symbol_text,
            prompt=prompt,
            answer=answer,
            category=category,
            was_correct=correct,
        )
        return self._reschedule(record.box_index, correct=correct, item_id=record.id)

    def review(self, item: ReviewItem, *, correct: bool) -> ReviewItemRecord:
        """Apply a review outcome and reschedule *item*."""
        current = self._repo.get(item.item_id)
        if current is None:  # pragma: no cover - defensive
            raise LookupError(f"review item {item.item_id} disappeared")
        self._repo.add_or_update(
            track_id=current.track_id,
            symbol_key=item.key,
            symbol_text=item.symbol_text,
            prompt=item.prompt,
            answer=item.expected,
            category=item.category,
            was_correct=correct,
        )
        return self._reschedule(current.box_index, correct=correct, item_id=item.item_id)

    def _reschedule(self, current_box: int, *, correct: bool, item_id: int) -> ReviewItemRecord:
        """Move *item_id* to its next box and return the updated record."""
        if correct:
            box = min(current_box + 1, MASTERY_BOX)
            due = _now() + timedelta(days=BOX_INTERVALS_DAYS[box])
            mastered = box >= MASTERY_BOX
        else:
            box = 0
            due = _now()
            mastered = False
        self._repo.set_box(item_id, box, _iso(due), mastered)
        row = self._repo.get(item_id)
        if row is None:  # pragma: no cover - defensive
            raise LookupError(f"review item {item_id} disappeared")
        return row

    # -------------------------------------------------------------- reading
    def due(self, track_id: str | None = None, *, limit: int = MAX_DUE_ITEMS) -> list[ReviewItem]:
        """Items ready for review, hardest (most wrong) first."""
        return [ReviewItem.from_record(record) for record in self._repo.due_items(track_id, limit=limit)]

    def queue(self, track_id: str | None = None) -> list[ReviewItem]:
        """Every item, mastered or not."""
        return [ReviewItem.from_record(record) for record in self._repo.all_items(track_id)]

    def due_count(self, track_id: str | None = None) -> int:
        """How many items are due right now."""
        return self._repo.count_due(track_id)

    def mastered_count(self, track_id: str | None = None) -> int:
        """How many items have reached the final box."""
        return sum(1 for item in self.queue(track_id) if item.box_index >= MASTERY_BOX)

    def difficulties(self, track_id: str | None = None) -> list[tuple[str, int]]:
        """``(symbol_key, wrong_count)`` for the worst items, best first."""
        items = self.queue(track_id)
        ranked: Sequence[tuple[str, int]] = sorted(
            ((item.key, item.wrong_count) for item in items if item.wrong_count > 0),
            key=lambda pair: (-pair[1], pair[0]),
        )
        return list(ranked)

    def forget(self, item: ReviewItem) -> None:
        """Remove one item from the queue (learner asked to never see it again)."""
        self._repo.remove(item.item_id)

    def clear(self) -> None:
        """Empty the queue."""
        self._repo.clear()

    def next_batch(self, track_id: str, *, limit: int = MAX_DUE_ITEMS) -> list[ReviewItem]:
        """Return the next review session for a track.

        Falls back to the hardest items even when nothing is due yet, so the
        Review screen is never empty for a learner who wants to practise.
        """
        due = self.due(track_id, limit=limit)
        if due:
            return due
        hardest = self.difficulties(track_id)[:limit]
        by_key = {item.key: item for item in self.queue(track_id)}
        return [by_key[key] for key, _ in hardest if key in by_key]
