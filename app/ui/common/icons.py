"""Small, palette-aware outline icons for desktop commands."""

from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

_PATHS = {
    "moon": "M20 15A9 9 0 0 1 9 3a9.2 9.2 0 1 0 11 12Z",
    "sun": "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2M12 20v2M2 12h2M20 12h2"
    " M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5",
    "search": "M16 9.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0ZM14 14l7 7",
    "photo": "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2Z M3 17l6-6 5 5 3-3 4 4"
    " M17 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0Z",
    "plus": "M12 4v16M4 12h16",
    "archive": "M3 4h18v4H3z M5 8v12h14V8 M10 12h4",
    "user": "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21a8 7 0 0 1 16 0",
    "bell": "M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 21h4",
    "shield": "M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M8.5 11.5l2.5 2.5 4.5-5",
    "close": "M6 6l12 12M6 18 18 6",
    "eye": "M2 12Q12-3 22 12 12 27 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
    "hide": "M3 3l18 18 M10 5q7-1 12 7l-3 4 M15 19q-8 2-13-7l4-5 M9 9a4 4 0 0 0 6 6",
    "lock": "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
    "logout": "M10 4H4v16h6 M10 12h11 M16 7l5 5-5 5",
    "map": "M2 5l7-2 6 2 7-2v16l-7 2-6-2-7 2z M9 3v16 M15 5v16",
    "info": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5 M12 7v.5",
    "left": "M15 5l-7 7 7 7",
    "right": "M9 5l7 7-7 7",
    "tag": "M3 4h10l9 9-9 9-10-10z M10 8a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z",
}


@lru_cache(maxsize=80)
def _renderer(name: str, color: str) -> QSvgRenderer:
    return QSvgRenderer(
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<path d="{_PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>'
        ).encode()
    )


class _Outline(QIconEngine):
    def __init__(self, name: str, role: QPalette.ColorRole):
        super().__init__()
        self.name, self.role = name, role

    def clone(self):
        return _Outline(self.name, self.role)

    def paint(self, painter, rect, mode, state):
        palette = QApplication.palette()
        role = QPalette.ColorRole.Accent if state == QIcon.State.On else self.role
        if mode == QIcon.Mode.Disabled:
            role = QPalette.ColorRole.PlaceholderText
        _renderer(self.name, palette.color(role).name()).render(painter, QRectF(rect))

    def pixmap(self, size, mode, state):
        image = QPixmap(size)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as painter:
            self.paint(painter, image.rect(), mode, state)
        return image


def icon(name: str, role=QPalette.ColorRole.Text) -> QIcon:
    return QIcon(_Outline(name, role))
