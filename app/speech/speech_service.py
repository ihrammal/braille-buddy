"""Text to speech.

Speech is optional in two ways: the learner can switch it off, and the machine
may have no usable engine at all.  Both cases have to look the same to the rest
of the application, so every entry point is safe to call and
:attr:`SpeechService.available` reports whether anything will actually be
spoken.
"""

from __future__ import annotations

import threading
from typing import Protocol

from app.utils.errors import SpeechError
from app.utils.logging_setup import get_logger

__all__ = ["SpeechService", "SpeechBackend", "Pyttsx3Backend", "SilentBackend"]

_LOG = get_logger("speech")


class SpeechBackend(Protocol):
    """The small surface :class:`SpeechService` needs from an engine."""

    available: bool

    def speak(self, text: str, *, rate: int, volume: int) -> None: ...

    def stop(self) -> None: ...


class SilentBackend:
    """Used when speech is switched off or no engine is installed."""

    available = False

    def speak(self, text: str, *, rate: int, volume: int) -> None:
        return None

    def stop(self) -> None:
        return None


class Pyttsx3Backend:
    """Drive ``pyttsx3`` off the GUI thread.

    ``pyttsx3`` is not thread safe and its ``runAndWait`` loop blocks, so the
    work happens on a daemon thread and the GUI stays responsive while a
    sentence is being read.
    """

    available = True

    def __init__(self) -> None:
        self._engine = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def _ensure_engine(self):
        if self._engine is not None:
            return self._engine
        try:
            import pyttsx3
        except ImportError as exc:
            raise SpeechError(
                "pyttsx3 is not installed",
                message_key="speech.unavailable",
                detail=str(exc),
            ) from exc
        try:
            self._engine = pyttsx3.init()
        except Exception as exc:
            raise SpeechError(
                "No text to speech engine is available",
                message_key="speech.unavailable",
                detail=str(exc),
            ) from exc
        return self._engine

    def speak(self, text: str, *, rate: int, volume: int) -> None:
        engine = self._ensure_engine()
        self.stop()
        self._stop.clear()

        def run() -> None:
            try:
                engine.setProperty("rate", rate)
                engine.setProperty("volume", volume / 100.0)
                engine.say(text)
                engine.runAndWait()
            except Exception:  # pragma: no cover - depends on the OS engine
                _LOG.exception("Text to speech failed while reading %r", text)
            finally:
                self._stop.set()

        self._thread = threading.Thread(target=run, name="tts", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        engine = self._engine
        if engine is None:
            return
        try:
            engine.stop()
        except Exception:  # pragma: no cover - depends on the OS engine
            _LOG.debug("Speech engine refused to stop", exc_info=True)


class SpeechService:
    """The application's view of speech.

    The service owns the settings that govern speech, so a screen can simply
    call :meth:`say` and let the learner's preferences decide what happens.
    """

    def __init__(self, settings=None, backend: SpeechBackend | None = None) -> None:
        self._settings = settings
        self._backend: SpeechBackend = backend if backend is not None else SilentBackend()

    @property
    def available(self) -> bool:
        """Whether a speech engine is present and switched on."""
        return bool(self._backend.available and self.enabled)

    @property
    def enabled(self) -> bool:
        """Whether the learner has speech switched on."""
        if self._settings is None:
            return True
        return bool(self._settings.get("speech_enabled", False))

    @property
    def rate(self) -> int:
        if self._settings is None:
            return 175
        return int(self._settings.get("speech_rate", 175))

    @property
    def volume(self) -> int:
        if self._settings is None:
            return 100
        return int(self._settings.get("speech_volume", 100))

    def use_default_backend(self) -> None:
        """Switch to the real engine, falling back to silence when absent."""
        try:
            backend = Pyttsx3Backend()
            backend._ensure_engine()
        except SpeechError:
            _LOG.info("Continuing without speech: no usable engine")
            self._backend = SilentBackend()
        else:
            self._backend = backend

    def say(self, text: str) -> None:
        """Speak *text* if speech is available, otherwise do nothing."""
        cleaned = " ".join(str(text or "").split())
        if not cleaned:
            return
        if not self.available:
            return
        try:
            self._backend.speak(cleaned, rate=self.rate, volume=self.volume)
        except SpeechError:
            _LOG.warning("Speech unavailable while reading %r", cleaned)

    def stop(self) -> None:
        """Stop whatever is being spoken."""
        self._backend.stop()
