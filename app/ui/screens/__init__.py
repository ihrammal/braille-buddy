"""Screens that make up the application window."""

from __future__ import annotations

from .base import Screen, ScreenContext
from .help import HelpScreen
from .home import HomeScreen
from .lesson import LessonScreen
from .practice import PracticeScreen
from .progress import ProgressScreen
from .reference import ReferenceScreen
from .settings import SettingsScreen
from .exams import ExamsScreen

__all__ = [
    "Screen",
    "ScreenContext",
    "HelpScreen",
    "HomeScreen",
    "LessonScreen",
    "PracticeScreen",
    "ProgressScreen",
    "ReferenceScreen",
    "SettingsScreen",
    "SCREEN_CLASSES",
]

#: Screens in the order the navigation list shows them.
SCREEN_CLASSES: tuple[type[Screen], ...] = (
    HomeScreen,
    LessonScreen,
    PracticeScreen,
    ProgressScreen,
    ReferenceScreen,
    SettingsScreen,
    HelpScreen,
    ExamsScreen,
)
