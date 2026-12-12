"""Validate every bundled lesson file.

Run with ``python scripts/validate_content.py``.  The script reports structural
problems, duplicate identifiers, missing coverage, and any Latin text that has
leaked into an Arabic lesson.  It exits with status 1 when something is wrong so
it can be used as a build step.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.lessons.validate import validate_lesson  # noqa: E402

#: Latin letters are meaningless inside Arabic prose, but legitimate inside
#: math and science lessons where unit and formula names are Latin by design.
_LATIN_WORD = re.compile(r"[A-Za-z]{2,}")
_DIGITS = set("0123456789٠١٢٣٤٥٦٧٨٩")
_LATIN_OK_CATEGORIES = {"math", "science"}


#: Folders under ``content/`` that hold JSON but are not lessons.  ``schema/``
#: documents the lesson format and ``help/`` holds the help prose the Help
#: screen reads; validating either as a lesson reports failures that describe
#: the wrong thing.
_NOT_LESSONS = frozenset({"schema", "help"})


def _iter_files(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*.json")
        if path.is_file() and path.relative_to(root).parts[0] not in _NOT_LESSONS
    )


def _relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _scan_latin(path: Path, payload: dict) -> list[str]:
    """Flag Latin words that have leaked into Arabic prose.

    Math and science lessons are exempt: unit symbols, formulas and Greek
    letter names are Latin by design in every Braille standard.
    """
    if payload.get("language") != "ar":
        return []
    if payload.get("category") in _LATIN_OK_CATEGORIES:
        return []

    problems: list[str] = []
    strings: list[tuple[str, str]] = [
        ("title", str(payload.get("title", ""))),
        ("objective", str(payload.get("objective", ""))),
        ("introduction", str(payload.get("introduction", ""))),
    ]
    for index, section in enumerate(payload.get("sections", []) or []):
        if isinstance(section, dict):
            strings.append((f"sections[{index}].title", str(section.get("title", ""))))
            strings.append((f"sections[{index}].body", str(section.get("body", section.get("text", "")))))
    for index, exercise in enumerate(payload.get("exercises", []) or []):
        if isinstance(exercise, dict):
            strings.append((f"exercises[{index}].explanation", str(exercise.get("explanation", ""))))

    for field, value in strings:
        cleaned = "".join(char for char in value if char not in _DIGITS)
        for match in _LATIN_WORD.finditer(cleaned):
            word = match.group(0)
            problems.append(
                f"{_relative(path)}: Latin text {word!r} inside Arabic field {field}"
            )
    return problems


def _check_coverage(lessons: list[tuple[Path, dict]]) -> list[str]:
    problems: list[str] = []
    seen_ids: Counter[str] = Counter()
    languages: dict[str, set[str]] = {}
    for path, payload in lessons:
        lesson_id = str(payload.get("id", ""))
        if lesson_id:
            seen_ids[lesson_id] += 1
        language = str(payload.get("language", ""))
        category = str(payload.get("category", ""))
        languages.setdefault(language, set()).add(category)

    for lesson_id, count in sorted(seen_ids.items()):
        if count > 1:
            problems.append(f"duplicate lesson id {lesson_id!r} in {count} files")

    for language in ("en", "ar"):
        missing = {"foundational", "grade1", "grade2", "math", "science"} - languages.get(language, set())
        if missing:
            problems.append(f"language {language!r} has no lessons for: {sorted(missing)}")
    return problems


def _check_titles(lessons: list[tuple[Path, dict]]) -> list[str]:
    problems: list[str] = []
    for path, payload in lessons:
        title = str(payload.get("title", ""))
        if not title.strip():
            continue
        for char in title:
            category = unicodedata.category(char)
            if category in {"Cc", "Cf"} or char in {"�"}:
                problems.append(f"{_relative(path)}: title contains a control character {char!r}")
                break
    return problems


def main() -> int:
    content_root = REPO_ROOT / "content"
    if not content_root.is_dir():
        print("no content directory found", file=sys.stderr)
        return 1

    files = _iter_files(content_root)
    lessons: list[tuple[Path, dict]] = []
    problems: list[str] = []

    for path in files:
        if path.name == "lesson.schema.json":
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"{_relative(path)}: invalid JSON ({exc})")
            continue
        lessons.append((path, payload))
        problems.extend(validate_lesson(payload, source=_relative(path)))
        problems.extend(_scan_latin(path, payload))
        problems.extend(_check_titles([(path, payload)]))

    problems.extend(_check_coverage(lessons))

    by_category: Counter[str] = Counter(str(payload.get("category", "?")) for _, payload in lessons)
    print(f"checked {len(lessons)} lesson files")
    for category, count in sorted(by_category.items()):
        print(f"  {category:<10} {count} lessons")
    by_type: Counter[str] = Counter(
        str(exercise.get("type", "?"))
        for _, payload in lessons
        for exercise in payload.get("exercises", []) or []
        if isinstance(exercise, dict)
    )
    print("exercise types used: " + ", ".join(f"{name}={by_type[name]}" for name in sorted(by_type)))

    if problems:
        print(f"\n{len(problems)} problem(s):", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print("\nall lesson files are valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
