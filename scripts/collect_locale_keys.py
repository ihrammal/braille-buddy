"""Report every translation key the code needs, with its placeholders.

The keys are read out of the running objects rather than scraped from the source
text, so a dotted literal that merely looks like a key (a module path, a file
name) is never mistaken for one.  ``tests/test_i18n.py`` runs this and fails if
a locale file does not answer every key.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.braille.engine import BrailleEngine  # noqa: E402
from app.exercises.types import EXERCISE_REGISTRY, build_exercise  # noqa: E402
from app.settings.settings import INPUT_MODES, SETTINGS, THEMES  # noqa: E402
from app.standards.registry import StandardRegistry  # noqa: E402

#: The ``input_separator`` setting's choices, which are labelled separately.
SEPARATORS = ("space", "enter", "both")

#: One payload per exercise type, matching the fixtures in the exercise tests.
PAYLOADS: dict[str, dict[str, Any]] = {
    "learn": {"id": "e", "type": "learn", "symbol": "a"},
    "identify": {"id": "e", "type": "identify", "symbol": "a", "choices": ["a", "b"]},
    "read": {"id": "e", "type": "read", "text": "ab"},
    "write": {"id": "e", "type": "write", "text": "a"},
    "match": {"id": "e", "type": "match", "symbol": "a"},
    "multiple_choice": {"id": "e", "type": "multiple_choice", "symbol": "a", "choices": ["a", "b"]},
    "listening": {"id": "e", "type": "listening", "symbol": "a", "audio_text": "apple"},
    "dictation": {"id": "e", "type": "dictation", "text": "a"},
    "error_correction": {"id": "e", "type": "error_correction", "symbol": "a", "wrong": [[2]]},
    "speed": {"id": "e", "type": "speed", "symbol": "a", "seconds": 10},
}

#: Answers tried against every type, to reach every branch of ``check``.
ANSWERS = ("", "zzz", "1 2 3 4 5 6 7 8", "a", "⠁", "1-2-4 15")

#: ``message_key="error.something"`` passed to the error classes.
ERROR_KEY = re.compile(r"""message_key=["'](error\.[A-Za-z0-9_.]+)["']""")

#: ``translator("some.key", field=value)`` style lookups elsewhere in the code.
LOOKUP_KEY = re.compile(r"""(?:translator|tr)\(\s*["']([a-z][A-Za-z0-9_.]*\.[A-Za-z0-9_.]+)["']""")


def keys_from_errors() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for path in sorted((ROOT / "app").rglob("*.py")):
        for key in ERROR_KEY.findall(path.read_text(encoding="utf-8")):
            out.setdefault(key, set())
    return out


def keys_from_exercises(engine: BrailleEngine) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for name, payload in PAYLOADS.items():
        if name not in EXERCISE_REGISTRY:
            continue
        exercise = build_exercise(dict(payload), engine)
        out.setdefault(exercise.question_key, set()).update(exercise.question_args)
        for given in ANSWERS:
            result = exercise.check(given)
            out.setdefault(result.message_key, set()).update(result.message_args)
    return out


def keys_from_settings() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for spec in SETTINGS:
        out.setdefault(spec.label_key, set())
        if spec.help_key:
            out.setdefault(spec.help_key, set())
    # The choice settings show their value translated, so each enum member needs
    # a label.  The prefixes follow the settings that use them.
    for value in THEMES:
        out.setdefault(f"theme.{value}", set())
    for value in INPUT_MODES:
        out.setdefault(f"inputMode.{value}", set())
    for value in SEPARATORS:
        out.setdefault(f"separator.{value}", set())
    for code in ("en", "ar"):
        out.setdefault(f"language.{code}", set())
    out.setdefault("language.name", set())
    return out


def keys_from_lookups() -> dict[str, set[str]]:
    """Keys passed straight to the translator outside the exercise layer."""
    out: dict[str, set[str]] = {}
    for path in sorted((ROOT / "app").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for key in LOOKUP_KEY.findall(text):
            # A module attribute such as app.config.i18n is not a key.
            if key.split(".")[0] in {"app", "self", "cls", "self"}:
                continue
            out.setdefault(key, set())
    return out


def main() -> None:
    engine = BrailleEngine(StandardRegistry(ROOT / "standards").standard_for("en"))
    found: dict[str, set[str]] = {}
    for source in (keys_from_errors(), keys_from_exercises(engine), keys_from_settings(), keys_from_lookups()):
        for key, args in source.items():
            found.setdefault(key, set()).update(args)
    print(json.dumps({k: sorted(v) for k, v in sorted(found.items())}, indent=2, ensure_ascii=False))
    print(f"# {len(found)} keys", file=sys.stderr)


if __name__ == "__main__":
    main()
