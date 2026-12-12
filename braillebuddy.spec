# PyInstaller specification for BrailleBuddy.
#
# A one-folder build is the default.  It starts noticeably faster than a
# one-file build, which matters here: the bundle holds well over a thousand
# lesson and standards files, and a one-file build has to unpack all of them
# into a temporary directory on every launch.  For a single distributable
# ``.exe``, set BRAILLEBUDDY_ONEFILE=1 before running the spec, which switches the
# EXE/COLLECT step to the single-file form.
#
#     pyinstaller braillebuddy.spec --noconfirm
#     set BRAILLEBUDDY_ONEFILE=1 && pyinstaller braillebuddy.spec --noconfirm
#
# The read-only resources are copied to the top level of the bundle so that
# ``app.config.paths`` finds them at ``sys._MEIPASS``, which is what
# ``_resource_root()`` returns for a frozen build.

import os
from pathlib import Path
from PySide6.QtCore import QLibraryInfo

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve()
ONEFILE = os.environ.get("BRAILLEBUDDY_ONEFILE", "").strip() not in ("", "0", "false", "no")

# A windowed build has no stderr, so a failure that happens before the first
# log record leaves the learner with nothing at all.  Setting BRAILLEBUDDY_CONSOLE=1
# builds a console executable instead, which is how a support report about a
# crash is reproduced.
CONSOLE = os.environ.get("BRAILLEBUDDY_CONSOLE", "").strip() not in ("", "0", "false", "no")

#: Directories copied into the bundle.  A missing one is skipped rather than
#: failing the build: the application only fails at run time for a directory it
#: genuinely needs, and an optional one should not block a release.
#:
#: ``sources`` carries only the registry *metadata*, which the application needs
#: to name the authority behind each standard.  ``source_material`` and
#: ``braille references`` are deliberately absent and must stay that way: they
#: hold copyrighted documents that cannot be redistributed inside an
#: application, and everything derived from them.
RESOURCE_DIRS = ("locales", "standards", "content", "assets", "docs", "help", "sources")

#: The one file under ``sources/`` that ships.  The rest of that directory is
#: development material: an inventory of reference documents the bundle does not
#: include would be a claim about files nobody has.
SOURCE_FILES = ("registry.json",)

datas = [(str(Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)) / "qtbase_ar.qm"), "PySide6/translations")]
for name in RESOURCE_DIRS:
    source = PROJECT_ROOT / name
    if not source.is_dir():
        continue
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        if name == "sources" and path.name not in SOURCE_FILES:
            print(f"skipping {path.name} (only {SOURCE_FILES} ships from sources/)")
            continue
        datas.append((str(path), str(Path(name) / path.parent.relative_to(source))))
    print(f"bundling {name}/ ({sum(1 for p in source.rglob('*') if p.is_file())} files)")

#: The written documents that must travel with the application.  The
#: accessibility statement in particular is part of the deliverable: a learner
#: or an assessor is entitled to read what has and has not been verified
#: without having the source tree.  ``CURRICULUM_SOURCES.md`` travels for the
#: same reason in the other direction: it says which held documents are
#: teaching material rather than authority, which a reader of the shipped
#: registry otherwise has no way to know.
DOCUMENT_FILES = (
    "README.md",
    "ARCHITECTURE.md",
    "ACCESSIBILITY.md",
    "BRAILLE_STANDARDS.md",
    "CURRICULUM_SOURCES.md",
    "DEVELOPMENT.md",
    "TESTING.md",
    "LICENSE",
    "THIRD-PARTY-NOTICES.md",
    "PROJECT_REVIEW.md",
    "RELEASE_NOTES.md",
    "RELEASE_READINESS.md",
)
for name in DOCUMENT_FILES:
    path = PROJECT_ROOT / name
    if path.is_file():
        datas.append((str(path), "docs"))
        print(f"bundling docs/{name}")

# Data files that live *inside* the package.  PyInstaller only bundles Python
# modules on its own, so a file such as app/database/schema.sql is silently
# left out and the application then reports a missing schema at start-up.  This
# is walked rather than listed so that adding a data file to the package cannot
# be forgotten at packaging time.  It also covers app/py.typed.
for path in sorted((PROJECT_ROOT / "app").rglob("*")):
    if not path.is_file() or path.suffix == ".py":
        continue
    if "__pycache__" in path.parts:
        continue
    relative = path.relative_to(PROJECT_ROOT)
    datas.append((str(path), str(Path("app") / path.parent.relative_to(PROJECT_ROOT / "app"))))
    print(f"bundling {relative.as_posix()}")

# pyttsx3 reaches its engines through platform-specific imports that static
# analysis cannot see, so the engines are named explicitly.
hiddenimports = collect_submodules("pyttsx3")

# Modules the application never uses.  Excluding them keeps the bundle small
# and, more importantly, keeps out anything that would open a window of its
# own during a headless smoke test of the build.
excludes = [
    # PyMuPDF is AGPL and only used by development tools; it must never ship.
    "pymupdf",
    "fitz",
    "tkinter",
    "matplotlib",
    "numpy",
    "pandas",
    "scipy",
    "PIL",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.Qt3DCore",
    "PySide6.QtMultimedia",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.Qt3D",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
]

a = Analysis(
    ["app/main.py"],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() != "icuuc.dll"]
pyz = PYZ(a.pure)

icon_path = PROJECT_ROOT / "assets" / "icons" / "app.ico"

if ONEFILE:
    # One file: the binaries and data go inside the executable, which unpacks
    # them to a temporary directory on every run.
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="BrailleBuddy",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=CONSOLE,
        icon=str(icon_path) if icon_path.is_file() else None,
    )
else:
    # One folder: the executable stays small and starts without unpacking.
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="BrailleBuddy",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=CONSOLE,
        icon=str(icon_path) if icon_path.is_file() else None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="BrailleBuddy",
    )

print(f"one-file build: {ONEFILE}")
