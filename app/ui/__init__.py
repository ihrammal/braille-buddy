"""The Qt user interface.

Submodules are imported lazily by the screens and by :mod:`app.main`, so that
importing :mod:`app.ui` does not require a Qt installation.  That matters for
the headless tools in ``scripts/`` and for the test suite, which exercises the
data layer on machines with no display.
"""

from __future__ import annotations

__all__ = ["MainWindow", "apply_theme"]


def __getattr__(name: str):
    """Resolve the public names on first use, importing Qt only when needed."""
    if name == "MainWindow":
        from app.ui.main_window import MainWindow

        return MainWindow
    if name == "apply_theme":
        from app.ui.theme import apply_theme

        return apply_theme
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
