# BrailleBuddy

An accessible desktop application for learning, practising and teaching Arabic
and English Braille.

BrailleBuddy is a native Windows application built with PySide6. It
teaches a structured curriculum, generates exercises from the Braille standards
data, tracks progress across sessions, and is built to be operated entirely
from the keyboard with a screen reader.

> **Version 1.0.1 — 13 December 2026:** the first public release. All English
> and Arabic lessons, the Nemeth Code course and eleven exam scopes are
> available. BrailleBuddy runs as a 30-day trial and is unlocked with a licence
> key from Iman Rammal. Download the installer from the
> [Releases page](https://github.com/ihrammal/braille-buddy/releases).

## Features

- **Three tracks, two interface languages.** English and Arabic Braille, plus
  Nemeth Code 2022 for mathematics (12 lessons in English with Arabic
  explanations, reviewed by the instructor, with its own final exam and certificate),
  with an English and an Arabic interface that switch independently. Switching
  the interface to Arabic flips the whole window, including menus and lists.
- **A structured curriculum.** Lessons per language and level, validated against
  a JSON schema, with eight exercise types generated from each lesson.
- **Exercise generation.** Practise a level or a specific set of symbols; the
  generator produces dictation, multiple choice, identification, matching,
  writing, reading, listening and speed exercises.
- **Progress and spaced review.** Every attempt is recorded to SQLite. Progress
  drives a review queue, and progress can be exported to and imported from a
  portable JSON file.
- **Standards reference.** Browse the Braille tables for the learning language,
  with dot patterns, a usage note and a per-entry verification state.
- **Screen-reader first.** Every control is reachable and operable by keyboard,
  carries an accessible name, Enter opens a screen and Escape returns to the
  Screens list, and Settings is a tabbed window with OK, Cancel and Apply.
- **Adjustable presentation.** Interface language, text size, Braille cell size,
  theme, high contrast, reduced motion, speech on/off with rate and volume, and
  two input keyboard maps.
- **Welcome and goodbye messages.** Choose Arabic or English in the welcome dialog;
  either message can be disabled in Settings. Exit protects an active lesson.
- **Help in both languages.** A Help screen with topics and a keyboard shortcut
  table, loaded from `content/help/`.

## Requirements

- Windows 10 or later (the application is developed and packaged for Windows)
- Python 3.12 or newer to run from source
- No Python required on the machine that runs a packaged build

## Running from source

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.main
```

The entry point is also installed as a console script:

```bash
braillebuddy
```

## Building a Windows executable

```bash
pip install pyinstaller
python scripts/build_windows.py --clean
```

The build produces `dist/BrailleBuddy/`, a folder that can be zipped and
given to a learner as-is. Useful flags:

| Flag | Effect |
| --- | --- |
| `--onefile` | A single `BrailleBuddy.exe` that unpacks at start-up |
| `--console` | Keeps a console window, for diagnosing a start-up failure |
| `--clean` | Removes `build/` and `dist/` first |
| `--startup-check` | Launches the build and reports whether it started |

`build/` and `dist/` are ignored by Git.

To create the complete Windows installer, install Inno Setup 7 and compile
`installer/windows.iss` after the one-folder build:

```powershell
& "${env:LOCALAPPDATA}\Programs\Inno Setup 7\ISCC.exe" installer/windows.iss
```

`dist/BrailleBuddy-Setup-1.0.1.exe` includes the application, Python,
Qt, English and Arabic translations, lesson content, standards and help.
It installs for the current user without administrator rights and provides
Start menu shortcuts and an uninstaller. The installer supports English and
Arabic. Updating or uninstalling preserves learner data.

Automatic update checks are disabled for this review build. A new download and
update destination will be configured after the website hosting decision.

## Where the application stores things

| What | Location |
| --- | --- |
| Lessons and help | `content/` |
| Braille standards data | `standards/` |
| Interface translations | `locales/` |
| Progress database | `data/database/` |
| Exports and logs | `data/exports/`, `data/logs/` |

Set `BRAILLEBUDDY_RESOURCE_ROOT` to run against a copy of the resource folders somewhere
other than next to the executable.

## Project layout

```
app/                  application code
  braille/            cell model and text conversion (no GUI)
  standards/          standards loading, validation and lookup
  lessons/            curriculum loading and the lesson engine
  exercises/          exercise generation
  progress/           progress tracking, review queue
  database/           SQLite schema, connection, repositories
  io_portability/     progress import and export
  settings/           settings definitions and storage
  config/             paths and translation
  accessibility/      announcements and accessibility helpers
  speech/             optional text to speech
  ui/                 main window, screens, widgets, theme
  utils/              errors and logging
content/              lessons (en, ar, nemeth) and help text
standards/            arabic_2002, ueb and nemeth datasets
locales/              en.json and ar.json
scripts/              build and verification scripts
tests/                pytest suite
```

`app/main.py` is the entry point. See [ARCHITECTURE.md](ARCHITECTURE.md) for how
the layers fit together.

## Development commands

```bash
python -m pytest tests/                              # the test suite
python scripts/audit_message_keys.py                 # every used key is translated
python scripts/validate_content.py                   # lessons match the schema
python scripts/smoke_check.py                        # end-to-end engine checks
python -m compileall -q app scripts                  # syntax check
```

See [DEVELOPMENT.md](DEVELOPMENT.md) and [TESTING.md](TESTING.md).

## Accessibility

The application targets WCAG 2.1 AA principles for desktop software: operable
by keyboard, screen-reader compatible, no reliance on colour alone, resizable
text, and a high-contrast theme. Version 1.0.1 was tested with NVDA and a Braille
Emotion display on 13 and 14 December 2026; JAWS has not been tested. See
[ACCESSIBILITY.md](ACCESSIBILITY.md) for what has been verified, what has not,
and the manual test script.

## Licence and trial

Proprietary - see [LICENSE](LICENSE). BrailleBuddy runs fully for a 30-day
trial from the first launch. After that, lessons, practice and final exams
need a licence key from Iman Rammal (iman.rammal@gmail.com); progress, the
reference, Help, Settings and earned certificates stay available. Keys are
entered with Ctrl+F12 (Application > License and purchase). Keys are made with
the separate, private BrailleBuddy Key Generator, which is kept outside this
folder and never ships with the program.

## Acknowledgements

The bundled data is a starting point, not an authority. See
[BRAILLE_STANDARDS.md](BRAILLE_STANDARDS.md) for exactly which parts are
verified against a published source and which are placeholders, and for how to
replace them.

## Downloads

Download the latest public release, BrailleBuddy 1.0.3, from the
[Releases page](https://github.com/ihrammal/braille-buddy/releases/tag/v1.0.3).
Anyone can download the installer; BrailleBuddy runs as a 30-day trial and
is unlocked with a licence key from Iman Rammal.

Reference PDFs, teaching workbooks and audio stay local. The repository contains
application code, original lesson content and structured review records. See
[PROJECT_REVIEW.md](PROJECT_REVIEW.md) for current findings and next work.

### If Windows shows a warning

The installer is not yet digitally signed, so Windows SmartScreen may say
"Windows protected your PC". Check that you downloaded `BrailleBuddy-Setup-<version>.exe` from this
GitHub page, then choose **More info** and **Run anyway**. Setup needs
Windows 10 or 11 (64-bit) and does not need an administrator account.
If the file is blocked, right-click it, choose **Properties**, tick **Unblock**
and choose **OK**.

### إذا ظهر تحذير من Windows

المثبّت غير موقّع رقميًا بعد، لذلك قد يعرض Windows SmartScreen رسالة
«Windows protected your PC». تأكد من أنك نزّلت الملف `BrailleBuddy-Setup-<version>.exe` من صفحة GitHub
هذه، ثم اختر **More info** (مزيد من المعلومات) ثم **Run anyway** (تشغيل على أي حال).
يحتاج BrailleBuddy إلى Windows 10 أو 11 بنظام 64 بت، ولا يحتاج إلى حساب مسؤول.
إذا كان الملف محظورًا فانقر عليه بزر الفأرة الأيمن واختر **خصائص**، وحدد
**إلغاء الحظر** ثم اختر **موافق**.
