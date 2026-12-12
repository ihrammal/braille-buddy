"""Screens that make up the application window."""

from __future__ import annotations

from .base import Screen, ScreenContext
from .help import HelpScreen
from .home import HomeScreen
from .lesson import LessonScreen
from .practice import PracticeScreen
from .progress import ProgressScreen
from .reference import ReferenceScreen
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
    "SCREEN_CLASSES",
]

#: Screens in the order the navigation list shows them.
SCREEN_CLASSES: tuple[type[Screen], ...] = (
    HomeScreen,
    LessonScreen,
    PracticeScreen,
    ExamsScreen,
    ProgressScreen,
    ReferenceScreen,
    HelpScreen,
)
# Settings is not a screen: it is a window with OK, Cancel and Apply
# (app.ui.settings_dialog), opened from File > Settings or Alt+S.
