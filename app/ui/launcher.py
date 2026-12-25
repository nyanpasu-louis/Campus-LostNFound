"""PySide6 startup progress and diagnostics for the Windows desktop launcher."""

import codecs
import os
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.paths import PROJECT_ROOT
from app.ui.common.artwork import BrandMark
from app.ui.common.backdrop import FluentWindow
from app.ui.common.widgets import label
from app.ui.theme import LG, SM, XL, XXL, FluentTheme

STAGES = {
    "[Setup] Python": "正在检查 Python 环境",
    "[Setup] Checking": "正在检查桌面组件",
    "[Setup] Local": "正在准备本地模型依赖",
    "[Run]": "正在加载应用",
    "[OK]": "正在检查运行环境",
}


class StartupWindow(FluentWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("校园寻物通 · 启动")
        self.setMinimumWidth(540)
        panel = QWidget()
        self.setCentralWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(XXL, XL, XXL, XL)
        layout.setSpacing(LG)
        header = QHBoxLayout()
        header.setSpacing(LG)
        header.addWidget(BrandMark(76))
        brand = QVBoxLayout()
        brand.setSpacing(SM)
        brand.addWidget(label("校园寻物通", "title"))
        brand.addWidget(label("Campus Lost & Found", "imprint"))
        header.addLayout(brand, 1)
        layout.addLayout(header)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        row = QHBoxLayout()
        self.status = label("正在准备启动", "section")
        row.addWidget(self.status, 1)
        self.details = QPushButton("查看日志")
        self.details.setProperty("role", "link")
        self.details.setCheckable(True)
        self.details.toggled.connect(self.toggle_log)
        row.addWidget(self.details)
        self.close_button = QPushButton("关闭")
        self.close_button.clicked.connect(self.close)
        self.close_button.hide()
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self.log = QPlainTextEdit()
        self.log.setAccessibleName("启动日志")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(215)
        self.log.hide()
        layout.addWidget(self.log, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.running = False
        self.ready = False
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.partial = ""

    def toggle_log(self, visible):
        self.details.setText("收起日志" if visible else "查看日志")
        self.log.setVisible(visible)
        self.adjustSize()

    def append(self, text):
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        self.log.setTextCursor(cursor)
        lines = (self.partial + text).split("\n")
        self.partial = lines.pop()
        for line in lines:
            for prefix, title in STAGES.items():
                if line.startswith(prefix):
                    self.status.setText(title)
                    break

    def fail(self, message):
        self.timer.stop()
        self.running = False
        self.status.setText("启动失败，请查看日志")
        self.progress.hide()
        self.append(f"\n{message}")
        self.close_button.show()
        self.details.setChecked(True)
        self.showNormal()
        self.adjustSize()

    def start(self, path):
        self.path = path
        env = dict(
            os.environ,
            CAMPUS_LAUNCH_NO_PAUSE="1",
            CAMPUS_STARTUP_LOG=str(path),
            PYTHONIOENCODING="utf-8",
            PYTHONUNBUFFERED="1",
        )
        try:
            with path.open("wb") as output:
                self.stream = path.open("rb")
                self.process = subprocess.Popen(
                    ["cmd.exe", "/d", "/c", "start.bat"],
                    cwd=PROJECT_ROOT,
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                )
        except OSError as exc:
            if hasattr(self, "stream"):
                self.stream.close()
            self.fail(str(exc))
            return
        self.running = True
        self.timer.start(100)

    def refresh(self):
        code = self.process.poll()
        if not self.ready or code:
            chunk = self.decoder.decode(self.stream.read(), final=code is not None)
            if chunk:
                self.append(chunk)
        if code is not None:
            self.timer.stop()
            self.stream.close()
            self.running = False
            if code:
                self.fail(f"程序退出，错误代码 {code}")
            else:
                QApplication.quit()
        elif not self.ready and self.path.with_suffix(".ready").exists():
            self.ready = True
            self.hide()
            self.timer.setInterval(800)

    def closeEvent(self, event):
        if self.running:
            event.ignore()
            self.showMinimized()
        else:
            super().closeEvent(event)


def run():
    app = QApplication([])
    app.setApplicationName("校园寻物通")
    theme = FluentTheme(app)
    theme.apply()
    window = StartupWindow()
    window.show()
    with tempfile.TemporaryDirectory() as folder:
        window.start(Path(folder) / "startup.log")
        return app.exec()
