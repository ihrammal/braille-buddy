"""Data-driven Braille standards.

The public surface is intentionally small:

>>> from app.standards import get_registry, SymbolEntry
>>> standard = get_registry().standard_for("en")
>>> standard.table("letters").by_symbol()["b"].dot_numbers
(1, 2)

Phase 2 adds the pieces that make a mapping auditable rather than merely
present:

* :class:`SourceRecord` - an identified, checkable citation.
* :mod:`app.standards.validation` - structural and evidence checks, plus
  conflict detection.
* :mod:`app.standards.policy` - which rows a given audience may receive.
* :mod:`app.standards.translation` - context-aware translation interfaces.
* :mod:`app.standards.notation` - maths, science and computer notation frames.
"""

from __future__ import annotations

from .loader import (
    StandardLoader,
    load_dataset_metadata,
    load_standard,
    load_standard_meta,
)
from .models import (
    CATEGORIES,
    LEVELS,
    REQUIRED_SOURCE_FIELDS,
    SOURCE_FIELDS,
    TABLE_NAMES,
    ContractionCondition,
    ContractionType,
    Severity,
    SourceRecord,
    Standard,
    StandardMetadata,
    StandardTable,
    SymbolEntry,
    Verification,
)
from .notation import NOTATION_PROFILES, NotationKind, NotationProfile
from .policy import (
    DEVELOPMENT_POLICY,
    OFFICIAL_POLICY,
    REFERENCE_POLICY,
    ContentPolicy,
    ReleaseClass,
    check_lesson_safety,
    get_policy,
)
from .registry import LanguageBinding, StandardRegistry, get_registry, reset_registry
from .translation import (
    BrailleTranslator,
    TranslationContext,
    TranslationIssue,
    TranslationIssueKind,
    TranslationResult,
    TranslationRule,
)
from .validation import (
    ConflictRecord,
    StandardValidator,
    ValidationIssue,
    ValidationReport,
    validate_standard,
)

__all__ = [
    "StandardLoader",
    "load_standard",
    "load_standard_meta",
    "load_dataset_metadata",
    "TABLE_NAMES",
    "CATEGORIES",
    "LEVELS",
    "SOURCE_FIELDS",
    "REQUIRED_SOURCE_FIELDS",
    "ContractionCondition",
    "ContractionType",
    "Severity",
    "SourceRecord",
    "StandardMetadata",
    "Standard",
    "StandardTable",
    "SymbolEntry",
    "Verification",
    "NotationKind",
    "NotationProfile",
    "NOTATION_PROFILES",
    "ReleaseClass",
    "ContentPolicy",
    "OFFICIAL_POLICY",
    "DEVELOPMENT_POLICY",
    "REFERENCE_POLICY",
    "get_policy",
    "check_lesson_safety",
    "TranslationIssueKind",
    "TranslationIssue",
    "TranslationContext",
    "TranslationRule",
    "TranslationResult",
    "BrailleTranslator",
    "ValidationIssue",
    "ConflictRecord",
    "ValidationReport",
    "StandardValidator",
    "validate_standard",
    "LanguageBinding",
    "StandardRegistry",
    "get_registry",
    "reset_registry",
]
