"""Trial period and licence state for BrailleBuddy.

Three states:

* ``trial``        -- everything works for :data:`TRIAL_DAYS` days, counted from
                      the first time the program is opened.  No key is needed.
* ``trial_ended``  -- lessons, practice and final exams are locked.  Progress,
                      the Braille reference, Settings, Help and the download of
                      certificates already earned stay available, and nothing
                      the learner did is deleted.
* ``licensed``     -- a valid key from Iman Rammal has been entered.

The trial start date is kept in two places, a file in the learner's data
folder and the current user's registry, and the earlier date wins, so deleting
one of them does not restart the trial.  A clock moved back further than
:data:`CLOCK_TOLERANCE_DAYS` before the last day the program was used ends
the trial early.

A licence problem must never crash the program or lose work: every read is
defensive, and the state is only checked when a locked activity is *started*,
never in the middle of a lesson or an exam.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from . import keys

log = logging.getLogger("braillebuddy.licensing")

TRIAL_DAYS = 30
#: A clock may drift or a time zone change; anything further back than this
#: is treated as the clock having been moved to extend the trial.
CLOCK_TOLERANCE_DAYS = 2
#: From this many days before the end, the program reminds the learner once a day.
REMINDER_DAYS = 7

CONTACT_NAME = "Iman Rammal"
CONTACT_EMAIL = "iman.rammal@gmail.com"

REGISTRY_PATH = r"Software\Iman Rammal\BrailleBuddy\License"
LICENSE_FILE = "license.json"

STATE_TRIAL = "trial"
STATE_TRIAL_ENDED = "trial_ended"
STATE_LICENSED = "licensed"

__all__ = [
    "LicenseManager", "LicenseStatus", "TRIAL_DAYS", "CONTACT_EMAIL", "CONTACT_NAME",
    "STATE_TRIAL", "STATE_TRIAL_ENDED", "STATE_LICENSED",
]


def _parse_date(text) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None


class LicenseStatus(dict):
    """``state, name, type, expires, serial, days_left, problem``."""

    @property
    def state(self) -> str:
        return self["state"]

    @property
    def unlocked(self) -> bool:
        return self["state"] in (STATE_TRIAL, STATE_LICENSED)


class _Registry:
    """The current user's registry, or nothing where there is none."""

    def __init__(self, path: str) -> None:
        self.path = path

    def get(self, name: str) -> str:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.path) as key:
                value, _kind = winreg.QueryValueEx(key, name)
                return str(value or "")
        except Exception:  # noqa: BLE001 - missing key or no registry
            return ""

    def set(self, name: str, value: str) -> None:
        try:
            import winreg

            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.path) as key:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, str(value))
        except Exception:  # noqa: BLE001 - the file copy still works
            pass

    def delete(self, name: str) -> None:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except Exception:  # noqa: BLE001 - nothing to delete
            pass


class _MemoryRegistry:
    """A stand-in registry used by tests and on systems without one."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, name: str) -> str:
        return self.values.get(name, "")

    def set(self, name: str, value: str) -> None:
        self.values[name] = str(value)

    def delete(self, name: str) -> None:
        self.values.pop(name, None)


class LicenseManager:
    """Reads and writes the trial and licence records for one Windows user."""

    def __init__(self, data_dir: Path | str, *, use_registry: bool = True,
                 today: Callable[[], _dt.date] | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.registry = _Registry(REGISTRY_PATH) if use_registry else _MemoryRegistry()
        self._today = today or _dt.date.today

    # ---------------------------------------------------------------- storage
    @property
    def path(self) -> Path:
        return self.data_dir / LICENSE_FILE

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:
            log.error("licence data could not be saved: %s", exc)

    def _update(self, **values) -> None:
        data = self._read()
        for name, value in values.items():
            if value is None:
                data.pop(name, None)
            else:
                data[name] = value
        self._write(data)

    # ------------------------------------------------------------------ trial
    def _trial_dates(self) -> tuple[_dt.date | None, _dt.date | None]:
        data = self._read()
        starts = [d for d in (_parse_date(data.get("trial_started")),
                              _parse_date(self.registry.get("TrialStarted"))) if d]
        seen = [d for d in (_parse_date(data.get("last_seen")),
                            _parse_date(self.registry.get("LastSeen"))) if d]
        return (min(starts) if starts else None), (max(seen) if seen else None)

    def ensure_trial_started(self) -> None:
        """Start the trial the first time the program is opened.

        If only one of the two records survives (the data folder was deleted,
        say), the surviving date is copied back rather than a new trial begun.
        """
        started, _seen = self._trial_dates()
        day = (started or self._today()).isoformat()
        if self._read().get("trial_started") != day:
            self._update(trial_started=day)
        if self.registry.get("TrialStarted") != day:
            self.registry.set("TrialStarted", day)
        self._touch_last_seen()

    def _touch_last_seen(self) -> None:
        today = self._today()
        _started, seen = self._trial_dates()
        if seen is not None and seen >= today:
            return
        self._update(last_seen=today.isoformat())
        self.registry.set("LastSeen", today.isoformat())

    def trial_days_left(self) -> int:
        """Whole days of trial left, 0 when it has ended."""
        started, seen = self._trial_dates()
        if started is None:
            return TRIAL_DAYS
        today = self._today()
        tolerance = _dt.timedelta(days=CLOCK_TOLERANCE_DAYS)
        if seen is not None and today < seen - tolerance:
            return 0  # the clock was moved back
        if today < started - tolerance:
            return 0
        used = max(0, (today - started).days)
        return max(0, TRIAL_DAYS - used)

    # ---------------------------------------------------------------- licence
    def stored_key(self) -> str:
        return str(self._read().get("key") or "") or self.registry.get("LicenseKey")

    def activate(self, key: str) -> dict:
        """Check and save *key*; returns its contents or raises LicenseError."""
        info = keys.parse_key(key, today=self._today())
        clean = keys.normalise(key)
        self._update(key=clean)
        self.registry.set("LicenseKey", clean)
        return info

    def deactivate(self) -> None:
        """Remove the licence from this computer (the trial record is kept)."""
        self._update(key=None)
        self.registry.delete("LicenseKey")

    # ----------------------------------------------------------------- status
    def status(self) -> LicenseStatus:
        result = LicenseStatus(state=STATE_TRIAL, name="", type="", expires=None,
                               serial=0, days_left=0, problem="")
        try:
            key = self.stored_key()
            if key:
                try:
                    info = keys.parse_key(key, today=self._today())
                    result.update(state=STATE_LICENSED, name=info["name"], type=info["type"],
                                  expires=info["expires"], serial=info["serial"])
                    return result
                except keys.LicenseError as exc:
                    result["problem"] = exc.code
            left = self.trial_days_left()
            result["days_left"] = left
            result["state"] = STATE_TRIAL if left > 0 else STATE_TRIAL_ENDED
        except Exception:  # noqa: BLE001 - a licence problem must never crash the app
            log.exception("licence status could not be read")
            result["state"] = STATE_TRIAL_ENDED
        return result

    def is_unlocked(self) -> bool:
        return self.status().unlocked

    def should_remind_today(self) -> bool:
        """True once a day during the last :data:`REMINDER_DAYS` of the trial."""
        status = self.status()
        if status.state != STATE_TRIAL or status["days_left"] > REMINDER_DAYS:
            return False
        today = self._today().isoformat()
        if self._read().get("last_reminder") == today:
            return False
        self._update(last_reminder=today)
        return True

    # --------------------------------------------------------------- purchase
    @staticmethod
    def purchase_mailto(language: str = "en") -> str:
        """An email draft to Iman Rammal asking to buy BrailleBuddy."""
        if language == "ar":
            subject = "طلب شراء BrailleBuddy"
            body = "مرحبًا، أرغب في شراء ترخيص BrailleBuddy.\nالاسم الذي يظهر في الترخيص: "
        else:
            subject = "Buying BrailleBuddy"
            body = "Hello, I would like to buy a BrailleBuddy licence.\nName to show on the licence: "
        return "mailto:%s?subject=%s&body=%s" % (CONTACT_EMAIL, quote(subject), quote(body))
