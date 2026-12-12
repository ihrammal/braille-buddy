"""Configuration layer: filesystem layout, localisation, app-wide constants."""

from __future__ import annotations

from .app_config import AppConfig, get_config
from .i18n import Translator, get_translator, set_translator
from .paths import AppPaths, get_paths

__all__ = [
    "AppConfig",
    "get_config",
    "Translator",
    "get_translator",
    "set_translator",
    "AppPaths",
    "get_paths",
]
