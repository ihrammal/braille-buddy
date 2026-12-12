"""Help as web pages in the learner's own browser, laid out like TextBridge's help.

Every page has the same frame, so a screen reader user always knows where
things are:

- a "Skip to content" link, then a header with the program name and a link
  to the same page in the other language (English / Arabic);
- the list of every help topic as links, the current one marked;
- the topic itself under one level-1 heading;
- a footer with the author.

Keyboard shortcuts are tables, one per group, the key first and then what it
does.  Each topic is its own file, because Windows drops the "#part" of a file
address when it hands it to the browser.  Both languages are written each
time, so the language link always works.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

__all__ = ["write_help_pages", "CONTENTS_PAGE", "SHORTCUTS_PAGE", "LANGUAGES"]

CONTENTS_PAGE = "index.html"
SHORTCUTS_PAGE = "shortcuts.html"
LANGUAGES = ("en", "ar")

# The same style sheet as TextBridge's help: system colours, so dark mode and
# Windows high contrast are followed, clear focus, wide readable lines.
CSS = """:root { color-scheme: light dark; font: 112.5%/1.7 "Segoe UI", Arial, sans-serif; }
* { box-sizing: border-box; }
body { margin: 0 auto; padding: 1.25rem; max-width: 68rem; background: Canvas; color: CanvasText; }
a { color: LinkText; text-decoration: underline; text-underline-offset: .15em; }
a:focus-visible { outline: .2rem solid currentColor; outline-offset: .2rem; }
.skip { display: inline-block; margin-block-end: .5rem; }
header, nav, footer { border-block-end: 1px solid currentColor; padding-block: .6rem; }
nav ul { display: flex; flex-wrap: wrap; gap: .5rem 1.5rem; padding-inline-start: 1.25rem; }
nav [aria-current="page"] { font-weight: bold; }
main { padding-block: .5rem 1.5rem; }
h1 { line-height: 1.3; } h2 { margin-block-start: 1.8rem; line-height: 1.4; }
p, li { overflow-wrap: anywhere; } li { margin-block: .35rem; }
kbd, code { direction: ltr; unicode-bidi: isolate; font: .95em Consolas, monospace; }
kbd { border: 1px solid currentColor; border-radius: .2rem; padding: .05em .3em; white-space: nowrap; }
.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; margin-block: 1rem; }
caption { font-weight: bold; text-align: start; margin-block-end: .5rem; }
th, td { border: 1px solid currentColor; padding: .6rem; text-align: start; vertical-align: top; }
th:first-child, td:first-child { min-width: 9rem; }
@media print { nav, .skip, .language { display: none; } body { max-width: none; font-size: 11pt; } }
"""


def _linked(text: str) -> str:
    """Escape *text*; web and email addresses become links."""
    escaped = html.escape(text)
    escaped = re.sub(
        r"(https?://[^\s<]+[^\s<.,;:)])",
        lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>',
        escaped,
    )
    return re.sub(
        r"\b([\w.+-]+@[\w-]+\.[\w.]+[\w])\b",
        lambda m: f'<a href="mailto:{m.group(1)}">{m.group(1)}</a>',
        escaped,
    )


def _file_name(section_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", section_id).strip("-") or "topic"
    return f"{safe}.html"


def _frame(language: str, tr, other_tr, file_name: str, title: str, nav, main: str) -> str:
    other = "ar" if language == "en" else "en"
    direction = "rtl" if language == "ar" else "ltr"
    app = html.escape(tr("app.title"))
    current = ' aria-current="page"'
    links = "\n".join(
        f'<li><a href="{name}"{current if name == file_name else ""}>{html.escape(label)}</a></li>'
        for name, label in nav
    )
    return (
        f'<!doctype html>\n<html lang="{language}" dir="{direction}">\n<head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{html.escape(title)} — {app}</title><link rel="stylesheet" href="../help.css"></head>\n'
        f'<body><a class="skip" href="#main">{html.escape(tr("help.skip"))}</a>\n'
        f'<header><p><strong>{app}</strong> — {html.escape(tr("help.offline"))}</p>'
        f'<p class="language"><a href="../{other}/{file_name}" lang="{other}" hreflang="{other}">'
        f'{html.escape(other_tr("help.thisPageOther"))}</a></p></header>\n'
        f'<nav aria-label="{html.escape(tr("help.topicsNav"))}"><ul>{links}</ul></nav>\n'
        f'<main id="main" tabindex="-1"><h1>{html.escape(title)}</h1>\n{main}\n</main>'
        f'<footer><p>{html.escape(tr("help.footer"))}</p></footer></body></html>\n'
    )


def _write_language(root: Path, language: str, document, tr, other_tr) -> dict[str, Path]:
    folder = root / language
    folder.mkdir(parents=True, exist_ok=True)
    sections = list(document.sections) if document is not None else []
    shortcuts_title = tr("help.shortcuts")
    nav = [(CONTENTS_PAGE, tr("help.contentsPage"))]
    nav += [(_file_name(s.id), s.heading) for s in sections]
    nav.append((SHORTCUTS_PAGE, shortcuts_title))

    paths: dict[str, Path] = {}
    items = "".join(f'<li><a href="{name}">{html.escape(label)}</a></li>' for name, label in nav[1:])
    intro = f"<p>{html.escape(tr('help.contentsIntro'))}</p>\n<ul>{items}</ul>"
    title = document.title if document is not None and document.title else tr("help.contents")
    path = folder / CONTENTS_PAGE
    path.write_text(_frame(language, tr, other_tr, CONTENTS_PAGE, title, nav, intro), encoding="utf-8")
    paths["__contents__"] = path

    for section in sections:
        body = "\n".join(f"<p>{_linked(text)}</p>" for text in section.paragraphs)
        name = _file_name(section.id)
        path = folder / name
        path.write_text(_frame(language, tr, other_tr, name, section.heading, nav, body), encoding="utf-8")
        paths[section.id] = path

    groups: list[tuple[str, list]] = []
    for shortcut in (document.shortcuts if document is not None else ()) or ():
        if not groups or groups[-1][0] != shortcut.group:
            groups.append((shortcut.group, []))
        groups[-1][1].append(shortcut)
    keys_head = html.escape(tr("help.keys"))
    action_head = html.escape(tr("help.action"))
    tables = []
    for index, (group, rows) in enumerate(groups, 1):
        caption = html.escape(group or shortcuts_title)
        cells = "\n".join(
            f'<tr><th scope="row"><kbd>{html.escape(row.keys)}</kbd></th><td>{html.escape(row.action)}</td></tr>'
            for row in rows
        )
        tables.append(
            f'<h2 id="group-{index}">{caption}</h2><div class="table-wrap"><table><caption>{caption}</caption>'
            f'<thead><tr><th scope="col">{keys_head}</th><th scope="col">{action_head}</th></tr></thead>'
            f"<tbody>{cells}</tbody></table></div>"
        )
    if not tables:
        tables.append(f"<p>{html.escape(tr('help.noShortcuts'))}</p>")
    path = folder / SHORTCUTS_PAGE
    path.write_text(
        _frame(language, tr, other_tr, SHORTCUTS_PAGE, shortcuts_title, nav, "\n".join(tables)),
        encoding="utf-8",
    )
    paths["__shortcuts__"] = path
    return paths


def write_help_pages(root: Path, language: str) -> dict[str, Path]:
    """Write the help pages of both languages under *root*.

    Returns the path of each page of *language* by topic id, plus
    ``"__contents__"`` and ``"__shortcuts__"``.
    """
    from app.config.i18n import _load_locale
    from app.lessons.help_content import get_help_library

    root.mkdir(parents=True, exist_ok=True)
    (root / "help.css").write_text(CSS, encoding="utf-8")
    library = get_help_library()
    translators = {code: _load_locale(code) for code in LANGUAGES}
    wanted = language if language in LANGUAGES else "en"
    result: dict[str, Path] = {}
    for code in LANGUAGES:
        other = "ar" if code == "en" else "en"
        paths = _write_language(root, code, library.load(code), translators[code].tr, translators[other].tr)
        if code == wanted:
            result = paths
    return result
