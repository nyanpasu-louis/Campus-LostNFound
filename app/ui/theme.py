"""Fluent palette and shared styles for the Qt Widgets interface."""

from functools import cache
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle, QStyleFactory

from app.core.paths import PROJECT_ROOT
from app.ui.common.artwork import app_icon
from app.ui.common.backdrop import Backdrop

LIGHT = {
    "background": "#F3F3F3", "surface": "#F9F9F9", "alternate": "#F1F1F1",
    "text": "#1A1A1A", "muted": "#606060", "disabled": "#909090",
    "border": "#E5E5E5", "strong": "#919191", "accent": "#146652",
    "hover": "#EBEBEB", "pressed": "#DFDFDF", "selection": "#E8E8E8",
    "error": "#A33232", "warning": "#795C2A", "success": "#28674A",
    "field": "#FFFFFF", "accent_hover": "#105442", "accent_pressed": "#124A3D",
    "tile": "#FFFFFF",
}
DARK = {
    "background": "#202020", "surface": "#272727", "alternate": "#242424",
    "text": "#FFFFFF", "muted": "#C5C5C5", "disabled": "#999999",
    "border": "#3D3D3D", "strong": "#858585", "accent": "#91D8BA",
    "hover": "#383838", "pressed": "#414141", "selection": "#393939",
    "error": "#FFACA8", "warning": "#E4C486", "success": "#95D6AD",
    "field": "#323232", "accent_hover": "#A4E3C9", "accent_pressed": "#73C3A1",
    "tile": "#2D2D2D",
}

SM, MD, LG, XL, XXL = 8, 12, 16, 24, 32
SERIF_FILE = PROJECT_ROOT / "data" / "AnthropicSerif-Display-Regular-Static.otf"
CHINESE_FILE = PROJECT_ROOT / "data" / "NotoSans.ttf"
CHEVRON = PROJECT_ROOT / "app" / "ui" / "icons" / "chevron-down.svg"


class FluentStyle(QProxyStyle):
    def drawPrimitive(self, element, option, painter, widget=None):
        # The stylesheet supplies rounded borders and input underlines.
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect and widget and (
            widget.inherits("QAbstractButton") or widget.inherits("QComboBox")
            or widget.inherits("QAbstractSpinBox") or widget.objectName() in {
                "records", "candidateList"
            }
        ):
            return
        super().drawPrimitive(element, option, painter, widget)


class FluentTheme:
    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.dark = False
        styles = set(map(str.lower, QStyleFactory.keys()))
        self.app.setStyle(FluentStyle("windows11" if "windows11" in styles else "Fusion"))
        system_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        self.text_family = self._load_font(CHINESE_FILE, "") or self._load_font(
            PROJECT_ROOT / "app" / "fonts" / "NotoSans.ttf", system_font.family()
        )
        installed = set(QFontDatabase.families())
        serif_fallback = next(
            (name for name in ("Noto Serif", "Georgia", "Times New Roman") if name in installed),
            system_font.family(),
        )
        self.display_family = self._load_font(SERIF_FILE, serif_fallback)
        self.families = list(dict.fromkeys([self.display_family, self.text_family]))
        self.app.setFont(self.numeric_font())

    def numeric_font(self, size: int = 14) -> QFont:
        font = QFont()
        font.setFamilies(self.families)
        font.setPixelSize(size)
        font.setFeature(QFont.Tag.fromString("tnum"), 1)
        return font

    @staticmethod
    @cache
    def _load_font(path: Path, fallback: str) -> str:
        font_id = QFontDatabase.addApplicationFont(str(path)) if path.is_file() else -1
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        return families[0] if families else fallback

    def apply(self, dark: bool = False) -> None:
        self.dark = dark
        colors = DARK if dark else LIGHT
        palette = QPalette()
        role = QPalette.ColorRole
        bindings = {
            role.Window: "background", role.WindowText: "text", role.Base: "surface",
            role.AlternateBase: "alternate", role.Text: "text", role.Button: "background",
            role.ButtonText: "text", role.Highlight: "selection", role.HighlightedText: "text",
            role.PlaceholderText: "muted", role.ToolTipBase: "surface", role.ToolTipText: "text",
            role.Accent: "accent", role.Mid: "border", role.Dark: "strong", role.Link: "accent",
        }
        for palette_role, token in bindings.items():
            palette.setColor(palette_role, QColor(colors[token]))
        for text_role in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
            palette.setColor(QPalette.ColorGroup.Disabled, text_role, QColor(colors["disabled"]))
        self.app.setPalette(palette)
        self.app.setWindowIcon(app_icon())

        def layer(token: str, alpha: int) -> str:
            r, g, b, _ = QColor(colors[token]).getRgb()
            return f"rgba({r}, {g}, {b}, {alpha})"

        self.app.setStyleSheet(
            STYLES.format(
                display=self.display_family, chevron=CHEVRON.as_posix(),
                panel=layer("surface", 224), card=layer("field", 218),
                edge=layer("strong", 102), stroke=layer("strong", 50),
                well=layer("alternate", 192), **colors,
            )
        )
        for window in self.app.topLevelWidgets():
            if isinstance(window, Backdrop) and window.isVisible():
                window.refresh_backdrop()


# Compatibility for callers using the previous public theme name.
PaperTheme = FluentTheme


STYLES = """
QWidget#workspace, QScrollArea#queryScroll, QScrollArea#queryScroll > QWidget,
QWidget#queryForm, QStatusBar, QFrame#accountAside {{ background: transparent; }}
QFrame#loginPanel, QFrame#publishPanel {{
    background: {panel}; border: 1px solid {stroke}; border-radius: 8px;
}}
QFrame#archive {{ background: transparent; border: none; }}
QFrame#sheet {{
    background: {panel}; border-top: 1px solid {border}; border-top-left-radius: 8px;
}}
QFrame#resultSheet {{ background: {well}; border-top: 1px solid {border}; }}
QSplitter::handle {{ background: {border}; }}
QPushButton#photoTile {{
    background: {well}; border: 1px solid {edge}; border-radius: 8px;
    color: {muted}; padding: 4px;
}}
QPushButton#photoTile:hover {{ background: {hover}; border-color: {accent}; }}
QPushButton#photoTile:focus {{ border: 1px solid {accent}; }}
QFrame#dialogBody {{ background: {panel}; }}
QLabel[role="brand"] {{ font-size: 20px; font-weight: 600; }}
QLabel[role="badge"] {{
    font-size: 12px; padding: 4px 8px; color: {muted}; background: {selection};
    border-radius: 4px;
}}
QLabel[role="emptyTitle"] {{ font-size: 18px; font-weight: 600; }}
QLabel[role="featureIcon"] {{ background: {selection}; border-radius: 18px; }}
QLabel[role="imprint"] {{ font-family: "{display}"; font-size: 17px; color: {muted}; }}
QLabel[role="title"] {{ font-size: 26px; font-weight: 600; }}
QLabel[role="heading"] {{ font-size: 22px; font-weight: 600; }}
QLabel[role="section"] {{ font-size: 15px; font-weight: 500; }}
QLabel[role="secondary"] {{ color: {muted}; font-size: 13px; }}
QLabel[role="warning"] {{ color: {warning}; font-size: 13px; }}
QLabel[role="error"] {{ color: {error}; font-size: 13px; }}
QLabel[role="success"] {{ color: {success}; font-size: 13px; }}
QFrame#accountAside QLabel[role="imprint"] {{ color: {accent}; }}
QLabel[role="candidate-rank"] {{ color: {muted}; font-size: 21px; font-weight: 600; }}
QLabel[role="candidate-title"] {{ color: {text}; font-size: 16px; font-weight: 600; }}
QFrame[role="rule"] {{ border: none; border-top: 1px solid {border}; }}
QFrame#candidateCard {{ background: {tile}; border: 1px solid {stroke}; border-radius: 8px; }}
QFrame#candidateCard:hover {{ background: {hover}; }}
QFrame#candidateCard[selected="true"] {{
    background: {selection}; border: 1px solid {stroke}; border-left: 3px solid {accent};
}}
QFrame#matchDetails {{ background: transparent; border: none; border-top: 1px solid {border}; }}
QPlainTextEdit[readOnly="true"] {{ border: none; background: transparent; padding: 0; }}
QPlainTextEdit[readOnly="false"] {{ min-height: 58px; }}
QPushButton, QToolButton[compact="true"] {{
    border: 1px solid {stroke}; border-bottom-color: {edge};
    border-radius: 4px; padding: 5px 12px;
    min-height: 20px; background: {card}; color: {text};
}}
QPushButton[role="command"], QPushButton#accountButton {{
    background: transparent; border-color: transparent; padding: 5px 10px;
}}
QPushButton[role="command"]:hover {{ background: transparent; }}
QPushButton#accountButton:hover {{ background: {card}; }}
QPushButton[role="command"]:pressed, QPushButton#accountButton:pressed {{ background: {pressed}; }}
QPushButton[role="command"]:checked {{
    background: {selection}; border-bottom: 2px solid {accent}; padding-bottom: 4px;
}}
QPushButton#accountButton:focus {{ border-color: {accent}; }}
QPushButton#accountButton:disabled {{ color: {disabled}; }}
QPushButton[role="link"], QToolButton[compact="true"] {{
    background: transparent; border-color: transparent; color: {accent};
}}
QPushButton[role="demo"] {{
    text-align: left; padding: 10px 14px; border: 1px solid {stroke}; background: {card};
    border-radius: 6px;
}}
QPushButton[role="danger"] {{ color: {error}; }}
QToolButton[compact="true"] {{ padding: 6px; min-width: 20px; }}
QPushButton:hover, QToolButton[compact="true"]:hover {{ background: {hover}; }}
QPushButton:pressed, QToolButton[compact="true"]:pressed {{
    background: {pressed}; color: {muted};
}}
QPushButton:checked {{ background: {selection}; }}
QPushButton:focus, QToolButton[compact="true"]:focus {{ border-color: {accent}; }}
QPushButton[role="primary"] {{
    background: {accent}; color: {field}; border-color: {accent}; font-weight: 500;
}}
QPushButton[role="primary"]:hover {{ background: {accent_hover}; }}
QPushButton[role="primary"]:pressed {{ background: {accent_pressed}; }}
QPushButton[role="primary"]:focus {{ border: 2px solid {text}; padding: 4px 11px; }}
QPushButton:disabled, QPushButton[role="primary"]:disabled, QPushButton[role="danger"]:disabled {{
    background: {alternate}; color: {disabled}; border-color: {border};
}}
QPushButton#accountButton {{ padding-right: 26px; }}
QPushButton#accountButton::menu-indicator {{
    subcontrol-origin: border; subcontrol-position: right center;
    image: url("{chevron}"); width: 12px; height: 8px; right: 8px;
}}
QToolButton[compact="true"]::menu-indicator {{ image: none; width: 0; }}
QLineEdit, QPlainTextEdit, QComboBox, QDateTimeEdit {{
    background: {card}; color: {text}; border: 1px solid {stroke}; border-radius: 4px;
    border-bottom: 1px solid {strong}; min-height: 20px; padding: 5px 10px;
    selection-background-color: {selection}; selection-color: {text};
}}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover, QDateTimeEdit:hover {{
    border-bottom-color: {text};
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus {{
    background: {field}; border-bottom: 2px solid {accent}; padding-bottom: 4px;
}}
QLineEdit[invalid="true"], QLineEdit[invalid="true"]:focus {{
    border-bottom: 2px solid {error}; padding-bottom: 4px;
}}
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled {{
    background: {alternate}; color: {disabled}; border-color: {border};
}}
QComboBox QLineEdit, QDateTimeEdit QLineEdit {{
    border: 0; background: transparent; padding: 0; min-height: 0;
}}
QComboBox, QDateTimeEdit {{ padding-right: 28px; }}
QComboBox::drop-down, QDateTimeEdit::drop-down {{
    subcontrol-origin: padding; subcontrol-position: top right;
    width: 28px; border: none; background: transparent;
}}
QComboBox::drop-down:hover, QDateTimeEdit::drop-down:hover {{ background: {hover}; }}
QComboBox::drop-down:pressed, QDateTimeEdit::drop-down:pressed {{ background: {pressed}; }}
QComboBox::down-arrow, QDateTimeEdit::down-arrow {{
    image: url("{chevron}"); width: 12px; height: 8px;
}}
QMenu, QComboBox QAbstractItemView {{
    background: {surface}; color: {text}; border: 1px solid {border}; padding: 4px;
    border-radius: 8px; outline: none;
}}
QMenu::item {{ padding: 8px 22px 8px 10px; border-radius: 3px; }}
QComboBox QAbstractItemView::item {{ padding: 6px 8px; border-radius: 3px; }}
QMenu::item:selected, QComboBox QAbstractItemView::item:selected {{
    background: {selection}; color: {text};
}}
QMenu::separator {{ height: 1px; background: {border}; margin: 4px; }}
QMenu::item:disabled {{ color: {muted}; }}
QToolTip {{ background: {surface}; color: {text}; border: 1px solid {border}; padding: 5px; }}
QCalendarWidget, QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background: {surface}; color: {text};
}}
QCalendarWidget QToolButton {{
    background: transparent; color: {text}; border: none; padding: 6px; border-radius: 4px;
}}
QCalendarWidget QToolButton:hover {{ background: {hover}; }}
QCalendarWidget QToolButton:pressed {{ background: {pressed}; }}
QCalendarWidget QToolButton::menu-indicator {{
    image: url("{chevron}"); width: 12px; height: 8px; subcontrol-position: center right;
}}
QCalendarWidget QToolButton#qt_calendar_monthbutton {{ padding-right: 18px; }}
QCalendarWidget QSpinBox {{
    border: 1px solid {accent}; background: {field}; color: {text}; padding: 4px;
}}
QCalendarWidget QTableView {{
    alternate-background-color: {surface}; selection-background-color: {accent};
    selection-color: {field}; outline: none;
}}
QCalendarWidget QTableView::item {{ border-radius: 4px; }}
QCalendarWidget QTableView::item:hover {{ background: {hover}; color: {text}; }}
QCalendarWidget QTableView::item:selected {{ background: {accent}; color: {field}; }}
QGraphicsView {{ background: {surface}; border: 1px solid {border}; border-radius: 4px; }}
QHeaderView::section {{
    background: {alternate}; padding: 9px 10px; border: none; color: {muted};
}}
QTableView {{ background: {surface}; alternate-background-color: {background}; border: 0; }}
QTableWidget::item {{ padding: 0 9px; border: none; }}
QTableWidget::item:hover {{ background: {hover}; }}
QTableWidget::item:selected {{ background: {selection}; color: {text}; }}
QListView#records {{
    background: transparent; border: 1px solid transparent; padding: 3px; outline: 0;
}}
QFrame#selectionBar {{ background: {accent}; border-radius: 1px; }}
QListView#records::item {{ padding: 9px 12px; border-radius: 4px; }}
QListView#records::item:hover {{ background: {hover}; }}
QListView#records::item:selected {{
    color: {text}; background: {selection};
}}
QListView#records::item:selected:focus {{ background: {pressed}; }}
QListView#candidateList {{
    background: transparent; border: 1px solid transparent; border-radius: 6px; outline: 0;
}}

QListView#candidateList::item {{ background: transparent; border: 0; padding: 1px 0; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px 3px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 3px 2px; }}
QScrollBar::handle {{
    background: {strong}; min-height: 24px; min-width: 24px; border-radius: 2px;
}}
QScrollBar:vertical:hover {{ margin: 2px 1px; }}
QScrollBar:horizontal:hover {{ margin: 1px 2px; }}
QScrollBar::handle:hover {{ background: {muted}; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; background: transparent; }}

QSplitter::handle:hover {{ background: {stroke}; border-radius: 4px; }}
QMainWindow::separator {{ width: 1px; height: 1px; background: {border}; }}
QProgressBar {{ border: 0; background: {alternate}; max-height: 3px; border-radius: 1px; }}
QProgressBar::chunk {{ background: {accent}; }}
QStatusBar {{ color: {muted}; padding: 1px 14px; font-size: 13px; }}
QStatusBar::item {{ border: none; }}
QTableWidget {{ border: 1px solid {stroke}; border-radius: 8px; background: {card}; }}
QDialogButtonBox QPushButton {{ min-width: 86px; }}
"""
