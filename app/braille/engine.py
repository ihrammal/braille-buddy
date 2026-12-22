"""The translation engine: print text <-> Braille.

This is the only place where print characters and Braille cells are related.
It is driven entirely by a :class:`~app.standards.models.Standard`, so the same
code serves UEB, Arabic Braille 2002 and any future dataset.

Two levels are supported by the same rule format:

``grade1``
    One cell per character, plus indicators for capitals and numbers.
``grade2``
    A longest-match contraction engine with explicit, data-declared context
    conditions.  Conditions are evaluated against the word currently being
    translated, which is what makes Grade 2 genuinely context dependent rather
    than a flat list of abbreviations.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Final, Iterable, Iterator, Sequence

from app.braille.cell import BrailleCell
from app.standards.models import (
    ContractionCondition,
    ContractionType,
    Standard,
    SymbolEntry,
    Verification,
)
from app.standards.policy import DEVELOPMENT_POLICY, ContentPolicy
from app.utils.errors import BrailleBuddyError
from app.utils.logging_setup import get_logger
from app.utils.text import strip_diacritics

__all__ = ["BrailleEngine", "ConversionResult", "DecodedText"]

_LOG = get_logger("braille.engine")

#: Indicator names an engine looks up in the ``indicators`` table.
INDICATOR_CAPITAL: Final = "capital"
INDICATOR_CAPITAL_WORD: Final = "capital_word"
INDICATOR_NUMBER: Final = "number"
INDICATOR_LETTER: Final = "letter"
INDICATOR_GROUP: Final = "group"

#: Text produced for a character the active standard does not define.
#:
#: U+28FF, all eight dots.  The earlier choice of U+283F (all six dots) was
#: wrong: that cell is not free space, it is the UEB Grade 2 wordsign for "for"
#: and the Arabic lam-alef in the bundled tables, so an unmapped character
#: decoded straight back to "for".  Neither UEB nor Arabic Braille uses
#: eight-dot patterns, so a full eight-dot cell is unambiguous, and decoding it
#: reports the cell as unresolved instead of inventing a character.
UNMAPPED_CELL: Final = "⣿"


@dataclass(frozen=True, slots=True)
class ConversionResult:
    """Output of a print-to-Braille conversion.

    Attributes:
        braille: The Braille Patterns string.
        cells: One dot tuple per emitted cell, in order.
        issues: Human-readable descriptions of characters the standard does not
            define.  Present so the UI can warn instead of silently dropping.
    """

    braille: str
    cells: tuple[tuple[int, ...], ...] = ()
    issues: tuple[str, ...] = ()

    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.braille

    @property
    def is_complete(self) -> bool:
        """Whether every character was mapped.

        A property, not a method: as a no-argument method it was always truthy
        at a call site like ``if result.is_complete:``, which silently hid
        unmapped characters.
        """
        return not self.issues


@dataclass(frozen=True, slots=True)
class DecodedText:
    """Output of a Braille-to-print conversion."""

    text: str
    cells: tuple[tuple[int, ...], ...] = field(default_factory=tuple)
    unresolved: tuple[tuple[int, ...], ...] = field(default_factory=tuple)

    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.text


class BrailleEngine:
    """Translate between print text and Braille for one standard.

    The engine is a *teaching* surface, not a data dump: it indexes only the
    rows the active :class:`~app.standards.policy.ContentPolicy` allows.  A
    placeholder row carries cells, because a stand-in has to render as
    something, but indexing it here would hand that stand-in to a learner as
    though it were a real mapping.  Blocked rows therefore produce the same
    "no mapping" issue as a character that is absent altogether, which is the
    honest outcome: the project does not know this one.

    Args:
        standard: The loaded dataset.
        allow_extended: Accept dots 7 and 8 in user input.
        policy: Which rows may be used.  Defaults to
            :data:`~app.standards.policy.DEVELOPMENT_POLICY`, so an unverified
            row is usable in the learning app but a placeholder never is.  Pass
            :data:`~app.standards.policy.OFFICIAL_POLICY` to restrict the engine
            to verified, fully cited rows.
    """

    def __init__(
        self,
        standard: Standard,
        *,
        allow_extended: bool = False,
        policy: ContentPolicy | None = None,
    ) -> None:
        self._standard = standard
        self._allow_extended = allow_extended
        self._policy = policy or DEVELOPMENT_POLICY
        self._char_map: dict[str, SymbolEntry] = {}
        self._indicator_map: dict[str, SymbolEntry] = {}
        self._number_map: dict[str, SymbolEntry] = {}
        self._dot_map: dict[tuple[int, ...], SymbolEntry] = {}
        self._formula_map: dict[str, SymbolEntry] = {}
        self._multi_cell_symbols: list[SymbolEntry] = []
        self._contractions: tuple[SymbolEntry, ...] = ()
        self._contraction_index: dict[tuple[str, str], SymbolEntry] = {}
        self._build()

    # ------------------------------------------------------------------ setup
    def _allowed(self, entry: SymbolEntry) -> bool:
        """Whether *entry* may be indexed by this engine."""
        return self._policy.allows(entry)

    def _build(self) -> None:
        for name in ("letters", "punctuation"):
            if self._standard.has_table(name):
                for entry in self._standard.table(name):
                    if entry.symbol and self._allowed(entry) and entry.symbol not in self._char_map:
                        self._char_map[entry.symbol] = entry
        # Math and science symbols are looked up by print character just like
        # letters are, so a lesson can write "12.5 %" or "CO2" directly.  They
        # are indexed after the core tables so that a collision between, say, a
        # punctuation sign and a maths sign resolves to the core meaning.
        for table in self._standard.iter_tables():
            if table.name in {"letters", "punctuation", "numbers", "indicators", "grade2"}:
                continue
            for entry in table:
                if entry.symbol and self._allowed(entry) and entry.symbol not in self._char_map:
                    self._char_map[entry.symbol] = entry
        if self._standard.has_table("numbers"):
            for entry in self._standard.table("numbers"):
                if entry.symbol and self._allowed(entry):
                    self._number_map.setdefault(entry.symbol, entry)
        if self._standard.has_table("indicators"):
            for entry in self._standard.table("indicators"):
                if not self._allowed(entry):
                    continue
                key = (entry.symbol or entry.name).strip().casefold()
                if key:
                    self._indicator_map[key] = entry
        if self._standard.has_table("grade2"):
            entries = [
                entry
                for entry in self._standard.table("grade2")
                if entry.is_contraction and self._allowed(entry)
            ]
            self._contractions = tuple(
                sorted(entries, key=lambda e: (-len(e.symbol), e.contraction_type, e.symbol))
            )
            for entry in self._contractions:
                self._contraction_index.setdefault((entry.symbol, entry.condition), entry)
        for entry in self._standard.iter_entries():
            if len(entry.cells) == 1 and self._allowed(entry):
                self._dot_map.setdefault(entry.cells[0], entry)
        if self._standard.has_table("science"):
            for entry in self._standard.table("science"):
                if self._allowed(entry) and len(entry.symbol) > 1 and any(ch in "₀₁₂₃₄₅₆₇₈₉" for ch in entry.symbol):
                    self._formula_map[entry.symbol] = entry
        self._multi_cell_symbols = sorted(
            (entry for symbol, entry in self._char_map.items()
             if len(symbol) == 1 and len(entry.cells) > 1 and not (symbol.isascii() and symbol.isalpha())),
            key=lambda entry: -len(entry.cells),
        )

    @property
    def standard(self) -> Standard:
        """The dataset this engine translates with."""
        return self._standard

    @property
    def standard_id(self) -> str:
        """Convenience accessor for :attr:`standard`'s id."""
        return self._standard.id

    @property
    def supports_grade2(self) -> bool:
        """Whether a contraction table is present."""
        return bool(self._contractions)

    # ------------------------------------------------------------------ lookup
    def entry_for_char(self, char: str) -> SymbolEntry | None:
        """Return the entry for one print character."""
        return self._char_map.get(char)

    def entry_for_dots(self, dots: Sequence[int]) -> SymbolEntry | None:
        """Return the entry whose cell matches *dots*."""
        return self._dot_map.get(tuple(dots))

    def usable_entry_for(self, symbol: str, *, table: str | None = None) -> SymbolEntry | None:
        """Return the policy-allowed entry for *symbol*, or ``None``.

        Callers must not reach past the policy to ``standard.find()``, because
        that returns rows the policy has deliberately refused - a placeholder or
        a conflicting mapping would then be displayed as though it were a fact
        about the standard.  This resolves the same row ``standard.find``
        would, and returns it only if the policy allows it.
        """
        entry = self._standard.find(symbol, table=table)
        if entry is not None and self._policy.allows(entry):
            return entry
        return self.entry_for_char(symbol)

    def indicator(self, name: str) -> SymbolEntry | None:
        """Return an indicator entry such as ``"capital"`` or ``"number"``."""
        return self._indicator_map.get(name.casefold())

    def _indicator_cells(self, name: str) -> list[tuple[int, ...]]:
        """Return the cells of an indicator, one list entry per cell.

        An indicator is not always a single cell: the UEB capital word
        indicator is two dot 6 cells.  Appending its flattened ``dots`` instead
        produced one invalid cell (U+2840, an eight-dot pattern), so every
        multi-cell indicator must be emitted cell by cell.
        """
        entry = self.indicator(name)
        if entry is None:
            return []
        return list(entry.cells)

    def contractions(self) -> tuple[SymbolEntry, ...]:
        """All Grade 2 contraction entries, longest first."""
        return self._contractions

    def cells_for(self, text: str, *, level: str = "grade1") -> tuple[tuple[int, ...], ...]:
        """Return the cells for *text* without building a string."""
        return self.convert(text, level=level).cells

    def braille_for(self, text: str, *, level: str = "grade1") -> str:
        """Return the Braille Patterns string for *text*."""
        return self.convert(text, level=level).braille

    # ------------------------------------------------------- print -> Braille
    def convert(self, text: str, *, level: str = "grade1") -> ConversionResult:
        """Convert print text to Braille.

        Args:
            text: The print text to convert.
            level: ``"grade1"`` for uncontracted output, ``"grade2"`` to apply
                the contraction table.

        Returns:
            A :class:`ConversionResult`.  Characters the standard does not
            define are reported in ``issues`` and rendered as a placeholder cell
            so the learner can see something is missing.
        """
        if not text:
            return ConversionResult(braille="", cells=(), issues=())
        if self._standard.id == "ueb" and "√" in text and text != "√":
            if any(re.match(r"√[.,]?\d+(?:[.,]\d+)*", text[pos:]) is None
                   for pos, char in enumerate(text) if char == "√"):
                return ConversionResult(braille=UNMAPPED_CELL, cells=(_unmapped_cell(),), issues=("unsupported radical expression",))
        radical = re.fullmatch(r"√([.,]?\d+(?:[.,]\d+)*)", text)
        if radical and self._standard.id == "ueb":
            opening = self.usable_entry_for("√", table="math")
            closing = self.indicator("radical_end")
            grade1 = self.indicator("grade1_symbol")
            if opening is None or closing is None or grade1 is None:
                return ConversionResult(braille=UNMAPPED_CELL, cells=(_unmapped_cell(),), issues=("radical indicators",))
            number = self.convert(radical.group(1))
            cells = (*grade1.cells, *opening.cells, *number.cells, *closing.cells)
            return ConversionResult(braille=_cells_to_text(cells), cells=cells, issues=number.issues)
        use_grade2 = level == "grade2" and self.supports_grade2
        cells: list[tuple[int, ...]] = []
        issues: list[str] = []
        numeric_tail = False
        for token in _tokenise(text):
            if token.isspace():
                cells.append(())
                numeric_tail = False
                continue
            if token.startswith("√") and len(token) > 1 and self._standard.id == "ueb":
                result = self.convert(token, level=level)
                cells.extend(result.cells)
                issues.extend(result.issues)
                numeric_tail = False
                continue
            if _NUMBER_RUN.fullmatch(token):
                self._emit_number_token(token, cells, issues)
                numeric_tail = True
                continue
            if numeric_tail:
                self._emit_word_grade1(token, cells, issues, following_number=True)
                numeric_tail = all(char in ".," for char in token)
            elif use_grade2:
                self._emit_word_grade2(token, cells, issues)
            else:
                self._emit_word_grade1(token, cells, issues)
        return ConversionResult(
            braille=_cells_to_text(cells),
            cells=tuple(cells),
            issues=tuple(issues),
        )

    def convert_characters(self, text: str, *, level: str = "grade1") -> tuple[tuple[int, ...], ...]:
        """Cell-per-character conversion, ignoring indicators.

        This is the representation used by the *Write* exercise type, where the
        learner types the bare cells for a word rather than the full
        indicator-prefixed form.
        """
        cells: list[tuple[int, ...]] = []
        issues: list[str] = []
        for char in text:
            if char.isspace():
                cells.append(())
                continue
            entry = self.entry_for_char(char.lower()) if char.isupper() else self.entry_for_char(char)
            if entry is None:
                entry = self.entry_for_char(_safe_lower(char))
            if entry is None:
                # Digits are stored as the letters a-j plus a number indicator,
                # so there is no entry keyed by the printed digit itself.  The
                # bare cells are still the right target for a *write* exercise,
                # which asks for the digits without the indicator.
                entry = self._number_map.get(char)
            if entry is None:
                issues.append(char)
                cells.append(_unmapped_cell())
            else:
                cells.extend(entry.cells)
        if issues:
            _LOG.debug("convert_characters could not map: %s", "".join(issues))
        return tuple(cells)

    def _emit_number_token(self, token: str, cells: list[tuple[int, ...]], issues: list[str]) -> None:
        indicator = self.indicator(INDICATOR_NUMBER)
        if indicator is not None and indicator.dots:
            cells.append(indicator.dots)
        for char in token:
            if char.isdigit():
                entry = self._number_map.get(char)
            else:
                # A decimal or thousands separator keeps the number indicator
                # in force but is written with its own cell.
                entry = self.entry_for_char(char)
            if entry is None:
                issues.append(char)
                cells.append(_unmapped_cell())
            else:
                cells.extend(entry.cells)

    def _emit_word_grade1(self, word: str, cells: list[tuple[int, ...]], issues: list[str], *, following_number: bool = False) -> None:
        """Translate one word one cell per character, adding indicators."""
        formula = self._formula_map.get(word)
        if formula is not None:
            cells.extend(formula.cells)
            return
        if self._emit_scripted_word(word, cells, issues):
            return
        word_all_caps = _is_word_all_caps(word)
        if word_all_caps:
            cells.extend(self._indicator_cells(INDICATOR_CAPITAL_WORD))
        capital_indicator = self.indicator(INDICATOR_CAPITAL)
        for char in word:
            if following_number and char in "abcdefghij":
                cells.extend(self._indicator_cells(INDICATOR_LETTER))
            following_number = following_number and char in ".,"
            entry = self.entry_for_char(char.lower()) if char.isupper() else self.entry_for_char(char)
            if entry is None:
                entry = self.entry_for_char(_safe_lower(char))
                if entry is None:
                    issues.append(char)
                    cells.append(_unmapped_cell())
                    continue
            is_capital = char.isupper() and not word_all_caps
            if is_capital and capital_indicator is not None and capital_indicator.dots:
                cells.append(capital_indicator.dots)
            # A multi-cell symbol such as the square-root sign occupies more
            # than one cell, so the cell list is appended rather than the
            # flattened compatibility field.
            cells.extend(entry.cells)

    def _emit_scripted_word(self, word: str, cells: list[tuple[int, ...]], issues: list[str]) -> bool:
        """Keep a multi-digit script as one numeric item; never contract chemistry."""
        if not any(char in "₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹" for char in word):
            return False
        chemical = re.fullmatch(r"(?:[A-Z][a-z]?[₀-₉]*)+", word) is not None
        for chunk in re.findall(r"[₀-₉]+|[⁰¹²³⁴⁵⁶⁷⁸⁹]+|[^₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹]+", word):
            if chunk[0] in "₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹":
                prefix = None
                for char in chunk:
                    entry = self.entry_for_char(char)
                    if entry is None:
                        issues.append(char)
                        cells.append(_unmapped_cell())
                    elif prefix is None or entry.cells[:-1] != prefix:
                        cells.extend(entry.cells)
                        prefix = entry.cells[:-1]
                    else:
                        cells.append(entry.cells[-1])
            elif chemical:
                for char in chunk:
                    self._emit_word_grade1(char, cells, issues)
            else:
                self._emit_word_grade1(chunk, cells, issues)
        return True

    def _emit_word_grade2(self, word: str, cells: list[tuple[int, ...]], issues: list[str]) -> None:
        """Translate one word, applying the contraction table left to right.

        Matching is case-insensitive because contractions are defined in lower
        case; capitals are re-introduced as indicators so that ``The`` contracts
        to the *the* wordsign behind a capitalization indicator.
        """
        formula = self._formula_map.get(word)
        if formula is not None:
            cells.extend(formula.cells)
            return
        if self._emit_scripted_word(word, cells, issues):
            return
        lowered = word.lower()
        length = len(lowered)
        all_caps = _is_word_all_caps(word)
        capital_indicator = self.indicator(INDICATOR_CAPITAL)
        if all_caps:
            cells.extend(self._indicator_cells(INDICATOR_CAPITAL_WORD))
        pos = 0
        while pos < length:
            needs_capital = word[pos].isupper() and not all_caps
            rule = self._match_contraction(lowered, pos, length)
            if rule is None:
                if needs_capital and capital_indicator is not None and capital_indicator.dots:
                    cells.append(capital_indicator.dots)
                entry = self.entry_for_char(lowered[pos]) or self.entry_for_char(word[pos])
                if entry is None:
                    issues.append(word[pos])
                    cells.append(_unmapped_cell())
                else:
                    cells.extend(entry.cells)
                pos += 1
                continue
            end, entry = rule
            if needs_capital and capital_indicator is not None and capital_indicator.dots:
                cells.append(capital_indicator.dots)
            if entry.group_indicator:
                group = self.indicator(INDICATOR_GROUP)
                if group is not None and group.dots:
                    cells.append(group.dots)
            if entry.join_previous and cells and cells[-1]:
                cells[-1] = tuple(sorted(set(cells[-1]) | set(entry.dots)))
            else:
                cells.append(entry.dots)
            if entry.join_next:
                cells.append(entry.dots)
            pos = end


    def _match_contraction(self, word: str, pos: int, length: int) -> tuple[int, SymbolEntry] | None:
        """Find the longest contraction applicable at *pos*.

        Ties are broken by the order of :attr:`_contractions`, which the loader
        already sorted deterministically, so output is reproducible.
        """
        for entry in self._contractions:
            symbol = entry.symbol
            if not symbol:
                continue
            if not word.startswith(symbol, pos):
                continue
            end = pos + len(symbol)
            if not _condition_holds(entry.condition, word, pos, end, length):
                continue
            return end, entry
        return None

    # ------------------------------------------------------- Braille -> print
    def decode(self, braille: str | Iterable[Sequence[int]], *, level: str = "grade1") -> DecodedText:
        """Convert Braille cells back into print text.

        Indicator handling is explicit: the capital, number and letter
        indicators are consumed and applied to the following cell(s).
        """
        cells = _coerce_cells(braille)
        if not cells:
            return DecodedText(text="", cells=())
        capital_dots = _indicator_dots(self, INDICATOR_CAPITAL)
        word_caps_cells = self._indicator_cells(INDICATOR_CAPITAL_WORD)
        number_dots = _indicator_dots(self, INDICATOR_NUMBER)
        letter_dots = _indicator_dots(self, INDICATOR_LETTER)
        group_dots = _indicator_dots(self, INDICATOR_GROUP)
        contraction_dots = {entry.dots: entry for entry in self._contractions}
        number_entries = {entry.dots: entry.symbol for entry in self._number_map.values()}
        special = _special_dots(capital_dots, number_dots, letter_dots, group_dots)

        def is_word_caps_at(position: int) -> bool:
            """``True`` when a capital word indicator starts at *position*."""
            return bool(word_caps_cells) and cells[position : position + len(word_caps_cells)] == word_caps_cells

        out: list[str] = []
        unresolved: list[tuple[int, ...]] = []
        in_number = False
        script_digits: str | None = None
        next_is_capital = False
        next_is_letter = False
        index = 0
        while index < len(cells):
            dots = cells[index]
            if self._standard.id == "ueb":
                opening = self.usable_entry_for("√", table="math")
                closing = self.indicator("radical_end")
                grade1 = self.indicator("grade1_symbol")
                if opening is not None and closing is not None and grade1 is not None:
                    prefix = (*grade1.cells, *opening.cells)
                    start = index + len(prefix)
                    if tuple(cells[index:start]) == prefix:
                        end = next((pos for pos in range(start, len(cells))
                                    if tuple(cells[pos:pos + len(closing.cells)]) == closing.cells), None)
                        if end is not None:
                            inner = self.decode(cells[start:end], level="grade1")
                            out.append("√" + inner.text)
                            unresolved.extend(inner.unresolved)
                            index = end + len(closing.cells)
                            in_number = next_is_capital = next_is_letter = False
                            continue
            matched = next((entry for entry in self._multi_cell_symbols
                            if tuple(cells[index:index + len(entry.cells)]) == entry.cells), None)
            if matched is not None:
                out.append(matched.symbol)
                index += len(matched.cells)
                script_digits = ("₀₁₂₃₄₅₆₇₈₉" if matched.symbol in "₀₁₂₃₄₅₆₇₈₉"
                                 else "⁰¹²³⁴⁵⁶⁷⁸⁹" if matched.symbol in "⁰¹²³⁴⁵⁶⁷⁸⁹" else None)
                in_number = script_digits is not None
                next_is_capital = next_is_letter = False
                continue
            if not dots:
                out.append(" ")
                in_number = False
                next_is_capital = next_is_letter = False
                index += 1
                continue
            if dots == number_dots and number_dots:
                in_number = True
                script_digits = None
                next_is_capital = next_is_letter = False
                index += 1
                continue
            if dots == letter_dots and letter_dots:
                next_is_letter = True
                in_number = False
                index += 1
                continue
            if dots == group_dots and group_dots:
                index += 1
                continue
            if is_word_caps_at(index):
                in_number = False
                start = index + len(word_caps_cells)
                end = start
                while end < len(cells) and cells[end] and cells[end] not in special and not is_word_caps_at(end):
                    end += 1
                word_chars: list[str] = []
                for cell in cells[start:end]:
                    entry = self.entry_for_dots(cell)
                    if entry is None:
                        unresolved.append(cell)
                        word_chars.append(BrailleCell(cell, allow_extended=True).display)
                    else:
                        word_chars.append(entry.symbol.upper())
                out.append("".join(word_chars))
                index = end
                continue
            if dots == capital_dots and capital_dots:
                next_is_capital = True
                in_number = False
                index += 1
                continue
            if in_number and dots in number_entries:
                digit = number_entries[dots]
                out.append(script_digits[int(digit)] if script_digits and digit in "0123456789" else digit)
                index += 1
                continue
            if level == "grade2" and dots in contraction_dots:
                entry = contraction_dots[dots]
                out.append(entry.symbol)
                index += 1
                continue
            entry = self.entry_for_dots(dots)
            if entry is None:
                unresolved.append(dots)
                out.append(BrailleCell(dots, allow_extended=True).display)
            else:
                symbol = entry.symbol
                if next_is_capital and symbol:
                    symbol = symbol[:1].upper() + symbol[1:]
                out.append(symbol)
            next_is_capital = next_is_letter = False
            in_number = in_number and entry is not None and entry.symbol in {".", ","}
            index += 1
        return DecodedText(
            text="".join(out).strip() if not out else "".join(out),
            cells=tuple(cells),
            unresolved=tuple(unresolved),
        )

    def decode_text(self, braille: str | Iterable[Sequence[int]], *, level: str = "grade1") -> str:
        """Convenience wrapper returning only the print string."""
        return self.decode(braille, level=level).text

    # ------------------------------------------------------------- comparison
    def cells_equal(self, produced: Sequence[Sequence[int]], expected: Sequence[Sequence[int]]) -> bool:
        """Compare two cell sequences ignoring blank cells and dot order."""
        left = [tuple(sorted(c)) for c in produced if c]
        right = [tuple(sorted(c)) for c in expected if c]
        return left == right

    def diff_cells(
        self, produced: Sequence[Sequence[int]], expected: Sequence[Sequence[int]]
    ) -> Iterator[tuple[int, tuple[int, ...], tuple[int, ...]]]:
        """Yield ``(index, produced, expected)`` for every mismatching cell."""
        for index, (got, want) in enumerate(zip(produced, expected), start=1):
            if tuple(sorted(got)) != tuple(sorted(want)):
                yield index, tuple(got), tuple(want)

    # ------------------------------------------------------------- authoring
    def usable_entries(self, category: str | None = None) -> tuple[SymbolEntry, ...]:
        """Entries available for exercises, optionally from one table only."""
        tables = (self._standard.table(category),) if category else tuple(self._standard.iter_tables())
        return tuple(entry for table in tables for entry in table
                       if entry.is_usable and (table.name != "grade2" or entry.is_contraction)
                       and not entry.entry_id.startswith("arabic-chemical-elements-review-"))

    def entry_pool(self, *, level: str = "grade1", category: str | None = None) -> tuple[SymbolEntry, ...]:
        """Entries usable for exercises at *level*.

        Grade 2 prefers contractions when the dataset provides them, so that a
        Grade 2 lesson never silently falls back to Grade 1 content.
        """
        if level == "grade2" and category is None and self._contractions:
            return tuple(entry for entry in self._contractions if entry.is_usable)
        return tuple(entry for entry in self.usable_entries(category) if entry.is_usable and entry.dots)

    def provisional_entries(self) -> tuple[SymbolEntry, ...]:
        """Entries whose mapping is not authoritative yet."""
        return tuple(
            entry for entry in self._standard.iter_entries() if entry.verification != Verification.VERIFIED
        )

    def describe_symbol(self, symbol: str, *, table: str | None = None) -> str:
        """A speech-friendly description of a print symbol."""
        entry = self._standard.find(symbol, table=table) or self.entry_for_char(symbol)
        if entry is None:
            return symbol
        parts = [entry.symbol]
        if entry.name:
            parts.append(entry.name)
        parts.append(f"dots {entry.speech_pattern}")
        return ", ".join(parts)


# --------------------------------------------------------------------- helpers
#: A numeric run is a group of digits, optionally joined by a decimal or
#: thousands separator (``3.5``, ``1,000``).  A separator only counts when it
#: sits between digits, so ``No.5`` tokenises as the word ``No.`` then ``5``.
_NUMBER_RUN: Final[re.Pattern[str]] = re.compile(r"[.,]?\d+(?:[.,]\d+)*")

#: One token: a numeric run, a run of whitespace, or a run of anything else.
_TOKEN: Final[re.Pattern[str]] = re.compile(r"(√[.,]?\d+(?:[.,]\d+)*|[.,]?\d+(?:[.,]\d+)*|\s+|[^\s\d]+)")


def _tokenise(text: str) -> Iterator[str]:
    """Split *text* into numbers, whitespace and words.

    Numbers must be their own token because they are written with the number
    indicator followed by the letters a-j.  Splitting only on whitespace meant
    ``"12.5"`` was treated as a word, and every digit in it then failed to
    resolve because the standard stores the digits as letters, not as entries
    keyed by the printed digit.
    """
    for match in _TOKEN.finditer(text):
        yield match.group()


def _cells_to_text(cells: Sequence[Sequence[int]]) -> str:
    out: list[str] = []
    for cell in cells:
        if not cell:
            out.append(" ")
        else:
            out.append(BrailleCell(cell, allow_extended=True).unicode)
    return "".join(out).rstrip(" ")


def _coerce_cells(value: str | Iterable[Sequence[int]]) -> list[tuple[int, ...]]:
    if isinstance(value, str):
        from app.braille.patterns import is_braille_char

        out: list[tuple[int, ...]] = []
        for char in value:
            if char.isspace():
                out.append(())
            elif is_braille_char(char):
                # Extended so the eight-dot unmapped placeholder survives a
                # string round trip; six-dot standards never use dots 7-8.
                out.append(BrailleCell.from_unicode(char, allow_extended=True).dots)
        return out
    return [tuple(cell) for cell in value]


def _indicator_dots(engine: BrailleEngine, name: str) -> tuple[int, ...]:
    entry = engine.indicator(name)
    return entry.dots if entry is not None else ()


def _special_dots(*values: tuple[int, ...]) -> set[tuple[int, ...]]:
    return {value for value in values if value}


def _unmapped_cell() -> tuple[int, ...]:
    # The placeholder is an eight-dot cell, so extended dots must be allowed
    # here; six-dot standards never assign it.
    return tuple(BrailleCell.from_unicode(UNMAPPED_CELL, allow_extended=True).dots)


def _safe_lower(char: str) -> str:
    return strip_diacritics(unicodedata.normalize("NFC", char)).lower() or char.lower()


def _is_word_all_caps(word: str) -> bool:
    """Whether *word* needs the capital word indicator (dots 6-6).

    A single capitalised letter takes the ordinary capital indicator (dot 6);
    the doubled form is only for words of two or more letters.  Without the
    length test, ``"A"`` was written as ``\u2820\u2820\u2801``.
    """
    letters = [c for c in word if c.isalpha()]
    return len(letters) >= 2 and all(c.isupper() for c in letters)


def _condition_holds(condition: str, word: str, start: int, end: int, length: int) -> bool:
    """Evaluate a data-declared contraction condition.

    New conditions are added here once; datasets never need code changes.
    """
    at_start = start == 0
    at_end = end == length
    if condition == ContractionCondition.ANY:
        return True
    if condition == ContractionCondition.STANDALONE_WORD:
        return at_start and at_end
    if condition == ContractionCondition.WORD_START:
        return at_start
    if condition == ContractionCondition.WORD_END:
        return at_end
    if condition == ContractionCondition.NOT_WORD_START:
        return not at_start
    if condition == ContractionCondition.NOT_WORD_END:
        return not at_end
    return True


def engine_for(standard: Standard, *, allow_extended: bool = False) -> BrailleEngine:
    """Return an engine bound to *standard*.

    Engines are deliberately **not** memoised.  :class:`Standard` is a frozen
    dataclass but holds a ``dict`` of tables, so it is unhashable and cannot be
    an ``lru_cache`` key, and a stale cache would survive a dataset reload
    (``StandardRegistry.invalidate``).  Building an engine is a few hundred
    dictionary inserts, which is not worth the correctness risk.
    """
    if allow_extended:
        return BrailleEngine(standard, allow_extended=True)
    return BrailleEngine(standard)


def raise_conversion_error(engine: BrailleEngine, text: str) -> None:  # pragma: no cover
    """Raise when a conversion could not map part of *text*."""
    result = engine.convert(text)
    if result.issues:
        raise BrailleBuddyError(
            "Unmapped characters",
            message_key="error.unmappedCharacters",
            detail="".join(result.issues),
        )
