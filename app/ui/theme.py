"""Paperlike palette and shared styles for the Qt Widgets interface."""

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from app.core.paths import PROJECT_ROOT

LIGHT = {
    "background": "#F1F0EB", "surface": "#F5F5F5", "alternate": "#E9EAE6",
    "text": "#202321", "muted": "#656B66", "disabled": "#787F79",
    "border": "#C5CBC6", "strong": "#929C94", "accent": "#354039",
    "hover": "#E5E8E3", "pressed": "#D9DED7", "selection": "#DCE4DB",
    "error": "#A34D4D", "warning": "#795C2A", "success": "#42674E",
}
DARK = {
    "background": "#202321", "surface": "#272B28", "alternate": "#303531",
    "text": "#E7E9E4", "muted": "#B1B9B0", "disabled": "#909990",
    "border": "#414A43", "strong": "#69776B", "accent": "#B4C8B5",
    "hover": "#343D35", "pressed": "#414C42", "selection": "#3B4A3D",
    "error": "#D68D8D", "warning": "#C8AA72", "success": "#91B99A",
}

SM, MD, LG, XL, XXL = 8, 12, 16, 24, 32
SERIF_FILE = "AnthropicSerif-Display-Regular-Static.otf"
CHEVRON = PROJECT_ROOT / "app" / "ui" / "icons" / "chevron-down.svg"


class PaperTheme:
    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.app.setStyle("Fusion")
        system_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        self.text_family = self._load_font("NotoSans.ttf", system_font.family())
        installed = set(QFontDatabase.families())
        serif_fallback = next(
            (name for name in ("Noto Serif", "Georgia", "Times New Roman") if name in installed),
            system_font.family(),
        )
        self.display_family = self._load_font(SERIF_FILE, serif_fallback)
        font = QFont(self.text_family)
        font.setPixelSize(14)
        self.app.setFont(font)

    def numeric_font(self, size: int = 14) -> QFont:
        font = QFont()
        font.setFamilies([self.display_family, self.text_family])
        font.setPixelSize(size)
        font.setFeature(QFont.Tag.fromString("tnum"), 1)
        return font

    @staticmethod
    def _load_font(filename: str, fallback: str) -> str:
        path = PROJECT_ROOT / "app" / "fonts" / filename
        font_id = QFontDatabase.addApplicationFont(str(path)) if path.is_file() else -1
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        return families[0] if families else fallback

    def apply(self, dark: bool = False) -> None:
        colors = DARK if dark else LIGHT
        palette = QPalette()
        role = QPalette.ColorRole
        bindings = {
            role.Window: "background", role.WindowText: "text", role.Base: "surface",
            role.AlternateBase: "alternate", role.Text: "text", role.Button: "background",
            role.ButtonText: "text", role.Highlight: "selection", role.HighlightedText: "text",
            role.PlaceholderText: "muted", role.ToolTipBase: "surface", role.ToolTipText: "text",
            role.Mid: "border", role.Dark: "strong", role.Link: "accent",
        }
        for palette_role, token in bindings.items():
            palette.setColor(palette_role, QColor(colors[token]))
        for text_role in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
            palette.setColor(QPalette.ColorGroup.Disabled, text_role, QColor(colors["disabled"]))
        self.app.setPalette(palette)
        self.app.setStyleSheet(
            STYLES.format(display=self.display_family, chevron=CHEVRON.as_posix(), **colors)
        )


STYLES = """
QMainWindow, QDialog, QWidget#workspace {{ background: {background}; }}
QWidget#archive {{ background: {alternate}; }}
QWidget#sheet {{ background: {surface}; }}
QLabel[role="imprint"] {{ font-family: "{display}"; font-size: 17px; color: {muted}; }}
QLabel[role="title"] {{ font-size: 30px; font-weight: 500; }}
QLabel[role="heading"] {{ font-size: 23px; font-weight: 500; }}
QLabel[role="section"] {{ font-size: 17px; font-weight: 500; }}
QLabel[role="secondary"] {{ color: {muted}; font-size: 13px; }}
QLabel[role="warning"] {{ color: {warning}; font-size: 13px; }}
QLabel[role="candidate-rank"] {{ color: {accent}; font-size: 24px; font-weight: 600; }}
QLabel[role="candidate-title"] {{ color: {text}; font-size: 16px; font-weight: 500; }}
QFrame[role="rule"] {{ border: none; border-top: 1px solid {border}; }}
QFrame#candidateCard {{ background: {background}; border: 1px solid {border}; }}
QFrame#candidateCard[selected="true"] {{ background: {selection}; border: 1px solid {accent}; }}
QFrame#matchDetails {{ background: {alternate}; border: 1px solid {border}; }}
QPushButton {{
    border: 1px solid {strong}; border-radius: 0; padding: 6px 12px; min-height: 20px;
    background: transparent;
}}
QPushButton:hover {{ background: {hover}; }}
QPushButton:pressed {{ background: {pressed}; }}
QPushButton:checked {{ background: {selection}; border: 1px solid {accent}; }}
QPushButton[role="primary"] {{ background: {accent}; color: {background}; border-style: solid; }}
QPushButton[role="primary"]:hover {{ background: {text}; }}
QPushButton[role="primary"]:pressed {{ background: {pressed}; color: {text}; }}
QPushButton:focus {{ background: {selection}; border-color: {accent}; }}
QPushButton[role="primary"]:focus {{ border-color: {strong}; }}
QPushButton:disabled, QPushButton[role="primary"]:disabled {{
    background: {alternate}; color: {disabled}; border-color: {border};
}}
QLineEdit, QPlainTextEdit, QComboBox, QDateTimeEdit {{
    background: {surface}; border: 1px solid {border}; border-radius: 0;
    min-height: 20px; padding: 5px 8px;
}}
QComboBox, QDateTimeEdit {{ padding-right: 26px; }}
QComboBox::drop-down, QDateTimeEdit::drop-down {{
    subcontrol-origin: padding; subcontrol-position: top right;
    width: 26px; border: none; background: transparent;
}}
QComboBox::drop-down:hover, QDateTimeEdit::drop-down:hover {{ background: {hover}; }}
QComboBox::drop-down:pressed, QDateTimeEdit::drop-down:pressed {{ background: {pressed}; }}
QComboBox::down-arrow, QDateTimeEdit::down-arrow {{
    image: url("{chevron}"); width: 12px; height: 8px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus {{
    border-color: {accent};
}}
QComboBox:disabled, QLineEdit:disabled {{ background: {alternate}; color: {disabled}; }}
QDockWidget::title {{ background: {alternate}; padding: 8px 16px; }}
QHeaderView::section {{
    background: {alternate}; padding: 7px 8px; border: none; border-bottom: 1px solid {border};
}}
QTableView {{ background: {surface}; alternate-background-color: {background}; border: 0; }}
QListView#records {{ background: transparent; border: 0; outline: 0; }}
QListView#records::item {{ padding: 8px 6px; border-bottom: 1px solid {border}; }}
QListView#records::item:hover {{ background: {hover}; }}
QListView#records::item:selected {{
    color: {text}; background: {selection}; border-left: 1px solid {accent};
}}
QListView#records:focus {{ border: 1px solid {strong}; }}
QListView#candidateList {{ background: transparent; border: 0; outline: 0; }}
QListView#candidateList::item {{ background: transparent; border: 0; padding: 1px 0; }}
QScrollBar:vertical {{ background: {background}; width: 11px; margin: 0; }}
QScrollBar#queryScrollBar:vertical {{ background: {surface}; margin: 0 3px; }}
QScrollBar:horizontal {{ background: {background}; height: 11px; margin: 0; }}
QScrollBar::handle {{ background: {border}; min-height: 22px; min-width: 22px; }}
QScrollBar::handle:hover {{ background: {strong}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSplitter::handle {{ background: {border}; }}
QSplitter::handle:hover {{ background: {strong}; }}
QMainWindow::separator {{ width: 1px; height: 1px; background: {border}; }}
QMainWindow::separator:hover {{ background: {strong}; }}
QProgressBar {{ border: 0; background: {alternate}; max-height: 4px; }}
QProgressBar::chunk {{ background: {accent}; }}
QStatusBar {{ border-top: 1px solid {border}; color: {muted}; }}
"""
