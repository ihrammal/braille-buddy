"""The home screen leads language -> category -> lesson, every setting is
named for a screen reader, Help is organised, and About has working links."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QSpinBox

from tests.test_window import context, window  # noqa: F401 - pytest fixtures


def _screen(window, screen_id):  # noqa: F811
    window.navigate(screen_id)
    return window._screens[screen_id]


def test_home_lists_categories_then_only_that_categorys_lessons(window):  # noqa: F811
    home = _screen(window, "home")
    home._learn("en")
    categories = [home._categories.item(i).data(Qt.ItemDataRole.UserRole)
                  for i in range(home._categories.count())]
    assert categories == window.context.lesson_engine.categories("en")
    for row, category in enumerate(categories):
        home._categories.setCurrentRow(row)
        assert window.context.category == category
        prefix = {"foundational": "en-f", "grade1": "en-g1", "grade2": "en-g2",
                  "math": "en-math", "science": "en-sci"}.get(category)
        ids = [home._list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(home._list.count())]
        assert ids, category
        if prefix:
            assert all(str(i).startswith(prefix) for i in ids), (category, ids[:3])
        # each category names its progress; each lesson names its status
        assert "complete" in home._categories.item(row).text()
        assert home._list.item(0).text().endswith(
            (home.tr("lesson.notStarted"), home.tr("lesson.inProgress"), home.tr("lesson.completed")))
        assert home._list.accessibleName() == home.tr(
            "home.lessonsIn", category=home._category_name(category))


def test_every_settings_control_has_a_spoken_name(window):  # noqa: F811
    settings = _screen(window, "settings")
    controls = [w for kind in (QCheckBox, QComboBox, QSpinBox) for w in settings.findChildren(kind)]
    assert controls
    for control in controls:
        name = control.accessibleName()
        assert name and name not in (settings.tr("settings.on"), settings.tr("settings.off")), control
    for box in settings.findChildren(QCheckBox):
        assert box.text() != settings.tr("settings.on")


def test_settings_that_do_nothing_are_not_offered(window):  # noqa: F811
    settings = _screen(window, "settings")
    assert "braille_input_mode" not in settings._editors
    assert "first_run_complete" not in settings._editors
    category = settings._editors["learning_category"]
    values = [category.itemData(i) for i in range(category.count())]
    assert values == window.context.lesson_engine.categories(window.context.language)


def test_help_has_contents_list_and_grouped_shortcuts(window):  # noqa: F811
    help_screen = _screen(window, "help")
    texts = [help_screen._topics.item(i).text() for i in range(help_screen._topics.count())]
    assert texts[-1] == help_screen.tr("help.shortcuts")
    help_screen.show_shortcuts()
    html = help_screen._browser.toHtml()
    assert "<h2" in html or "font-size:x-large" in html or "General" in html
    help_screen.show_topic("about-contact")
    page = help_screen._browser.toHtml()
    assert 'href="https://github.com/ihrammal/braille-buddy"' in page
    assert 'href="mailto:iman.rammal@gmail.com"' in page


def test_help_menu_has_licence_and_about(window):  # noqa: F811
    names = [a.objectName() for a in window.findChildren(type(window._menu_exit))]
    assert "helpMenuAction_license_menu" in names
    assert "helpMenuAction_menu_about" in names
    assert "applicationMenuAction_license_menu" not in names
