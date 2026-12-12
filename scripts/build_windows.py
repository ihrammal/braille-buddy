"""Build the Windows application and check that the bundle actually starts.

A build that succeeds is not a build that works.  The two ways this project has
shipped a broken bundle are both invisible at build time: a data file inside
the package that PyInstaller does not bundle by default, and a resource
directory that the application resolves relative to the executable.  Both show
up only when the frozen program is run, so this script runs it.

    python scripts/build_windows.py              # one-folder build
    python scripts/build_windows.py --onefile    # single .exe
    python scripts/build_windows.py --clean      # discard the previous build
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "braillebuddy.spec"
DIST = ROOT / "dist"
WORK = ROOT / "build" / "pyinstaller"

#: The frozen program is started, given this long to open its window, and then
#: stopped.  Long enough for a cold start on a slow machine, short enough not to
#: hold up a release.
STARTUP_SECONDS = 20


def build(*, onefile: bool, console: bool, clean: bool) -> Path:
    """Run PyInstaller and return the path of the built executable."""
    if clean:
        for directory in (DIST, WORK):
            shutil.rmtree(directory, ignore_errors=True)

    env = dict(os.environ)
    env["BRAILLEBUDDY_ONEFILE"] = "1" if onefile else ""
    # A console build is what makes a start-up failure readable: a windowed
    # build has no stderr, so a crash is a bare exit code.
    env["BRAILLEBUDDY_CONSOLE"] = "1" if console else ""

    result = subprocess.run(
        [sys.executable, "-m", "PyInstaller", str(SPEC), "--noconfirm",
         "--distpath", str(DIST), "--workpath", str(WORK)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(result.stdout[-4000:])
        print(result.stderr[-4000:], file=sys.stderr)
        raise SystemExit("The build failed")

    executable = DIST / "BrailleBuddy.exe"
    if not executable.is_file():
        candidates = sorted(DIST.rglob("BrailleBuddy.exe"))
        if not candidates:
            raise SystemExit("The build produced no executable")
        executable = candidates[0]
    return executable


def check_starts(executable: Path, data_dir: Path) -> list[str]:
    """Start the frozen program and report whether its window came up.

    Returns a list of problems; empty means it started.
    """
    problems: list[str] = []
    shutil.rmtree(data_dir, ignore_errors=True)
    env = dict(os.environ)
    env["BRAILLEBUDDY_DATA_DIR"] = str(data_dir)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")

    process = subprocess.Popen(
        [str(executable)],
        cwd=executable.parent,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(STARTUP_SECONDS)
        if process.poll() is not None:
            output = (process.stdout.read() or "") + (process.stderr.read() or "")
            problems.append(f"the application exited with code {process.returncode}")
            for line in output.splitlines():
                if line.strip():
                    problems.append(f"  {line.strip()}")
        elif not (data_dir / "database").is_dir():
            problems.append("the window opened but no database was created")
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:  # pragma: no cover - defensive
                process.kill()

    if not (data_dir / "logs" / "braillebuddy.log").is_file():
        problems.append("no log file was written to the data root")
    return problems


#: Anything under these roots is development material and must never ship.
#: ``braille references/`` holds the original PDF and DOCX with their own
#: redistribution terms, and ``source_material/`` holds everything derived from
#: them: extractions, page indexes, comparisons, verification queues, batches and
#: the reviewer's notes.
FORBIDDEN_ROOTS = ("source_material", "braille references")

#: Source files the registry itself may name, and nothing else.  The registry
#: ships so the application can tell a learner which authority a standard names;
#: the documents it points at do not.
ALLOWED_SOURCE_FILES = {"registry.json"}

#: Extensions belonging to the original reference documents.  Nothing in this
#: application needs one at run time, so an occurrence anywhere in the bundle is
#: a leak rather than a dependency.
FORBIDDEN_SUFFIXES = (".pdf", ".docx", ".doc", ".zip", ".7z", ".epub")

#: PyInstaller's own runtime files that share a forbidden extension.
#: ``base_library.zip`` is the frozen standard library, not a document, and
#: flagging it would make the check cry wolf until it was ignored.
ALLOWED_BUNDLE_FILES = ("base_library.zip",)

#: Workpaper filenames whose presence would mean the review layer was bundled.
FORBIDDEN_NAME_PARTS = (
    "verification_queue",
    "page_index",
    "reviewer_notes",
    "triage",
    "_qa.json",
    "_batches.json",
    "extraction",
    "project_vs_source",
)


def check_contents(bundle_root: Path) -> list[str]:
    """Check the bundle ships what the app needs and none of what it must not.

    Four things must be true after a build, and each is invisible unless it is
    checked:

    * ``sources/registry.json`` is present, so the application can tell the
      learner which authority each standard names even without the documents.
    * ``standards/`` and ``content/`` are present, because a bundle that starts
      with no data to teach is a bundle that has not been built.
    * ``source_material/`` and ``braille references/`` are absent.  They hold
      copyrighted rulebooks that cannot legally be redistributed inside an
      application, so shipping either would be a licence breach that only shows
      up after release.
    * No reference PDF or DOCX, and no review workpaper, appears anywhere.
    """
    problems: list[str] = []

    if not (bundle_root / "sources" / "registry.json").is_file():
        problems.append("sources/registry.json is missing from the bundle")
    if not (bundle_root / "standards").is_dir():
        problems.append("standards/ is missing from the bundle; there would be no data")
    if not (bundle_root / "content").is_dir():
        problems.append("content/ is missing from the bundle; there would be no lessons")

    for root in FORBIDDEN_ROOTS:
        leaked = bundle_root / root
        if leaked.exists():
            found = [str(p.relative_to(bundle_root)) for p in leaked.rglob("*") if p.is_file()]
            problems.append(
                f"{root}/ was bundled. It is development-only and cannot be "
                f"redistributed; remove the spec entry. Found: {found[:5]}"
            )

    sources_dir = bundle_root / "sources"
    if sources_dir.is_dir():
        extra = sorted(
            str(p.relative_to(bundle_root))
            for p in sources_dir.rglob("*")
            if p.is_file() and p.name not in ALLOWED_SOURCE_FILES
        )
        if extra:
            problems.append(
                "sources/ shipped more than registry.json; the registry is "
                f"metadata and the documents it names are not. Found: {extra[:5]}"
            )

    # Walk whatever did ship: any reference document, and any workpaper from the
    # review layer, is a leak wherever it ended up.
    documents: list[str] = []
    workpapers: list[str] = []
    for path in bundle_root.rglob("*"):
        if not path.is_file() or path.name in ALLOWED_BUNDLE_FILES:
            continue
        relative = str(path.relative_to(bundle_root)).replace("\\", "/")
        if path.suffix.casefold() in FORBIDDEN_SUFFIXES:
            documents.append(relative)
        elif any(part in path.name.casefold() for part in FORBIDDEN_NAME_PARTS):
            workpapers.append(relative)
    if documents:
        problems.append(
            "reference documents are bundled and cannot be redistributed: "
            f"{documents[:5]}"
        )
    if workpapers:
        problems.append(
            "development review workpapers are bundled; they describe an "
            f"unverified dataset and belong in source_material/: {workpapers[:5]}"
        )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--startup-check", action="store_true", help="check startup (already enabled by default)")
    parser.add_argument("--onefile", action="store_true", help="build a single .exe")
    parser.add_argument("--console", action="store_true", help="keep a console attached")
    parser.add_argument("--clean", action="store_true", help="discard the previous build")
    parser.add_argument(
        "--skip-run", action="store_true", help="do not start the bundle to check it"
    )
    args = parser.parse_args(argv)

    executable = build(onefile=args.onefile, console=args.console, clean=args.clean)
    print(f"built {executable}")

    bundle_root = executable.parent / "_internal"
    content_problems = check_contents(bundle_root) if bundle_root.is_dir() else []
    if content_problems:
        print("The bundle has the wrong contents:", file=sys.stderr)
        for problem in content_problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print("the bundle ships source metadata and no source documents")

    if args.skip_run:
        return 0

    data_dir = ROOT / "build" / "startup-check"
    problems = check_starts(executable, data_dir)
    if problems:
        print("The bundle built but does not start:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print("the bundle built and started")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
