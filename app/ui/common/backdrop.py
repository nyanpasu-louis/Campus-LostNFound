"""Windows 11 system backdrop for framed Qt windows, with an opaque fallback."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow


def _supports_mica() -> bool:
    return (
        sys.platform == "win32"
        and QApplication.platformName() == "windows"
        and sys.getwindowsversion().build >= 22621
    )


def _set_backdrop(hwnd: int, dark: bool) -> bool:
    """Ask DWM for DWMSBT_MAINWINDOW, retaining the native caption and resize frame."""
    from ctypes import WinDLL, byref, c_int, c_void_p, sizeof

    dwm = WinDLL("dwmapi")
    handle = c_void_p(hwnd)

    def attribute(key: int, value: int) -> int:
        data = c_int(value)
        return dwm.DwmSetWindowAttribute(handle, key, byref(data), sizeof(data))

    attribute(20, int(dark))  # DWMWA_USE_IMMERSIVE_DARK_MODE
    if attribute(38, 2) != 0:  # DWMWA_SYSTEMBACKDROP_TYPE
        return False
    margins = (c_int * 4)(-1, -1, -1, -1)
    return dwm.DwmExtendFrameIntoClientArea(handle, byref(margins)) == 0


class Backdrop:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mica_active = False
        self._native_backdrop = _supports_mica()
        if self._native_backdrop:
            # Request an alpha channel before Qt creates the HWND.
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def refresh_backdrop(self):
        if self._native_backdrop:
            dark = QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
            try:
                self.mica_active = _set_backdrop(int(self.winId()), dark)
            except (AttributeError, OSError):
                self.mica_active = False
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_backdrop()

    def paintEvent(self, event):
        super().paintEvent(event)
        color = QApplication.palette().color(QPalette.ColorRole.Window)
        if self.mica_active:
            color.setAlpha(54)
        with QPainter(self) as painter:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(event.rect(), color)


class FluentDialog(Backdrop, QDialog):
    pass


class FluentWindow(Backdrop, QMainWindow):
    pass
