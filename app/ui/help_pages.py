"""Help as web pages, opened in the learner's own web browser.

A screen reader reads a web page best: the contents are real links, every
heading can be jumped to with H, and Enter on a link opens it.  So Enter on a
Help topic writes the help as a small set of pages (one per topic, plus a
contents page and the shortcut table) and opens the chosen one.

One file per topic, rather than one page with anchors, because Windows drops
the "#topic" part of a file address when it hands it to the browser.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

__all__ = ["write_help_pages", "CONTENTS_PAGE", "SHORTCUTS_PAGE"]

CONTENTS_PAGE = "index.html"
SHORTCUTS_PAGE = "shortcuts.html"

_STYLE = """
body { font-family: Segoe UI, Tahoma, Arial, sans-serif; font-size: 1.15em; line-height: 1.6;
       max-width: 46em; margin: 1.5em auto; padding: 0 1em; color: #111; background: #fff; }
a { color: #0645ad; }
a:focus { outline: 3px solid #000; }
nav ul { list-style: none; padding: 0; }
nav li { margin: .4em 0; }
table { border-collapse: collapse; }
th, td { border: 1px solid #666; padding: .3em .6em; text-align: start; vertical-align: top; }
@media (prefers-color-scheme: dark) { body { color: #eee; background: #111; } a { color: #8ab4f8; } }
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


def _page(title: str, body: str, *, language: str, rtl: bool) -> str:
    direction = "rtl" if rtl else "ltr"
    return (
        f'<!DOCTYPE html>\n<html lang="{html.escape(language)}" dir="{direction}">\n<head>\n'
        f'<meta charset="utf-8">\n<title>{html.escape(title)}</title>\n'
        f"<style>{_STYLE}</style>\n</head>\n<body>\n{body}\n</body>\n</html>\n"
    )


def _file_name(section_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", section_id).strip("-") or "topic"
    return f"{safe}.html"


def write_help_pages(document, folder: Path, tr, *, language: str, rtl: bool) -> dict[str, Path]:
    """Write every page of *document* into *folder*.

    Returns the path of each page by topic id, plus ``"__contents__"`` and
    ``"__shortcuts__"``.
    """
    folder.mkdir(parents=True, exist_ok=True)
    app_title = document.title or "BrailleBuddy"
    contents_title = tr("help.contents")
    shortcuts_title = tr("help.shortcuts")
    sections = list(document.sections)

    entries = [(section.id, section.heading, _file_name(section.id)) for section in sections]
    entries.append(("__shortcuts__", shortcuts_title, SHORTCUTS_PAGE))

    links = "".join(
        f'<li><a href="{name}">{html.escape(heading)}</a></li>' for _id, heading, name in entries
    )
    contents_body = (
        f"<h1>{html.escape(app_title)}</h1>\n"
        f'<nav aria-label="{html.escape(contents_title)}"><h2>{html.escape(contents_title)}</h2>'
        f"<ul>{links}</ul></nav>"
    )
    paths: dict[str, Path] = {}
    contents_path = folder / CONTENTS_PAGE
    contents_path.write_text(
        _page(f"{contents_title} - {app_title}", contents_body, language=language, rtl=rtl),
        encoding="utf-8",
    )
    paths["__contents__"] = contents_path

    back = f'<p><a href="{CONTENTS_PAGE}">{html.escape(tr("help.backToContents"))}</a></p>'

    def neighbours(index: int) -> str:
        parts = []
        if index > 0:
            _id, heading, name = entries[index - 1]
            parts.append(f'<a href="{name}">{html.escape(tr("help.previousTopic", topic=heading))}</a>')
        if index + 1 < len(entries):
            _id, heading, name = entries[index + 1]
            parts.append(f'<a href="{name}">{html.escape(tr("help.nextTopic", topic=heading))}</a>')
        return "<nav><p>" + " | ".join(parts) + "</p></nav>" if parts else ""

    for index, section in enumerate(sections):
        paragraphs = "".join(f"<p>{_linked(text)}</p>" for text in section.paragraphs)
        body = f"{back}\n<main><h1>{html.escape(section.heading)}</h1>\n{paragraphs}</main>\n{neighbours(index)}\n{back}"
        path = folder / entries[index][2]
        path.write_text(
            _page(f"{section.heading} - {app_title}", body, language=language, rtl=rtl),
            encoding="utf-8",
        )
        paths[section.id] = path

    # The shortcut table: one table per group, under the group's heading.
    groups: list[tuple[str, list]] = []
    for shortcut in document.shortcuts or ():
        if not groups or groups[-1][0] != shortcut.group:
            groups.append((shortcut.group, []))
        groups[-1][1].append(shortcut)
    keys_head = html.escape(tr("help.keys"))
    action_head = html.escape(tr("help.action"))
    tables = []
    for group, rows in groups:
        cells = "".join(
            f"<tr><td>{html.escape(row.keys)}</td><td>{html.escape(row.action)}</td></tr>" for row in rows
        )
        heading = f"<h2>{html.escape(group)}</h2>" if group else ""
        tables.append(
            f"{heading}<table><thead><tr><th scope=\"col\">{keys_head}</th>"
            f"<th scope=\"col\">{action_head}</th></tr></thead><tbody>{cells}</tbody></table>"
        )
    if not tables:
        tables.append(f"<p>{html.escape(tr('help.noShortcuts'))}</p>")
    body = f"{back}\n<main><h1>{html.escape(shortcuts_title)}</h1>\n{''.join(tables)}</main>\n{neighbours(len(entries) - 1)}\n{back}"
    shortcuts_path = folder / SHORTCUTS_PAGE
    shortcuts_path.write_text(
        _page(f"{shortcuts_title} - {app_title}", body, language=language, rtl=rtl), encoding="utf-8"
    )
    paths["__shortcuts__"] = shortcuts_path
    return paths
