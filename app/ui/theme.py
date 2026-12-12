"""Appearance derived from the learner's settings.

Every visual preference is applied in one place so that a screen reader and a
sighted learner see the same window: the theme, the text size, the Braille cell
size, high contrast and reduced motion all come from here, and a settings change
is a single call to :func:`apply_theme`.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import QApplication

__all__ = [
    "MIN_TEXT_SIZE",
    "MAX_TEXT_SIZE",
    "MIN_CELL_SIZE",
    "MAX_CELL_SIZE",
    "apply_theme",
    "cell_font",
    "text_font_size",
    "cell_font_size",
]

MIN_TEXT_SIZE = 9
MAX_TEXT_SIZE = 28
MIN_CELL_SIZE = 10
MAX_CELL_SIZE = 40

_LIGHT = {
    "window": "#ffffff",
    "windowText": "#111111",
    "base": "#ffffff",
    "text": "#111111",
    "button": "#eeeeee",
    "buttonText": "#111111",
    "highlight": "#0b57d0",
    "highlightedText": "#ffffff",
    "toolTipBase": "#ffffdc",
    "toolTipText": "#111111",
}

_DARK = {
    "window": "#1c1c1c",
    "windowText": "#f2f2f2",
    "base": "#101010",
    "text": "#f2f2f2",
    "button": "#2a2a2a",
    "buttonText": "#f2f2f2",
    "highlight": "#8ab4f8",
    "highlightedText": "#101010",
    "toolTipBase": "#2a2a2a",
    "toolTipText": "#f2f2f2",
}

_CONTRAST = {
    "window": "#000000",
    "windowText": "#ffffff",
    "base": "#000000",
    "text": "#ffffff",
    "button": "#000000",
    "buttonText": "#ffffff",
    "highlight": "#ffdd00",
    "highlightedText": "#000000",
    "toolTipBase": "#000000",
    "toolTipText": "#ffff00",
}

_ROLE_NAMES = {
    "window": QPalette.ColorRole.Window,
    "windowText": QPalette.ColorRole.WindowText,
    "base": QPalette.ColorRole.Base,
    "text": QPalette.ColorRole.Text,
    "button": QPalette.ColorRole.Button,
    "buttonText": QPalette.ColorRole.ButtonText,
    "highlight": QPalette.ColorRole.Highlight,
    "highlightedText": QPalette.ColorRole.HighlightedText,
    "toolTipBase": QPalette.ColorRole.ToolTipBase,
    "toolTipText": QPalette.ColorRole.ToolTipText,
}

_STYLESHEET = """
QPushButton:focus, QComboBox:focus, QCheckBox:focus, QRadioButton:focus,
QListWidget:focus, QLineEdit:focus, QSpinBox:focus, QTextEdit:focus,
QTableWidget:focus, QTabWidget:focus, QSlider:focus, QProgressBar:focus {{
    outline: 2px solid {highlight};
    outline-offset: 1px;
}}
QPushButton {{ padding: {pad_v}px {pad_h}px; }}
QGroupBox {{ margin-top: 1em; padding-top: {pad_v}px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: {pad_h}px; }}
"""


def _clamp(value: object, low: int, high: int, fallback: int) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def text_font_size(settings) -> int:
    """The interface text size, clamped to a readable range."""
    if settings is None:
        return 12
    return _clamp(settings.get("font_size", 12), MIN_TEXT_SIZE, MAX_TEXT_SIZE, 12)


def cell_font_size(settings) -> int:
    """The Braille cell size, clamped so a cell always fits on screen."""
    if settings is None:
        return 16
    return _clamp(settings.get("braille_font_size", 16), MIN_CELL_SIZE, MAX_CELL_SIZE, 16)


def cell_font(settings) -> QFont:
    """A font that shows Braille Patterns legibly.

    The size is a step larger than the interface text so a cell is readable
    without the learner adjusting two sliders.
    """
    font = QFont()
    font.setPointSize(cell_font_size(settings))
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    return font


def _palette_for(theme: str, high_contrast: bool) -> QPalette:
    if high_contrast:
        colours = _CONTRAST
    elif theme == "dark":
        colours = _DARK
    else:
        colours = _LIGHT
    palette = QPalette()
    for name, role in _ROLE_NAMES.items():
        palette.setColor(role, colours[name])
    return palette


def apply_theme(app: QApplication, settings) -> None:
    """Apply every visual preference from *settings* to *app*.

    Unknown or out of range values fall back to a readable default rather than
    being rejected, because a hand-edited settings file must never leave the
    application unreadable.

    Setting a stylesheet on the *application* re-styles every widget in it, so
    the work is proportional to the number of live widgets rather than to the
    change being made.  The last applied state is remembered on the application
    and an unchanged request returns immediately.  A window built later, or a
    screen added after a settings change, then costs nothing extra, and
    rebuilding a window does not pay for every window that came before it.
    """
    theme = str(settings.get("theme", "system")) if settings else "system"
    high_contrast = bool(settings.get("high_contrast", False)) if settings else False
    if theme not in {"system", "light", "dark", "high_contrast"}:
        theme = "system"
    size = text_font_size(settings)
    applied = (theme, high_contrast, size)
    if getattr(app, "_bls_applied_theme", None) == applied:
        return
    app._bls_applied_theme = applied

    if theme == "system":
        palette = app.style().standardPalette()
        if high_contrast:
            palette = _palette_for("high_contrast", True)
    else:
        palette = _palette_for(theme, high_contrast)
    app.setPalette(palette)

    font = QFont(app.font())
    font.setPointSize(size)
    app.setFont(font)

    pad_v = max(2, size // 2)
    pad_h = max(6, size)
    app.setStyleSheet(
        _STYLESHEET.format(pad_v=pad_v, pad_h=pad_h, highlight="#ffdd00" if high_contrast else "#0b57d0")
    )


def reduced_motion(settings) -> bool:
    """Whether animation should be suppressed.

    The default is to reduce motion, because a learner reading a Braille cell
    does not benefit from an animated transition and some find motion actively
    uncomfortable.
    """
    if settings is None:
        return True
    return bool(settings.get("reduced_motion", True))


def alignment(language_rtl: bool) -> Qt.AlignmentFlag:
    """The reading direction alignment for a language."""
    return (
        Qt.AlignmentFlag.AlignRight if language_rtl else Qt.AlignmentFlag.AlignLeft
    )
