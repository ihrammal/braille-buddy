"""Bounded, read-only GitHub update checks outside the UI thread."""
from __future__ import annotations

import json
import logging
import re
from urllib.request import Request, urlopen

from PySide6.QtCore import QThread, Signal

GITHUB_REPOSITORY = "ihrammal/braille-buddy"
RELEASES_URL = f"https://github.com/{GITHUB_REPOSITORY}/releases"
API_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases?per_page=20"


def version_tuple(value: str) -> tuple[int, int, int, int] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?", value)
    if not match:
        return None
    major, minor, patch, build = match.groups()
    return (int(major), int(minor), int(patch), int(build or 0))


def newer_release(payload: dict, current: str) -> str | None:
    if payload.get("draft"):
        return None
    tag = payload.get("tag_name", "")
    remote, local = version_tuple(tag), version_tuple(current)
    return tag if remote and local and remote > local else None


class UpdateCheck(QThread):
    available = Signal(str)
    #: No newer release was found (used to answer a check the learner asked for).
    up_to_date = Signal()
    #: The release list could not be read; the program carries on offline.
    failed = Signal()

    def __init__(self, current: str, parent=None):
        super().__init__(parent)
        self.current = current

    def run(self) -> None:
        if not API_URL or not RELEASES_URL:
            return
        try:
            request = Request(API_URL, headers={"Accept": "application/vnd.github+json", "User-Agent": "BrailleBuddy"})
            with urlopen(request, timeout=8) as response:
                payload = json.loads(response.read(256_000))
            if not isinstance(payload, list):
                self.failed.emit()
                return
            tags = [tag for release in payload if isinstance(release, dict)
                    if (tag := newer_release(release, self.current))]
            if tags:
                self.available.emit(max(tags, key=version_tuple))
            else:
                self.up_to_date.emit()
        except Exception:
            logging.getLogger("braillebuddy.updates").info("Update check unavailable; continuing offline")
            self.failed.emit()
