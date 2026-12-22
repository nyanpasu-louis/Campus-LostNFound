"""Scalable Fluent illustrations using the current application palette."""

from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget


def _artwork(records: bool) -> QSvgRenderer:
    role = QPalette.ColorRole
    palette = QApplication.palette()
    accent = palette.color(role.Accent).name()
    page = palette.color(role.Base).name()
    tint = palette.color(role.Highlight).name()
    edge = palette.color(role.Dark).name()
    return _render(records, accent, page, tint, edge)


@lru_cache(maxsize=8)
def _render(records, accent, page, tint, edge):
    body = f"""
        <g transform="rotate(-12 54 57)">
          <rect x="14" y="20" width="79" height="85" rx="10" fill="url(#green)"/>
        </g>
        <rect x="26" y="23" width="78" height="88" rx="10"
              fill="{page}" stroke="{edge}" stroke-opacity=".55"/>
        <rect x="36" y="34" width="58" height="36" rx="5" fill="{tint}"/>
        <circle cx="78" cy="44" r="5" fill="{accent}" opacity=".6"/>
        <path d="M36 61L51 46 68 63 78 54 94 68V70H36Z" fill="{accent}" opacity=".55"/>
        <path d="M39 82h27M39 94h19" stroke="{edge}" stroke-width="5" stroke-linecap="round"/>
    """ if records else f"""
        <g transform="rotate(-12 60 60)">
          <path d="M15 29Q15 16 28 16H61Q67 16 72 21L112 61Q121 70 112 79L76 115
                   Q67 124 58 115L20 77Q15 72 15 66Z" fill="url(#green)"/>
          <circle cx="38" cy="39" r="11" fill="{page}" opacity=".92"/>
          <circle cx="38" cy="39" r="6" fill="{accent}"/>
        </g>
    """
    svg = f"""
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
      <defs>
        <linearGradient id="green" x1="0" y1="0" x2="0.85" y2="1">
          <stop stop-color="{accent}"/>
          <stop offset="1" stop-color="{edge}"/>
        </linearGradient>
      </defs>
      {body}
      <g transform="translate({8 if records else 0} {9 if records else 0})">
        <path d="M87 86L111 110" stroke="{accent}" stroke-width="15" stroke-linecap="round"/>
        <circle cx="74" cy="73" r="26" fill="{tint}" stroke="{accent}" stroke-width="10"/>
        <path d="M61 72Q63 62 73 60" fill="none" stroke="{page}"
              stroke-width="5" stroke-linecap="round"/>
      </g>
    </svg>"""
    return QSvgRenderer(svg.encode())


def app_icon() -> QIcon:
    result = QIcon()
    art = _artwork(False)
    for size in (16, 32, 48, 64, 128):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        with QPainter(pixmap) as painter:
            art.render(painter)
        result.addPixmap(pixmap)
    return result


class BrandMark(QWidget):
    def __init__(self, size=36, *, records=False):
        super().__init__()
        self.records = records
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            _artwork(self.records).render(painter, QRectF(self.rect()))
