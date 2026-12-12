"""Phase 4A/4B curriculum report and gate.

Summarises the bilingual curriculum in terms of the three release categories:
draft foundational lessons, draft mapping-dependent lesson plans (blueprints),
and official-ready lessons.  It exits non-zero when something a learner might
depend on is not what the curriculum claims, for example when a blueprint
names a standards row that does not exist, or when a shipped lesson's
``pedagogical_sources`` cite a source the registry does not know.

Since Phase 4B it also runs the mapping-dependent dependency audit: every
shipped mapping-dependent lesson is checked through the engine's per-symbol
safety gate, and its declared row-level dependency is reported (the blueprint
carries the actual record ids; drafted shipped lessons declare none, so the
per-symbol gate is what protects a learner until those rows are VERIFIED.
The first official lesson declares exactly the verified rows it teaches).

Run with ``python scripts/curriculum_report.py``.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.lessons.engine import LessonEngine  # noqa: E402
from app.lessons.loader import ContentLibrary  # noqa: E402
from app.standards.models import Verification  # noqa: E402
from app.standards.registry import StandardRegistry  # noqa: E402

BLUEPRINTS = ("blueprint_ueb_2024.json", "blueprint_arabic_2002.json")


def camel_standard_id(standard) -> str:
    """The registry-wide id of a standard object (``standard.id``)."""
    return str(getattr(standard, "id", ""))


def _lesson_rows(library: ContentLibrary) -> list[dict]:
    rows: list[dict] = []
    for path in sorted((REPO_ROOT / "content").rglob("*.json")):
        if path.relative_to(REPO_ROOT / "content").parts[0] in {"schema", "help"}:
            continue
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        rows.append({"path": path.relative_to(REPO_ROOT).as_posix(), "payload": payload})
    return rows


def load_blueprint(name: str) -> dict:
    with (REPO_ROOT / "docs" / "curriculum" / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    library = ContentLibrary(REPO_ROOT / "content")
    registry = StandardRegistry(REPO_ROOT / "standards")
    lesson_engine = LessonEngine(library, registry)
    with (REPO_ROOT / "sources" / "registry.json").open(encoding="utf-8") as handle:
        registered_ids = {source["source_id"] for source in json.load(handle)["sources"]}

    lessons = _lesson_rows(library)
    problems: list[str] = []

    by_class: Counter[str] = Counter()
    by_language: Counter[str] = Counter()
    by_category: Counter[str] = Counter()
    mapping_dependent_shipped = 0
    mapping_dependent_safe = 0
    mapping_dependent_blocked = 0
    required_mapping_lessons = 0
    blocked_mapping_lessons = 0
    foundational = 0
    han_source_missing = 0
    dependency_rows: list[str] = []

    for row in lessons:
        payload = row["payload"]
        lesson_id = str(payload.get("id", ""))
        language = str(payload.get("language", ""))
        category = str(payload.get("category", ""))
        curriculum_class = str(payload.get("curriculum_class", "draft_mapping_dependent"))
        required = payload.get("required_mappings", []) or []
        by_class[curriculum_class] += 1
        by_language[language] += 1
        by_category[category] += 1

        if curriculum_class == "draft_foundational":
            foundational += 1
            if payload.get("symbols"):
                problems.append(f"{row['path']}: foundational lesson declares 'symbols'")
            for index, exercise in enumerate(payload.get("exercises", []) or []):
                for key in ("symbol", "text"):
                    value = exercise.get(key) if isinstance(exercise, dict) else None
                    if isinstance(value, str) and value.strip():
                        problems.append(
                            f"{row['path']}: foundational lesson exercises[{index}].{key} "
                            f"names a mapping"
                        )
        else:
            mapping_dependent_shipped += 1
            # Phase 4B: cross-check every mapping-dependent lesson through the
            # engine's per-symbol safety gate.  An English lesson that is
            # blocked is a data gap worth reporting. Arabic lessons may now
            # pass with the human-reviewed provisional letters; remaining
            # placeholders are still refused by the same per-symbol gate.
            try:
                safety = lesson_engine.safety_for(lesson_id)
            except Exception as exc:  # noqa: BLE001 - reported
                problems.append(
                    f"{row['path']}: safety check failed for a mapping-dependent "
                    f"lesson: {exc}"
                )
                continue
            if language == "en" and not safety.is_safe:
                problems.append(
                    f"{row['path']}: an English mapping-dependent lesson is blocked "
                    f"by the safety check: {safety.reason}"
                )
            if safety.is_safe:
                mapping_dependent_safe += 1
            else:
                mapping_dependent_blocked += 1
            taught = len(safety.allowed_symbols) + len(safety.rejected_symbols)
            dependency_rows.append(
                f"  {lesson_id:<12} {language}/{category:<11} "
                f"{'safe' if safety.is_safe else 'blocked':<8} "
                f"teaches_symbols={taught:>3} required_mappings={len(required)}"
            )
            # All pre-existing lessons shipped with the app predate the
            # per-row gate and stay on the legacy path: the lesson safety
            # check already refuses every row the policy cannot teach, so they
            # can never become official, and their activities remain blocked
            # for the same reason.  ``required_mappings`` is an opt-in
            # declaration for planning, not a retroactive obligation.

        for source in payload.get("pedagogical_sources", []) or []:
            source_id = source.get("source_id") if isinstance(source, dict) else None
            if source_id not in registered_ids:
                han_source_missing += 1
                problems.append(
                    f"{row['path']}: pedagogical source {source_id!r} is not in "
                    "sources/registry.json"
                )

        standard_id = str(payload.get("standard", ""))
        if required:
            required_mapping_lessons += 1
            standard = None
            try:
                standard = registry.standard_for(language)
            except Exception as exc:  # noqa: BLE001 - reported
                problems.append(f"{row['path']}: cannot load standard for {language}: {exc}")
            if standard is not None:
                by_id = {entry.entry_id: entry for entry in standard.iter_entries() if entry.entry_id}
            else:
                by_id = {}
            for index, spec in enumerate(required):
                if not isinstance(spec, dict):
                    problems.append(f"{row['path']}: required_mappings[{index}] not an object")
                    continue
                wanted_id = str(spec.get("entry_id", ""))
                wanted_standard = str(spec.get("standard", "")) or standard_id
                label = f"{wanted_standard}:{wanted_id}"
                if wanted_standard and wanted_standard != standard_id:
                    problems.append(
                        f"{row['path']}: required_mapping[{index}] {label} names a "
                        f"different standard than the lesson's own {standard_id!r}"
                    )
                    blocked_mapping_lessons += 1
                    continue
                entry = by_id.get(wanted_id)
                if entry is None:
                    problems.append(
                        f"{row['path']}: required_mapping[{index}] {label} does not exist "
                        "in the dataset"
                    )
                    blocked_mapping_lessons += 1
                elif entry.verification != Verification.VERIFIED:
                    blocked_mapping_lessons += 1

    blueprint_rows = 0
    blueprint_blocked = 0
    blueprint_ready = 0
    for name in BLUEPRINTS:
        path = REPO_ROOT / "docs" / "curriculum" / name
        if not path.is_file():
            problems.append(f"missing blueprint {name}")
            continue
        blueprint = load_blueprint(name)
        standard_id = str(blueprint.get("standard", ""))
        standard = None
        for language in registry.languages():
            candidate = registry.standard_for(language)
            if camel_standard_id(candidate) == standard_id:
                standard = candidate
                break
        if standard is None:
            problems.append(f"blueprint {name}: no standard with id {standard_id!r}")
        by_id = {entry.entry_id: entry for entry in standard.iter_entries()} if standard else {}
        for stage in blueprint.get("progression", []) or []:
            for lesson in stage.get("lessons", []) or []:
                blueprint_rows += 1
                required = lesson.get("required_mappings", []) or []
                if not required:
                    continue
                for spec in required:
                    wanted_id = str(spec.get("entry_id", ""))
                    wanted_standard = str(spec.get("standard", "")) or standard_id
                    if wanted_standard != standard_id:
                        blueprint_ready += 1
                        problems.append(
                            f"blueprint {name} lesson {lesson.get('lesson_id')}: {wanted_standard} "
                            "does not match the blueprint standard"
                        )
                        continue
                    entry = by_id.get(wanted_id)
                    if entry is None:
                        blueprint_ready += 1
                        problems.append(
                            f"blueprint {name} lesson {lesson.get('lesson_id')}: row "
                            f"{wanted_id!r} does not exist"
                        )
                    elif entry.verification != Verification.VERIFIED:
                        blueprint_blocked += 1
                    else:
                        blueprint_ready += 1
                if stage.get("blocked_until") != "verification":
                    problems.append(
                        f"blueprint {name}: stage {stage.get('stage', '?')} marks a "
                        "mapping-dependent lesson without 'blocked_until: verification'"
                    )

    print("CURRICULUM REPORT - Phase 4A + dependency audit (Phase 4B)")
    print("===========================================================")
    print(f"shipped lessons:          {len(lessons)}")
    print(f"  by curriculum_class:    {dict(sorted(by_class.items()))}")
    print(f"  by language:            {dict(sorted(by_language.items()))}")
    print(f"  by category:            {dict(sorted(by_category.items()))}")
    print(f"draft foundational:       {foundational}")
    print(f"official lessons:         {by_class.get('official', 0)}")
    verified_rows = sum(
        1
        for language in registry.languages()
        for entry in registry.standard_for(language).iter_entries()
        if entry.verification == Verification.VERIFIED
    )
    print(f"standard rows VERIFIED:   {verified_rows} (a mapping is official material only "
          "once a human promotes it)")
    print(f"draft mapping-dependent shipped: {mapping_dependent_shipped}")
    print(f"  passing the safety gate: {mapping_dependent_safe}")
    print(f"  blocked by the safety gate: {mapping_dependent_blocked}")
    print(f"lessons declaring required mappings: {required_mapping_lessons}")
    print(f"required mappings blocked (not verified): {blocked_mapping_lessons}")
    print(f"blueprint planned lessons: {blueprint_rows}")
    print(f"  mapping-dependent blocked until verified: {blueprint_blocked}")
    print(f"  claimed ready / unresolved: {blueprint_ready}")
    print(f"pedagogical sources not in registry: {han_source_missing}")
    if dependency_rows:
        print("\nmapping-dependent dependency audit (per lesson)")
        print("  every one of these lessons teaches standard symbols, so it")
        print("  requires standards mappings.  The safety verdict below is the")
        print("  engine's per-symbol policy gate; the explicit row ids for the")
        print("  future lessons live in the blueprints (blocked_until:")
        print("  verification).  Draft lessons declare no required_mappings")
        print("  because the per-symbol gate already refuses unverified rows;")
        print("  official lessons declare exactly the verified rows they teach.")
        for line in dependency_rows:
            print(line)

    if problems:
        print(f"\n{len(problems)} problem(s):", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print("\nno curriculum problems found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
