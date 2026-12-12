"""Context-aware translation interfaces.

Phase 2 does **not** ship a finished translator.  It ships the contract, the
rule representation, and an engine that is honest about what it cannot do.
That is deliberate: a translator that silently emits nothing for an
unmapped character looks like a bug in the engine, whereas an
:class:`TranslationResult` carrying an :class:`TranslationIssue` says exactly
what is missing and where.

The design rule is that *every* refusal is reported, never guessed:

* an unknown print character is ``unknown_symbol``;
* a symbol present in more than one table for the current context is
  ``ambiguous_symbol``;
* a frame the dataset has no table for (computer notation for Arabic Braille
  2002) is ``unsupported_notation``;
* a row whose sources disagree is ``conflicting_rule``;
* a row that is not verified under the active policy is ``unverified_rule``.

The caller decides what to do with a partial result.  A translation that
needed any of the above is flagged, and :attr:`TranslationResult.is_complete`
is ``False``, so a screen can refuse to present it as finished.

These are the pieces a future phase fills in:

*Grade 2* needs word-boundary detection, indicator insertion, capitalisation
and numeric mode, all of which are :class:`TranslationContext` flags the
caller sets today.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Final, Sequence

from app.standards.models import (
    Standard,
    SymbolEntry,
    Verification,
)
from app.standards.notation import NotationKind, table_for_notation
from app.standards.policy import ContentPolicy, DEVELOPMENT_POLICY
from app.utils.logging_setup import get_logger

__all__ = [
    "TranslationIssueKind",
    "TranslationIssue",
    "TranslationContext",
    "TranslationRule",
    "TranslationResult",
    "BrailleTranslator",
]

_LOG = get_logger("standards.translation")


class TranslationIssueKind(str, Enum):
    """Why a translator could not finish a piece of text."""

    UNKNOWN_SYMBOL = "unknown_symbol"
    AMBIGUOUS_SYMBOL = "ambiguous_symbol"
    UNSUPPORTED_NOTATION = "unsupported_notation"
    CONFLICTING_RULE = "conflicting_rule"
    UNVERIFIED_RULE = "unverified_rule"
    BLOCKED_RULE = "blocked_rule"
    EMPTY_INPUT = "empty_input"
    MISSING_CONTEXT = "missing_context"

    @classmethod
    def parse(cls, value: str) -> "TranslationIssueKind":
        """Read a kind, defaulting to :attr:`UNKNOWN_SYMBOL`."""
        for kind in cls:
            if kind.value == str(value).strip().casefold():
                return kind
        return cls.UNKNOWN_SYMBOL


#: Kinds that mean a character was read and then refused, so it produced no
#: cell at all.  A result carrying one of these cannot be as trustworthy as
#: its applied rows, because part of the text never made it into the Braille.
_REFUSED_KINDS = frozenset(
    {
        TranslationIssueKind.UNKNOWN_SYMBOL.value,
        TranslationIssueKind.CONFLICTING_RULE.value,
        TranslationIssueKind.UNVERIFIED_RULE.value,
        TranslationIssueKind.BLOCKED_RULE.value,
    }
)


@dataclass(frozen=True, slots=True)
class TranslationIssue:
    """One reason part of a translation is missing or uncertain."""

    kind: str
    message: str
    #: The print text this issue is about, when there is one.
    symbol: str = ""
    #: Where in the input it occurred.
    position: int = -1
    #: Verification status of the row involved, when there is one.
    verification: str = ""
    #: The rows in dispute, for ambiguity and conflict.
    entry_ids: tuple[str, ...] = ()

    @property
    def type(self) -> TranslationIssueKind:
        """The issue kind as an enum member."""
        return TranslationIssueKind.parse(self.kind)

    @property
    def is_fatal(self) -> bool:
        """Whether this issue means the result must not be presented as final.

        Unverified and blocked rows make a *development* translation
        unpresentable as official but still usable for a labelled draft, so
        they are non-fatal.  Everything else leaves a real gap.
        """
        return self.type not in (
            TranslationIssueKind.UNVERIFIED_RULE,
            TranslationIssueKind.BLOCKED_RULE,
        )

    def describe(self) -> dict[str, Any]:
        """Machine-readable form."""
        return {
            "kind": self.kind,
            "message": self.message,
            "symbol": self.symbol,
            "position": self.position,
            "verification": self.verification,
            "entry_ids": list(self.entry_ids),
            "fatal": self.is_fatal,
        }

    def __str__(self) -> str:
        where = f" at position {self.position}" if self.position >= 0 else ""
        return f"{self.kind}: {self.message}{where}"


@dataclass(frozen=True, slots=True)
class TranslationContext:
    """Everything a translator needs to know beyond the text itself.

    The defaults describe Grade 1 literary text, which is the conservative
    choice: a caller that forgets to say it is not about to get Grade 2
    contractions applied by accident.
    """

    notation: NotationKind = NotationKind.TEXT
    level: str = "grade1"
    #: Emit a capital letter indicator before an upper-case character.
    capitalise: bool = True
    #: Emit the numeric indicator when a number follows.
    numeric_mode: bool = True
    #: Treat each space as a Braille space and reset numeric mode.
    preserve_spaces: bool = True
    #: Apply Grade 2 contractions when the level permits them.
    use_contractions: bool = False
    #: Free-form marker for a future phase; carried through to the result.
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not str(self.level).strip():
            raise ValueError("TranslationContext.level must not be empty")

    @property
    def is_grade2(self) -> bool:
        """Whether this context asks for contracted text."""
        return self.level == "grade2" and self.use_contractions

    @property
    def consults_grade2(self) -> bool:
        """Whether the ``grade2`` table may contribute at all."""
        return self.level == "grade2"

    def describe(self) -> dict[str, Any]:
        """Machine-readable form."""
        return {
            "notation": self.notation.value,
            "level": self.level,
            "capitalise": self.capitalise,
            "numeric_mode": self.numeric_mode,
            "preserve_spaces": self.preserve_spaces,
            "use_contractions": self.use_contractions,
            "tags": list(self.tags),
        }


@dataclass(frozen=True, slots=True)
class TranslationRule:
    """One applicable mapping, with the provenance that makes it auditable.

    A rule is only *applies* when its entry passes the active policy, so a
    rule carrying a placeholder can never be selected.
    """

    entry: SymbolEntry
    table: str
    #: Lower sorts first, so core tables beat specialised ones.
    priority: int = 100
    #: Optional guard, used by Grade 2 work in a later phase.
    applies: Callable[[TranslationContext], bool] | None = None
    note: str = ""

    def matches(self, context: TranslationContext) -> bool:
        """Whether this rule is eligible in *context*."""
        if self.applies is not None and not self.applies(context):
            return False
        return bool(self.entry.cells)

    @property
    def verification(self) -> str:
        """Verification status of the underlying row."""
        return self.entry.verification

    def describe(self) -> dict[str, Any]:
        """Machine-readable form."""
        return {
            "entry_id": self.entry.entry_id,
            "table": self.table,
            "priority": self.priority,
            "symbol": self.entry.symbol,
            "braille_unicode": self.entry.braille_unicode,
            "dot_numbers": list(self.entry.dots),
            "verification": self.entry.verification,
            "source_citation": self.entry.source_citation,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class TranslationResult:
    """The outcome of one translation, successful or not.

    ``braille`` is what the caller can safely render.  It is never padded
    with invented cells: a character with no rule contributes nothing, and the
    reason is in :attr:`issues`.
    """

    text: str = ""
    braille: str = ""
    cells: tuple[tuple[int, ...], ...] = ()
    context: TranslationContext = field(default_factory=TranslationContext)
    rules_applied: tuple[TranslationRule, ...] = ()
    issues: tuple[TranslationIssue, ...] = ()
    #: Unmapped print characters, in the order they occurred.
    unmapped: tuple[str, ...] = ()

    @property
    def verification(self) -> str:
        """The weakest verification status among the rules that produced this.

        The least trustworthy input decides.  A refused character is not in
        ``rules_applied``, so it has to be folded in here rather than left to
        the applied rows, or a text that is half-verified could still present
        itself as verified while part of it produced no cell at all.
        """
        return self.max_verification

    @property
    def may_be_presented_as_official(self) -> bool:
        """Whether this result is backed entirely by verified, cited rows."""
        return bool(self.rules_applied) and self.verification == Verification.VERIFIED

    @property
    def is_complete(self) -> bool:
        """Whether the translation can be presented without caveats.

        ``False`` as soon as any issue was recorded, so a caller can gate on a
        single property instead of inspecting the issue list.
        """
        return not self.issues

    @property
    def is_usable(self) -> bool:
        """Whether anything at all was produced."""
        return bool(self.braille)

    @property
    def has_fatal_issue(self) -> bool:
        """Whether a gap, rather than merely a caveat, was recorded."""
        return any(issue.is_fatal for issue in self.issues)

    @property
    def max_verification(self) -> str:
        """The weakest verification state among the rules applied.

        This is the number a screen should show next to a draft translation:
        the best answer is "as good as the worst row that produced it".
        """
        order = (Verification.VERIFIED, Verification.PROVISIONAL)
        statuses = {rule.verification for rule in self.rules_applied}
        # A character that was refused is not part of ``rules_applied``, so a
        # result made mostly of verified rows could otherwise still call itself
        # verified while a conflicting or unmapped character sits in the text.
        # Nothing produced is more trustworthy than the input that was rejected.
        if any(issue.kind in _REFUSED_KINDS for issue in self.issues):
            return Verification.CONFLICTING
        for status in order:
            if status in statuses:
                return status
        return Verification.PLACEHOLDER if statuses else ""

    def issues_by_kind(self) -> dict[str, tuple[TranslationIssue, ...]]:
        """Issues grouped by kind."""
        grouped: dict[str, list[TranslationIssue]] = {}
        for issue in self.issues:
            grouped.setdefault(issue.kind, []).append(issue)
        return {kind: tuple(items) for kind, items in grouped.items()}

    def describe(self) -> dict[str, Any]:
        """Machine-readable form."""
        return {
            "text": self.text,
            "braille": self.braille,
            "context": self.context.describe(),
            "is_complete": self.is_complete,
            "is_usable": self.is_usable,
            "max_verification": self.max_verification,
            "unmapped": list(self.unmapped),
            "rules_applied": [rule.describe() for rule in self.rules_applied],
            "issues": [issue.describe() for issue in self.issues],
        }


class BrailleTranslator:
    """Translates print text to Braille under an explicit context and policy.

    Example:
        >>> translator = BrailleTranslator(standard)        # doctest: +SKIP
        >>> result = translator.translate("abc")           # doctest: +SKIP
        >>> result.braille                                 # doctest: +SKIP
        '⠁⠃⠉'
    """

    def __init__(
        self,
        standard: Standard,
        *,
        policy: ContentPolicy | None = None,
        extra_rules: Sequence[TranslationRule] = (),
    ) -> None:
        self._standard = standard
        self._policy = policy or DEVELOPMENT_POLICY
        self._extra_rules = tuple(extra_rules)
        self._rules = self._build_rules()
        self._longest: int | None = None

    # ----------------------------------------------------------------- setup
    def _build_rules(self) -> dict[str, tuple[TranslationRule, ...]]:
        """Index every row by print symbol, ordered by lookup priority."""
        ordered: list[TranslationRule] = list(self._extra_rules)
        for table in self._standard.iter_tables():
            priority = _table_priority(table.name)
            for entry in table:
                if entry.symbol:
                    ordered.append(
                        TranslationRule(entry=entry, table=table.name, priority=priority)
                    )
        grouped: dict[str, list[TranslationRule]] = {}
        for rule in ordered:
            grouped.setdefault(rule.entry.symbol, []).append(rule)
        return {
            symbol: tuple(sorted(rules, key=lambda item: (item.priority, item.entry.entry_id)))
            for symbol, rules in grouped.items()
        }

    # ------------------------------------------------------------------ query
    @property
    def standard(self) -> Standard:
        """The dataset this translator reads."""
        return self._standard

    @property
    def policy(self) -> ContentPolicy:
        """The audience policy deciding which rows may be used."""
        return self._policy

    def rules_for(
        self, symbol: str, context: TranslationContext
    ) -> tuple[TranslationRule, ...]:
        """Rules that could apply to *symbol* in *context*, in priority order."""
        wanted = set(table_for_notation(context.notation))
        candidates = [
            rule
            for rule in self._rules.get(symbol, ())
            if rule.matches(context)
            and (rule.table in wanted or not context.notation.tables)
        ]
        if context.notation is NotationKind.TEXT and not context.consults_grade2:
            candidates = [rule for rule in candidates if rule.table != "grade2"]
        return tuple(candidates)

    def check_support(self, context: TranslationContext) -> tuple[TranslationIssue, ...]:
        """Report frames this dataset cannot serve, before any text is read.

        Asking first is better than discovering halfway through a sentence
        that the dataset has no computer-notation table at all.
        """
        issues: list[TranslationIssue] = []
        wanted = table_for_notation(context.notation)
        for table in wanted:
            if table in {"letters", "numbers", "punctuation", "indicators", "grade2"}:
                continue
            if not self._standard.has_table(table):
                issues.append(
                    TranslationIssue(
                        kind=TranslationIssueKind.UNSUPPORTED_NOTATION.value,
                        message=(
                            f"standard '{self._standard.id}' has no {table} table, so "
                            f"{context.notation.value} notation cannot be translated"
                        ),
                        verification=self._standard.metadata.verification,
                    )
                )
        if self._standard.is_sample:
            issues.append(
                TranslationIssue(
                    kind=TranslationIssueKind.UNVERIFIED_RULE.value,
                    message=(
                        f"standard '{self._standard.id}' is a sample dataset standing in for a "
                        "standard the project does not hold"
                    ),
                    verification=self._standard.metadata.verification,
                )
            )
        return tuple(issues)

    # -------------------------------------------------------------- translate
    def translate(
        self,
        text: str,
        context: TranslationContext | None = None,
    ) -> TranslationResult:
        """Translate *text*, reporting every gap instead of guessing.

        Args:
            text: Print text.
            context: Reading frame; defaults to Grade 1 literary text.

        Returns:
            A :class:`TranslationResult`.  ``is_complete`` is ``False`` when
            anything was missing, ambiguous, conflicting or unverified.
        """
        active = context or TranslationContext()
        if not text:
            return TranslationResult(
                text=text,
                context=active,
                issues=(
                    TranslationIssue(
                        kind=TranslationIssueKind.EMPTY_INPUT.value,
                        message="nothing to translate",
                    ),
                ),
            )

        issues: list[TranslationIssue] = list(self.check_support(active))
        cells: list[tuple[int, ...]] = []
        applied: list[TranslationRule] = []
        unmapped: list[str] = []

        position = 0
        length = len(text)
        while position < length:
            char = text[position]
            if char.isspace():
                if active.preserve_spaces:
                    cells.append(())
                position += 1
                continue

            # Longest match wins.  A Grade 2 groupsign like "ch" occupies one
            # cell where Grade 1 spends two, so the string has to be examined
            # for a multi-character rule *before* falling back to a single
            # character; matching greedily left to right is what makes "ch"
            # contract while leaving a lone "c" spelled out.  Grade 1 has no
            # multi-character rules in scope at all, so this costs it nothing
            # and guarantees an uncontracted cell for every letter.
            match = self._longest_match(text, position, active)
            if match is None:
                issues.append(
                    TranslationIssue(
                        kind=TranslationIssueKind.UNKNOWN_SYMBOL.value,
                        message=f"no rule for {char!r} in {active.notation.value} notation",
                        symbol=char,
                        position=position,
                    )
                )
                unmapped.append(char)
                position += 1
                continue

            token, rules = match
            consumed = len(token)

            conflicting = {rule.entry.dots for rule in rules if rule.entry.dots}
            if len(conflicting) > 1:
                issues.append(
                    TranslationIssue(
                        kind=TranslationIssueKind.CONFLICTING_RULE.value,
                        message=(
                            f"{len(conflicting)} different mappings are recorded for "
                            f"{token!r}; none was chosen automatically"
                        ),
                        symbol=token,
                        position=position,
                        entry_ids=tuple(rule.entry.entry_id for rule in rules),
                    )
                )
                # A conflict is reported, not guessed, but the token still has
                # to be consumed: stopping on it without moving the cursor
                # would re-match the same character forever.
                unmapped.append(char)
                position += consumed
                continue

            usable = [rule for rule in rules if self._policy.allows(rule.entry)]
            if not usable:
                statuses = sorted({rule.verification for rule in rules})
                kind = (
                    TranslationIssueKind.BLOCKED_RULE
                    if all(rule.entry.is_blocked for rule in rules)
                    else TranslationIssueKind.UNVERIFIED_RULE
                )
                issues.append(
                    TranslationIssue(
                        kind=kind.value,
                        message=(
                            f"{token!r} is recorded as {', '.join(statuses)} and is not "
                            f"available under the '{self._policy.name}' policy"
                        ),
                        symbol=token,
                        position=position,
                        verification=",".join(statuses),
                        entry_ids=tuple(rule.entry.entry_id for rule in rules),
                    )
                )
                unmapped.append(char)
                position += consumed
                continue

            chosen = usable[0]
            if len(usable) > 1:
                issues.append(
                    TranslationIssue(
                        kind=TranslationIssueKind.AMBIGUOUS_SYMBOL.value,
                        message=(
                            f"{token!r} is defined in {len(usable)} tables; "
                            f"using '{chosen.table}'"
                        ),
                        symbol=token,
                        position=position,
                        entry_ids=tuple(rule.entry.entry_id for rule in usable),
                    )
                )
            cells.extend(chosen.entry.cells)
            applied.append(chosen)
            position += consumed

        braille = "".join(_cell_unicode(cell) for cell in cells)
        return TranslationResult(
            text=text,
            braille=braille,
            cells=tuple(cells),
            context=active,
            rules_applied=tuple(applied),
            issues=tuple(issues),
            unmapped=tuple(dict.fromkeys(unmapped)),
        )

    def _longest_match(
        self, text: str, position: int, context: TranslationContext
    ) -> tuple[str, tuple[TranslationRule, ...]] | None:
        """The longest rule in scope at *position*, or ``None`` if there is none.

        Only rules whose whole print symbol is present at *position* are tried,
        longest first, and each candidate must also satisfy its own conditions
        against the surrounding text, so a groupsign that may not stand at a
        word start is skipped in favour of the letters underneath it.
        """
        remainder = text[position:]
        for size in range(min(self.longest_symbol, len(remainder)), 0, -1):
            token = remainder[:size]
            rules = self.rules_for(token, context)
            if rules and rules[0].matches(remainder):
                return token, rules
        return None

    @property
    def longest_symbol(self) -> int:
        """The length of the longest print symbol any indexed rule can match.

        Matching is bounded by this so that a table of two-letter wordsigns
        does not make every position in a sentence try every length in turn.
        """
        if self._longest is None:
            self._longest = max((len(symbol) for symbol in self._rules), default=1)
        return self._longest

    def describe(self) -> dict[str, Any]:
        """Machine-readable summary of this translator."""
        return {
            "standard": self._standard.id,
            "dataset_version": self._standard.dataset_version,
            "policy": self._policy.describe(),
            "symbols_indexed": len(self._rules),
            "longest_symbol": self.longest_symbol,
            "extra_rules": len(self._extra_rules),
        }


#: Core tables win ties, so a punctuation sign is not shadowed by a maths sign
#: that happens to use the same print character.
_TABLE_PRIORITY: Final[dict[str, int]] = {
    "letters": 10,
    "indicators": 20,
    "numbers": 30,
    "punctuation": 40,
    "grade2": 50,
    "science": 60,
    "math": 70,
    "computer": 80,
}


def _table_priority(name: str) -> int:
    return _TABLE_PRIORITY.get(name, 90)


def _cell_unicode(cell: tuple[int, ...]) -> str:
    from app.braille.cell import BrailleCell

    if not cell:
        return " "
    return BrailleCell(cell).unicode
