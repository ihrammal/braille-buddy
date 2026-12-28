"""Bounded, read-only GitHub update checks and SHA-256-verified downloads."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from PySide6.QtCore import QThread, Signal

GITHUB_REPOSITORY = "ihrammal/braille-buddy"
RELEASES_URL = f"https://github.com/{GITHUB_REPOSITORY}/releases"
API_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"

_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


@dataclass(frozen=True)
class UpdateInfo:
    tag: str
    version: str
    notes: str = ""
    download_url: str = ""
    sha256: str = ""
    size: int = 0
    page_url: str = RELEASES_URL

    @property
    def can_verify(self) -> bool:
        return bool(self.download_url and _SHA256.match(self.sha256 or ""))


def version_tuple(value: str) -> tuple[int, int, int, int] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?", value)
    if not match:
        return None
    major, minor, patch, build = match.groups()
    return (int(major), int(minor), int(patch), int(build or 0))


def _require_https(url: str) -> str:
    parsed = urlparse(str(url))
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError("Update URL must use HTTPS.")
    return str(url)


def newer_release(payload: dict, current: str) -> str | None:
    if payload.get("draft") or payload.get("prerelease"):
        return None
    tag = payload.get("tag_name", "")
    remote, local = version_tuple(tag), version_tuple(current)
    return tag if remote and local and remote > local else None


def parse_release(payload: dict, current: str) -> UpdateInfo | None:
    tag = newer_release(payload, current)
    if not tag:
        return None
    assets = payload.get("assets") if isinstance(payload.get("assets"), list) else []
    preferred: UpdateInfo | None = None
    fallback: UpdateInfo | None = None
    page_url = str(payload.get("html_url") or RELEASES_URL)
    notes = str(payload.get("body") or "").strip()
    version = tag.lstrip("vV")
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").lower()
        url = str(asset.get("browser_download_url") or "")
        if not url or not name.endswith(".exe") or "_qa" in name:
            continue
        try:
            url = _require_https(url)
        except ValueError:
            continue
        digest = str(asset.get("digest") or asset.get("sha256") or "")
        digest = digest.lower().replace("sha256:", "").strip()
        size = int(asset.get("size") or 0)
        candidate = UpdateInfo(
            tag=tag,
            version=version,
            notes=notes,
            download_url=url,
            sha256=digest if _SHA256.match(digest) else "",
            size=size,
            page_url=page_url,
        )
        if "braillebuddy" in name:
            preferred = preferred or candidate
        else:
            fallback = fallback or candidate
    return preferred or fallback or UpdateInfo(tag=tag, version=version, notes=notes, page_url=page_url)


def download_update(info: UpdateInfo, destination: Path, timeout: float = 300.0) -> Path:
    """Stream an HTTPS installer to disk and verify its published SHA-256."""
    if not info.can_verify:
        raise ValueError("This update does not publish a SHA-256 fingerprint.")
    url = _require_https(info.download_url)
    destination = Path(destination)
    expected = info.sha256.lower()
    temporary = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.sha256()
    total = 0
    request = Request(url, headers={"User-Agent": "BrailleBuddy"})
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(request, timeout=timeout) as response, temporary.open("wb") as stream:
            status = int(getattr(response, "status", 200))
            if status != 200:
                raise RuntimeError(f"Update download returned HTTP {status}.")
            while chunk := response.read(1024 * 1024):
                digest.update(chunk)
                stream.write(chunk)
                total += len(chunk)
    except (HTTPError, URLError, TimeoutError, OSError, RuntimeError):
        temporary.unlink(missing_ok=True)
        raise
    if total == 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("The downloaded update was empty.")
    if digest.hexdigest() != expected:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("The downloaded update did not match its SHA-256 fingerprint.")
    os.replace(temporary, destination)
    return destination


def launch_installer(
    path: Path,
    *,
    silent: bool = False,
    relaunch: bool = False,
    log_path: Path | None = None,
) -> None:
    """Launch a verified installer, silently and with auto-relaunch when requested."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    if not silent:
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    args = [
        str(path),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CLOSEAPPLICATIONS",
    ]
    if log_path is not None:
        log_path = Path(log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        args.append(f"/LOG={log_path}")
    if relaunch:
        args.append("/RELAUNCH=1")
    creationflags = 0
    if os.name == "nt":
        creationflags = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
    subprocess.Popen(args, cwd=str(path.parent), close_fds=True, creationflags=creationflags)


class UpdateCheck(QThread):
    available = Signal(str)
    update_found = Signal(object)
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
            candidates: list[UpdateInfo] = []
            if isinstance(payload, dict):
                info = parse_release(payload, self.current)
                if info is not None:
                    candidates.append(info)
            elif isinstance(payload, list):
                for release in payload:
                    if isinstance(release, dict):
                        info = parse_release(release, self.current)
                        if info is not None:
                            candidates.append(info)
            else:
                self.failed.emit()
                return
            if candidates:
                best = max(candidates, key=lambda item: version_tuple(item.tag) or (0, 0, 0, 0))
                self.available.emit(best.tag)
                self.update_found.emit(best)
            else:
                self.up_to_date.emit()
        except Exception:
            logging.getLogger("braillebuddy.updates").info("Update check unavailable; continuing offline")
            self.failed.emit()


class UpdateDownload(QThread):
    downloaded = Signal(str)
    failed = Signal(str)

    def __init__(self, info: UpdateInfo, destination: Path, parent=None):
        super().__init__(parent)
        self.info = info
        self.destination = Path(destination)

    def run(self) -> None:
        try:
            path = download_update(self.info, self.destination)
            self.downloaded.emit(str(path))
        except Exception as error:
            logging.getLogger("braillebuddy.updates").info("Update download failed: %s", error)
            self.failed.emit(str(error))
