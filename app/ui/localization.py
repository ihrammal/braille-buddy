"""Use Arabic translations for Qt's standard controls as well as app labels."""
from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication

def configure_qt_language(language: str) -> None:
    app = QApplication.instance()
    if app is None:
        return
    previous = getattr(app, "_bls_qt_translator", None)
    if previous is not None:
        app.removeTranslator(previous)
    app._bls_qt_translator = None
    if language == "ar":
        translator = QTranslator(app)
        if translator.load("qtbase_ar", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(translator)
            app._bls_qt_translator = translator
    QLocale.setDefault(QLocale("ar" if language == "ar" else "en"))
