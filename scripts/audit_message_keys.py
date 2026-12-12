"""Find message keys that the application uses but no locale defines.

A dotted string is not a message key.  Logger names (``progress.tracker``) and
file names (``standard.json``) look exactly like keys and live in the same
namespaces, so scanning for every dotted literal reports them as missing and
trains you to ignore the output.  This audit instead looks for the forms a
message key is actually written in:

* ``tr("key")``;
* an assignment to something ending in ``_key``;
* ``message_key="key"``;
* an f-string key, which is checked by prefix because the tail is only known
  at run time.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

#: ``tr("a.b")`` and friends.  The f-string variant is handled separately.
TR_CALL = re.compile(r"""\btr\(\s*f?["']([A-Za-z][A-Za-z0-9_.]*)["']""")

#: ``question_key = "a.b"``, ``label_key="a.b"``, ``message_key="a.b"``.
KEY_ASSIGNMENT = re.compile(r"""\b\w*_key\s*[:=]\s*f?["']([A-Za-z][A-Za-z0-9_.]*)["']""")

#: ``tr(f"settings.section.{name}")`` - the tail is only known at run time, so
#: the literal prefix is what can be checked.
DYNAMIC_KEY = re.compile(r"""\b\w*tr\(\s*f["']([A-Za-z][A-Za-z0-9_.]*?)\{""")

#: Used to name a log channel rather than to look up a message.
LITERAL_CHANNEL = re.compile(r"""get_logger\(\s*["']([A-Za-z][A-Za-z0-9_.]*)["']""")


def namespaces(locale: dict[str, object]) -> set[str]:
    """The top-level groups a locale defines, e.g. ``{"error", "settings"}``."""
    return {key.split(".", 1)[0] for key in locale}


def used_keys(package: Path) -> set[str]:
    """Every message key the package refers to, however it is written."""
    keys: set[str] = set()
    for source in sorted(package.rglob("*.py")):
        text = source.read_text(encoding="utf-8")
        keys.update(TR_CALL.findall(text))
        keys.update(KEY_ASSIGNMENT.findall(text))
    return keys


def dynamic_key_prefixes(package: Path) -> set[str]:
    """The literal prefixes of keys that are built at run time."""
    prefixes: set[str] = set()
    for source in sorted(package.rglob("*.py")):
        prefixes.update(DYNAMIC_KEY.findall(source.read_text(encoding="utf-8")))
    return prefixes


def log_channels(package: Path) -> set[str]:
    """The dotted names handed to ``get_logger``; these are not message keys."""
    channels: set[str] = set()
    for source in sorted(package.rglob("*.py")):
        channels.update(LITERAL_CHANNEL.findall(source.read_text(encoding="utf-8")))
    return channels


def unresolved_prefixes(prefixes: set[str], locale: dict[str, object]) -> list[str]:
    """Prefixes that no key in *locale* could have been built from."""
    return sorted(
        prefix
        for prefix in prefixes
        if not any(key.startswith(prefix) for key in locale)
    )


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    locales = {
        path.stem: json.loads(path.read_text(encoding="utf-8"))
        for path in sorted((root / "locales").glob("*.json"))
    }
    if not locales:
        print("No locale files found")
        return 1

    package = root / "app"
    keys = used_keys(package) - log_channels(package)
    prefixes = dynamic_key_prefixes(package)
    known = namespaces(locales["en"])
    keys = {key for key in keys if key.split(".", 1)[0] in known}
    prefixes = {prefix for prefix in prefixes if prefix.split(".", 1)[0] in known}

    failures = 0
    for name, strings in locales.items():
        missing = sorted(key for key in keys if key not in strings)
        broken = unresolved_prefixes(prefixes, strings)
        failures += len(missing) + len(broken)
        if missing:
            print(f"{name}: {len(missing)} used key(s) with no translation")
            for key in missing:
                print(f"  {key}")
        for prefix in broken:
            print(f"{name}: no key starts with the built key {prefix!r}")

    if not failures:
        print(
            f"All {len(keys)} used message keys and {len(prefixes)} built key prefix(es) "
            f"are translated in {len(locales)} locale(s)"
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
