"""Optional text to speech support."""

from __future__ import annotations

from .speech_service import Pyttsx3Backend, SilentBackend, SpeechBackend, SpeechService

__all__ = ["SpeechService", "SpeechBackend", "Pyttsx3Backend", "SilentBackend"]
