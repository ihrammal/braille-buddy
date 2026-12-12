"""Typed application settings.

A single declarative table describes every setting: its type, default, allowed
range and whether the UI should offer it.  Adding a setting is one line here
plus one translation string - no UI code needs to change.

The manager is Qt-free so it can be unit tested without a display, and it
notifies listeners instead of emitting Qt signals.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Final, Iterable, Literal

from app.database.repositories import SettingsRepository
from app.utils.errors import ConfigurationError
from app.utils.logging_setup import get_logger

__all__ = [
    "SettingSpec",
    "SettingKind",
    "SETTINGS",
    "SettingsManager",
    "INPUT_MODES",
    "THEMES",
]

_LOG = get_logger("settings")

SettingKind = Literal["string", "int", "float", "bool", "choice", "json"]

#: Braille input modes offered in Settings.
INPUT_MODES: Final[tuple[str, ...]] = ("keyboard", "six_key", "numeric_row", "perkins")
#: Visual themes.  ``system`` follows the Windows high-contrast setting.
THEMES: Final[tuple[str, ...]] = ("system", "light", "dark", "high_contrast")


@dataclass(frozen=True, slots=True)
class SettingSpec:
    """Declarative description of one setting."""

    key: str
    kind: SettingKind
    default: Any
    section: str
    label_key: str
    help_key: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()

    def coerce(self, value: Any) -> Any:
        """Validate and normalise a raw value.

        Raises:
            ConfigurationError: when the value cannot be used for this setting.
        """
        if self.kind == "bool":
            if isinstance(value, str):
                return value.strip().lower() in {"1", "true", "yes", "on"}
            return bool(value)
        if self.kind == "int":
            try:
                number = int(value)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(
                    f"Setting {self.key} must be a whole number", message_key="error.badSetting"
                ) from exc
            return self._clamp(number)
        if self.kind == "float":
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(
                    f"Setting {self.key} must be a number", message_key="error.badSetting"
                ) from exc
            return self._clamp(number)
        if self.kind == "choice":
            text = str(value)
            if self.choices and text not in self.choices:
                raise ConfigurationError(
                    f"Setting {self.key} does not accept {text!r}",
                    message_key="error.badSetting",
                    detail=f"allowed={list(self.choices)}",
                )
            return text
        if self.kind == "json":
            if isinstance(value, str):
                try:
                    return json.loads(value)
                except json.JSONDecodeError as exc:
                    raise ConfigurationError(
                        f"Setting {self.key} must be valid JSON", message_key="error.badSetting"
                    ) from exc
            return value
        return str(value)

    def _clamp(self, number: float) -> float:
        if self.minimum is not None and number < self.minimum:
            number = self.minimum
        if self.maximum is not None and number > self.maximum:
            number = self.maximum
        return int(number) if self.kind == "int" else float(number)

    def is_valid(self, value: Any) -> bool:
        """Whether *value* would be accepted by :meth:`coerce`."""
        try:
            self.coerce(value)
        except ConfigurationError:
            return False
        return True


#: The complete settings table, grouped by Settings-screen section.
SETTINGS: Final[tuple[SettingSpec, ...]] = (
    # ------------------------------------------------------------- interface
    SettingSpec("ui_language", "choice", "en", "interface", "settings.uiLanguage", minimum=None, choices=()),
    SettingSpec("font_size", "int", 12, "interface", "settings.fontSize", "settings.fontSizeHelp", 9, 28),
    SettingSpec("high_contrast", "bool", False, "interface", "settings.highContrast"),
    SettingSpec("theme", "choice", "system", "interface", "settings.theme", choices=THEMES),
    SettingSpec("braille_font_size", "int", 16, "interface", "settings.brailleFontSize", minimum=10, maximum=40),
    SettingSpec("reduced_motion", "bool", True, "interface", "settings.reducedMotion"),
    SettingSpec("show_welcome_message", "bool", True, "interface", "settings.showWelcome"),
    SettingSpec("show_exit_message", "bool", True, "interface", "settings.showExit"),
    SettingSpec("check_updates_automatically", "bool", True, "interface", "settings.autoUpdates"),
    # -------------------------------------------------------------- learning
    SettingSpec("learning_language", "choice", "en", "learning", "settings.learningLanguage", choices=()),
    SettingSpec("learning_category", "choice", "grade1", "learning", "settings.defaultLevel", choices=()),
    SettingSpec("random_exercises", "bool", False, "learning", "settings.randomExercises"),
    SettingSpec("auto_progression", "bool", True, "learning", "settings.autoProgression"),
    SettingSpec("daily_goal_minutes", "int", 15, "learning", "settings.dailyGoal", minimum=1, maximum=240),
    SettingSpec("timed_practice", "bool", False, "learning", "settings.timedPractice"),
    # ----------------------------------------------------------------- input
    SettingSpec("braille_input_mode", "choice", "keyboard", "input", "settings.inputMode", choices=INPUT_MODES),
    SettingSpec("dot_key_map", "json", {}, "input", "settings.dotKeyMap"),
    SettingSpec("input_separator", "choice", "space", "input", "settings.inputSeparator", choices=("space", "enter", "both")),
    SettingSpec("auto_advance", "bool", True, "input", "settings.autoAdvance"),
    # ---------------------------------------------------------------- speech
    SettingSpec("speech_enabled", "bool", False, "speech", "settings.speechEnabled"),
    SettingSpec("speech_rate", "int", 175, "speech", "settings.speechRate", minimum=60, maximum=450),
    SettingSpec("speech_volume", "int", 100, "speech", "settings.speechVolume", minimum=0, maximum=100),
    SettingSpec("speech_repeat_instruction", "bool", True, "speech", "settings.speechRepeat"),
    # --------------------------------------------------------- accessibility
    SettingSpec("confirm_leave_lesson", "bool", True, "accessibility", "settings.confirmLeave"),
    SettingSpec("focus_on_screen_change", "bool", True, "accessibility", "settings.focusOnChange"),
    SettingSpec("screen_reader_compat", "bool", True, "accessibility", "settings.screenReaderCompat"),
    SettingSpec("announce_exercise_number", "bool", True, "accessibility", "settings.announceExerciseNumber"),
    SettingSpec("show_dot_numbers", "bool", True, "accessibility", "settings.showDotNumbers"),
    # ------------------------------------------------------------------ data
    SettingSpec("first_run_complete", "bool", False, "data", "settings.firstRun"),
)

_BY_KEY: Final[dict[str, SettingSpec]] = {spec.key: spec for spec in SETTINGS}


def spec_for(key: str) -> SettingSpec:
    """Return the specification of *key*.

    Raises:
        ConfigurationError: for an unknown key.
    """
    try:
        return _BY_KEY[key]
    except KeyError as exc:
        raise ConfigurationError(
            f"Unknown setting: {key}", message_key="error.badSetting", detail=str(sorted(_BY_KEY))
        ) from exc


class SettingsManager:
    """Read/write access to persisted settings with change notification."""

    def __init__(self, repository: SettingsRepository) -> None:
        self._repo = repository
        self._cache: dict[str, Any] = {}
        self._listeners: list[Callable[[str, Any], None]] = []
        self._loading = True
        self.reload()
        self._loading = False

    # ------------------------------------------------------------------ read
    def get(self, key: str, default: Any = None) -> Any:
        """Return a setting value, falling back to the declared default."""
        spec = _BY_KEY.get(key)
        if spec is None:
            if default is not None:
                return default
            raise ConfigurationError(f"Unknown setting: {key}", message_key="error.badSetting")
        if key in self._cache:
            return self._cache[key]
        stored = self._repo.get(key, None)
        if stored is None:
            return spec.default
        try:
            value = spec.coerce(stored)
        except ConfigurationError:
            _LOG.warning("Setting %s has an invalid stored value; using the default", key)
            return spec.default
        self._cache[key] = value
        return value

    def __getitem__(self, key: str) -> Any:
        return self.get(key)

    def all(self) -> dict[str, Any]:
        """Every setting with its current value."""
        return {spec.key: self.get(spec.key) for spec in SETTINGS}

    def by_section(self, section: str) -> dict[str, Any]:
        """Settings belonging to one Settings-screen section."""
        return {spec.key: self.get(spec.key) for spec in SETTINGS if spec.section == section}

    def sections(self) -> list[str]:
        """Section identifiers in display order."""
        seen: list[str] = []
        for spec in SETTINGS:
            if spec.section not in seen:
                seen.append(spec.section)
        return seen

    def specs(self, section: str | None = None) -> tuple[SettingSpec, ...]:
        """Setting specifications, optionally filtered by section."""
        if section is None:
            return SETTINGS
        return tuple(spec for spec in SETTINGS if spec.section == section)

    # ----------------------------------------------------------------- write
    def set(self, key: str, value: Any, *, notify: bool = True) -> Any:
        """Validate, persist and return a new value."""
        spec = spec_for(key)
        coerced = spec.coerce(value)
        previous = self._cache.get(key, spec.default)
        self._cache[key] = coerced
        self._repo.set(key, coerced, spec.kind)
        if notify and not self._loading and previous != coerced:
            self._notify(key, coerced)
        return coerced

    def update(self, values: dict[str, Any], *, notify: bool = True) -> None:
        """Apply several settings at once, notifying once per changed key."""
        for key, value in values.items():
            self.set(key, value, notify=notify)

    # -------------------------------------------------------- internal storage
    def put_internal(self, key: str, value: Any, kind: str = "json") -> None:
        """Store a bookkeeping value under a key that is not a user setting.

        The progress tracker caches the symbol list of every lesson so coverage
        can be computed honestly even for a partially answered lesson.  Those
        keys are derived from lesson ids, so they cannot be declared in
        :data:`SETTINGS` and must not go through :meth:`set`, which validates
        against the table and notifies subscribers.
        """
        self._repo.set(key, value, kind)

    def get_internal(self, key: str, default: Any = None) -> Any:
        """Read a value written by :meth:`put_internal`."""
        stored = self._repo.get(key, None)
        return default if stored is None else stored

    def remove_internal(self, key: str) -> None:
        """Delete a value written by :meth:`put_internal`, if it is there."""
        self._repo.remove(key)

    def reset(self, keys: Iterable[str] | None = None) -> None:
        """Restore defaults for *keys* (or all settings) and persist them."""
        targets = list(keys) if keys else [spec.key for spec in SETTINGS]
        for key in targets:
            spec = spec_for(key)
            self._cache[key] = spec.default
            self._repo.set(key, spec.default, spec.kind)
        if not self._loading:
            for key in targets:
                self._notify(key, self._cache[key])

    def reload(self) -> None:
        """Re-read every setting from the database."""
        self._loading = True
        self._cache.clear()
        self._loading = False

    def reset_all_storage(self) -> None:
        """Delete the settings table (used by Data > Reset)."""
        self._repo.clear()
        self.reload()

    # -------------------------------------------------------------- listeners
    def subscribe(self, callback: Callable[[str, Any], None]) -> Callable[[], None]:
        """Register a change listener; returns a function that removes it."""
        self._listeners.append(callback)

        def _unsubscribe() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return _unsubscribe

    def _notify(self, key: str, value: Any) -> None:
        for callback in list(self._listeners):
            try:
                callback(key, value)
            except Exception:  # pragma: no cover - a bad listener must not break settings
                _LOG.exception("Settings listener failed for %s", key)
