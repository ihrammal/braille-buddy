"""BrailleBuddy.

An offline-first, accessibility-first desktop application for learning,
practising and teaching Arabic and English Braille.

The package is intentionally layered so that each concern can be tested and
replaced independently:

``app.braille``
    Pure logic for six-dot (and future eight-dot) Braille cells.
``app.standards``
    Data-driven Braille standards.  No mapping is hard-coded in Python.
``app.lessons`` / ``app.exercises``
    Curriculum loading and the exercise engine.
``app.progress``
    Attempt tracking, mastery scoring and the review queue.
``app.database`` / ``app.settings``
    Persistence.
``app.accessibility``
    Screen-reader announcements, keyboard routing, Braille input.
``app.ui``
    PySide6 screens built from native, accessible controls.
"""

__all__ = ["__version__", "APP_NAME", "APP_ID"]

__version__ = "1.0.2"
APP_NAME = "BrailleBuddy"
APP_ID = "org.braillebuddy.learning"
