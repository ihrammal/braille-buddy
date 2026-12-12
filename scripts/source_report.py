"""Report the source registry: what is declared, and what can actually verify.

Run after editing ``sources/registry.json``.  The two questions are different
and the report keeps them apart:

1. *What does the registry declare?*  How many sources exist, at each authority
   level, for each standard.
2. *What can verify a mapping right now?*  Only a ``primary`` source that a
   reviewer can actually locate.  A correctly named, correctly dated primary
   document that nobody holds or can link to cannot verify anything, and
   reporting it as available would overstate the project's readiness.

Findings are split by severity, as in ``standards_report.py``.  ``invalid``
means the registry makes a claim it cannot support -- a ``primary`` source that
identifies no authority, title, or year -- and exits non-zero.  ``incomplete``
means it is honestly unfinished: a ``primary`` source with no locator yet, or a
``unverified`` record still missing metadata.  Those exit 0, because a project
that admits its sources are not yet usable is a normal starting state.

Usage::

    python scripts/source_report.py              # human-readable
    python scripts/source_report.py --json       # machine-readable
    python scripts/source_report.py --verbose    # list every finding
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.standards.sources import AuthorityLevel, SourceRegistry
from app.utils.errors import StandardsDataError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Report the source registry.")
    parser.add_argument(
        "--registry",
        type=Path,
        default=REPO_ROOT / "sources" / "registry.json",
        help="Path to the source registry. Defaults to sources/registry.json.",
    )
    parser.add_argument("--json", action="store_true", help="Machine-readable output.")
    parser.add_argument("--verbose", action="store_true", help="List every finding.")
    return parser


def _print_human(registry: SourceRegistry, root: Path, verbose: bool) -> None:
    summary = registry.summary()
    print("SOURCE REGISTRY")
    print("=" * 72)
    print(f"  file:              {root / 'sources' / 'registry.json'}")
    print(f"  sources:           {summary['total']}")
    levels = ", ".join(f"{name}={count}" for name, count in summary["by_level"].items())
    print(f"  by authority level:{levels}")
    standards = ", ".join(f"{name}={count}" for name, count in summary["by_standard"].items())
    print(f"  by standard:       {standards or 'none'}")
    print()
    print(
        f"  declared primary:  {summary['declared_primary']} "
        "(the primary authority for its standard)"
    )
    print(f"  documents held:    {summary['documents_held']}")
    print(f"  can verify:        {summary['can_verify']} "
        "(primary and locatable; only these may promote a mapping)")
    print()

    if summary["can_verify"] == 0:
        print("  NOTE: No source is currently able to verify a mapping.")
        print("        Nothing can be promoted to 'verified' until a primary source")
        print("        is registered and given a locator (URL or local path).")
        print()

    report = registry.validate(root=root)
    grouped: dict[str, list] = {}
    for issue in report.issues:
        grouped.setdefault(issue.severity, []).append(issue)

    for severity in ("invalid", "incomplete", "notice"):
        issues = grouped.get(severity, [])
        if not issues:
            continue
        print(f"  {severity.upper()} ({len(issues)}):")
        shown = issues if verbose else issues[:5]
        for issue in shown:
            print(f"    - {issue}")
        if not verbose and len(issues) > len(shown):
            print(f"    ... and {len(issues) - len(shown)} more (use --verbose)")
        print()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    registry_path = args.registry
    if registry_path.is_dir():
        registry_path = registry_path / "sources" / "registry.json"
    root = registry_path.parent.parent

    try:
        registry = SourceRegistry.load(registry_path)
    except StandardsDataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    report = registry.validate(root=root)
    summary = registry.summary()

    if args.json:
        print(
            json.dumps(
                {
                    "registry": str(registry_path),
                    "summary": summary,
                    "findings": {
                        "invalid": len(report.invalid),
                        "incomplete": len(report.incomplete),
                        "notices": len(report.notices),
                    },
                    "issues": [
                        {
                            "severity": issue.severity,
                            "code": issue.code,
                            "source_id": issue.source_id,
                            "message": issue.message,
                        }
                        for issue in report.issues
                    ],
                    "result": "invalid" if report.invalid else "valid-but-incomplete",
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        _print_human(registry, root, args.verbose)
        print(
            f"findings: invalid={len(report.invalid)} "
            f"incomplete={len(report.incomplete)} notices={len(report.notices)}"
        )
        if report.invalid:
            print("RESULT: INVALID - the registry makes a claim it cannot support")
        else:
            print("RESULT: valid-but-incomplete - honest about what it cannot yet verify")

    return 1 if report.invalid else 0


if __name__ == "__main__":  # pragma: no cover - script entry point
    raise SystemExit(main())