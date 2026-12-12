"""Registry that binds a learning language to a Braille standard.

The application never hard-codes "English uses UEB".  It asks the registry,
which reads the ``languages`` block of each dataset's ``standard.json``::

    {"languages": {"en": {"standard": "ueb", "default": true},
                   "ar": {"standard": "arabic_2002"}}}

Adding a third language (French) therefore means adding a dataset directory
plus one line in its metadata - no code change.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.standards.loader import StandardLoader
from app.standards.models import Standard, StandardMetadata
from app.standards.validation import ValidationReport, validate_standard
from app.utils.errors import StandardsDataError
from app.utils.logging_setup import get_logger

__all__ = ["LanguageBinding", "StandardRegistry", "get_registry", "reset_registry"]

_LOG = get_logger("standards.registry")


@dataclass(frozen=True, slots=True)
class LanguageBinding:
    """How one interface/learning language maps onto a Braille standard."""

    language: str
    standard_id: str
    is_default: bool = False
    native_name: str = ""


class StandardRegistry:
    """Discovers datasets, resolves languages and hands out loaded standards."""

    def __init__(self, standards_root: Path, user_root: Path | None = None) -> None:
        self._loader = StandardLoader(standards_root, user_root)
        self._bindings: dict[str, LanguageBinding] | None = None
        self._reports: dict[str, ValidationReport] = {}

    # ------------------------------------------------------------------ query
    @property
    def loader(self) -> StandardLoader:
        """The underlying loader (exposed for the import tooling)."""
        return self._loader

    def standard_ids(self) -> list[str]:
        """Every dataset id present on disk."""
        return self._loader.available()

    def languages(self) -> dict[str, LanguageBinding]:
        """Map language code to its binding, sorted by language code."""
        if self._bindings is None:
            self._bindings = self._discover()
        return dict(self._bindings)

    def _discover(self) -> dict[str, LanguageBinding]:
        bindings: dict[str, LanguageBinding] = {}
        for standard_id in self._loader.available():
            try:
                meta = self._loader.meta(standard_id)
            except StandardsDataError as exc:
                _LOG.error("Skipping dataset %s: %s", standard_id, exc.technical_text())
                continue
            declared = meta.get("languages")
            if not isinstance(declared, dict):
                declared = {meta.get("language", standard_id): {}}
            for language, options in declared.items():
                if not isinstance(options, dict):
                    options = {}
                bindings[str(language)] = LanguageBinding(
                    language=str(language),
                    standard_id=str(options.get("standard", standard_id)),
                    is_default=bool(options.get("default", language == "en")),
                    native_name=str(options.get("native_name", "")),
                )
        if not bindings:
            _LOG.error("No usable Braille standards dataset was found under %s", self._loader._root)
        return dict(sorted(bindings.items()))

    def binding_for(self, language: str) -> LanguageBinding | None:
        """Return the binding for a learning language, or ``None``."""
        return self.languages().get(language)

    def standard_id_for(self, language: str) -> str:
        """Return the dataset id backing *language*.

        Raises:
            StandardsDataError: when the language has no dataset.
        """
        binding = self.binding_for(language)
        if binding is None:
            raise StandardsDataError(
                f"No Braille standard is configured for language '{language}'",
                message_key="error.missingStandard",
                detail=f"known={sorted(self.languages())}",
            )
        return binding.standard_id

    def standard_for(self, language: str) -> Standard:
        """Return the loaded :class:`Standard` backing *language*."""
        return self._loader.load(self.standard_id_for(language))

    def try_standard_for(self, language: str) -> Standard | None:
        """Like :meth:`standard_for` but returns ``None`` on failure."""
        try:
            return self.standard_for(language)
        except StandardsDataError as exc:
            _LOG.error("Standard unavailable for %s: %s", language, exc.technical_text())
            return None

    def supports_language(self, language: str) -> bool:
        """Whether a dataset is available for *language*."""
        return language in self.languages()

    # ------------------------------------------------------- Phase 2: audit
    def metadata_for(self, standard_id: str) -> StandardMetadata:
        """Provenance record for *standard_id*, from ``metadata.json``."""
        from app.standards.loader import load_dataset_metadata

        return load_dataset_metadata(standard_id, self._loader._root, self._loader._user_root)

    def validate(self, standard_id: str) -> ValidationReport:
        """Validate *standard_id*, caching the result.

        The report is cached beside the dataset because a UI pass should not
        re-walk every row on each keystroke; :meth:`invalidate` clears it.
        """
        cached = self._reports.get(standard_id)
        if cached is not None:
            return cached
        report = validate_standard(self._loader.load(standard_id))
        self._reports[standard_id] = report
        return report

    def validate_all(self) -> dict[str, ValidationReport]:
        """Validate every discoverable dataset, keyed by id."""
        return {standard_id: self.validate(standard_id) for standard_id in self.standard_ids()}

    def conflicts(self, standard_id: str) -> tuple:
        """Recorded source conflicts for *standard_id*."""
        return self.validate(standard_id).conflicts

    def is_official(self, language: str) -> bool:
        """Whether *language* may back official instruction at all.

        ``True`` only when a dataset exists, is not a sample stand-in, and
        actually has rows that are verified against a complete citation.
        """
        standard = self.try_standard_for(language)
        if standard is None or not standard.can_teach_officially:
            return False
        return any(entry.is_official for entry in standard.iter_entries())

    def describe(self) -> list[dict[str, Any]]:
        """Machine-readable registry summary for the About screen and tests."""
        summary: list[dict[str, Any]] = []
        for language, binding in self.languages().items():
            standard = self.try_standard_for(language)
            summary.append(
                {
                    "language": language,
                    "standard": binding.standard_id,
                    "loaded": standard is not None,
                    "tables": sorted(standard.tables) if standard else [],
                    "dataset_version": standard.dataset_version if standard else "",
                    "edition": standard.edition if standard else "",
                    "authority": standard.authority if standard else "",
                    "is_sample": standard.is_sample if standard else False,
                    "may_teach_officially": self.is_official(language),
                    "verification": standard.verification_summary() if standard else None,
                }
            )
        return summary

    def invalidate(self) -> None:
        """Forget datasets, bindings and cached reports (used after an import)."""
        self._loader.invalidate()
        self._bindings = None
        self._reports.clear()


@lru_cache(maxsize=1)
def get_registry() -> StandardRegistry:
    """Return the process-wide registry built from the resolved paths."""
    from app.config.paths import get_paths

    paths = get_paths()
    return StandardRegistry(paths.standards_dir, paths.user_standards_dir)


def reset_registry() -> None:
    """Clear the memoised registry (used by tests)."""
    get_registry.cache_clear()
