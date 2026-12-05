"""Small compatibility helpers for the PySide6 desktop UI."""

from __future__ import annotations

from PySide6.QtCore import QDateTime, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDateTimeEdit,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

FRAME_STYLED_PANEL = QFrame.Shape.StyledPanel
TABLE_NO_EDIT = QAbstractItemView.EditTrigger.NoEditTriggers
TABLE_SELECT_ROWS = QAbstractItemView.SelectionBehavior.SelectRows
TABLE_SINGLE_SELECTION = QAbstractItemView.SelectionMode.SingleSelection
PYSIDE6_ACTIVE = True


def run_application(app: QApplication) -> int:
    """Run the Qt application's event loop."""
    return int(app.exec())


def prepare_webengine_application() -> None:
    """Set the OpenGL sharing flag required by Qt WebEngine before QApplication."""
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


__all__ = [
    "QApplication",
    "QButtonGroup",
    "QComboBox",
    "QDateTime",
    "QDateTimeEdit",
    "QFileDialog",
    "QFrame",
    "QGridLayout",
    "QGroupBox",
    "QHBoxLayout",
    "QLabel",
    "QLineEdit",
    "QListWidget",
    "QListWidgetItem",
    "QMainWindow",
    "QMessageBox",
    "QPixmap",
    "QProgressBar",
    "QPushButton",
    "QRadioButton",
    "QSplitter",
    "QTableWidget",
    "QTableWidgetItem",
    "QTextEdit",
    "QThread",
    "QUrl",
    "QVBoxLayout",
    "QWidget",
    "QWebEngineView",
    "Qt",
    "Signal",
    "FRAME_STYLED_PANEL",
    "TABLE_NO_EDIT",
    "TABLE_SELECT_ROWS",
    "TABLE_SINGLE_SELECTION",
    "PYSIDE6_ACTIVE",
    "prepare_webengine_application",
    "run_application",
]
