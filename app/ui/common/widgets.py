"""共享的 Fluent 风格控件。"""

from PySide6.QtCore import (
    QEasingCurve,
    QLocale,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimeZone,
    QVariantAnimation,
)
from PySide6.QtGui import QPainter, QPalette, QTextCharFormat
from PySide6.QtWidgets import (
    QApplication,
    QCalendarWidget,
    QDateTimeEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QStyle,
    QToolButton,
    QVBoxLayout,
)

from app.ui.common.backdrop import FluentDialog
from app.ui.common.icons import icon
from app.ui.theme import MD, SM, XL


def label(text: str = "", role: str = "", *, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    return widget


def rule() -> QFrame:
    frame = QFrame()
    frame.setProperty("role", "rule")
    frame.setFixedHeight(1)
    return frame


def restyle(widget, name: str, value: object) -> None:
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def icon_button(name: str, title: str) -> QToolButton:
    button = QToolButton()
    button.setProperty("compact", True)
    button.setAccessibleName(title)
    button.setToolTip(title)
    button.setIcon(icon(name))
    button.setIconSize(QSize(18, 18))
    return button


class Calendar(QCalendarWidget):
    """保留原生日历键盘导航，替换平台提供的旧式翻月图标。"""

    def showEvent(self, event):
        super().showEvent(event)
        for part, symbol, text in (
            ("prevmonth", "left", "上个月"),
            ("nextmonth", "right", "下个月"),
        ):
            button = self.findChild(QToolButton, f"qt_calendar_{part}")
            if button:
                button.setIcon(icon(symbol))
                button.setAccessibleName(text)
                button.setToolTip(text)


def date_field(name, theme) -> QDateTimeEdit:
    edit = QDateTimeEdit()
    edit.setAccessibleName(name)
    edit.setFont(theme.numeric_font())
    edit.setDisplayFormat("yyyy-MM-dd HH:mm")
    edit.setTimeZone(QTimeZone(8 * 3600))
    edit.setMinimumWidth(edit.fontMetrics().horizontalAdvance("8888-88-88 88:88") + 84)
    edit.setCalendarPopup(True)
    calendar = Calendar()
    calendar.setLocale(QLocale("zh_CN"))
    calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
    calendar.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
    calendar.setMinimumSize(314, 286)
    for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
        calendar.setWeekdayTextFormat(day, QTextCharFormat())
    edit.setCalendarWidget(calendar)
    return edit


class ActionDialog(FluentDialog):
    """中文信息及确认窗口。修改账号之前优先聚焦取消。"""

    def __init__(self, parent, title: str, message: str, *, action: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        body = QFrame()
        body.setObjectName("dialogBody")
        content = QVBoxLayout(body)
        content.setContentsMargins(XL, XL, XL, XL)
        content.setSpacing(MD)
        content.addWidget(label(title, "heading"))
        text = label(message, wrap=True)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        content.addWidget(text)
        layout.addWidget(body)
        layout.addWidget(rule())
        footer = QHBoxLayout()
        footer.setContentsMargins(XL, MD, XL, MD)
        footer.setSpacing(SM)
        self.confirm = QPushButton(action or "知道了")
        self.confirm.setProperty("role", "primary")
        self.confirm.setAutoDefault(not action)
        self.confirm.clicked.connect(self.accept)
        footer.addWidget(self.confirm)
        if action:
            self.cancel = QPushButton("取消")
            self.cancel.setDefault(True)
            self.cancel.clicked.connect(self.reject)
            footer.addWidget(self.cancel)
        layout.addLayout(footer)
        if action:
            self.cancel.setFocus()
        self.finished.connect(self.deleteLater)


def motion_duration(widget, milliseconds):
    hint = QStyle.StyleHint.SH_Widget_Animate
    return milliseconds if widget.style().styleHint(hint) else 0


class CommandButton(QPushButton):
    def __init__(self, symbol, title):
        super().__init__(icon(symbol), title)
        self.setProperty("role", "command")
        self.fade = QVariantAnimation(self)
        self.fade.setDuration(motion_duration(self, 110))
        self.fade.setStartValue(0)
        self.fade.setEndValue(32)
        self.fade.valueChanged.connect(lambda: self.update())

    def enterEvent(self, event):
        super().enterEvent(event)
        self.fade.setDirection(QVariantAnimation.Direction.Forward)
        self.fade.start()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.fade.setDirection(QVariantAnimation.Direction.Backward)
        self.fade.start()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isEnabled() and not self.isDown() and not self.isChecked():
            color = QApplication.palette().color(QPalette.ColorRole.Text)
            color.setAlpha(self.fade.currentValue() or 0)
            with QPainter(self) as painter:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(self.rect(), 4, 4)


class RecordList(QListWidget):
    def __init__(self):
        super().__init__()
        self.bar = QFrame(self.viewport())
        self.bar.setObjectName("selectionBar")
        self.bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.bar.setFixedSize(3, 18)
        self.bar.hide()
        self.slide = QPropertyAnimation(self.bar, b"pos", self)
        self.slide.setDuration(motion_duration(self, 140))
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.currentRowChanged.connect(lambda: self._place_bar(True))
        self.verticalScrollBar().valueChanged.connect(lambda: self._place_bar(False))

    def showEvent(self, event):
        super().showEvent(event)
        self._place_bar(False)

    def _place_bar(self, animate):
        self.slide.stop()
        if self.currentItem() is None:
            self.bar.hide()
            return
        rect = self.visualItemRect(self.currentItem())
        dest = rect.topLeft()
        dest.setY(rect.center().y() - self.bar.height() // 2)
        if animate and self.bar.isVisible():
            self.slide.setStartValue(self.bar.pos())
            self.slide.setEndValue(dest)
            self.slide.start()
        else:
            self.bar.move(dest)
        self.bar.show()
