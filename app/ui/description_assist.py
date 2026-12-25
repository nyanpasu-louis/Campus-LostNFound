"""非阻塞描述整理与人工确认。"""

import re
from dataclasses import replace

from PySide6.QtCore import QDate, QObject, QRunnable, QThreadPool, QTime, Signal, Slot
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
)

from app.core.exceptions import AppError
from app.core.validators import validate_description
from app.integrations.description_parser import DescriptionParser
from app.integrations.local_description import LOCAL_TZ, event_time, local_fields
from app.storage.llm_settings import read_desktop_llm
from app.ui.common.backdrop import FluentDialog
from app.ui.common.widgets import label


class _Signals(QObject):
    ready = Signal(str, object)


class _Request(QRunnable):
    def __init__(self, parser, text):
        super().__init__()
        self.parser = parser
        self.text = text
        self.signals = _Signals()

    def run(self):
        result = self.parser.parse_or_none(self.text)
        self.signals.ready.emit(self.text, result)


class ReviewDialog(FluentDialog):
    def __init__(self, parent, fields, note, date):
        super().__init__(parent)
        self.setWindowTitle("核对整理结果")
        self.setMinimumWidth(500)
        self.fields = fields
        self.base = date.dateTime().toPython().replace(tzinfo=LOCAL_TZ)
        form = QFormLayout(self)
        form.addRow(label(note, "secondary", wrap=True))
        original = QPlainTextEdit(fields.raw_description)
        original.setReadOnly(True)
        original.setFixedHeight(60)
        form.addRow("原文", original)
        self.inputs = {}
        for key, caption in (
            ("item_name", "名称"),
            ("category", "类别"),
            ("color", "颜色"),
            ("brand", "品牌"),
            ("keywords", "特征"),
            ("condition_note", "外观补充"),
            ("event_time_text", "时间"),
            ("location_hint", "地点"),
        ):
            value = getattr(fields, key)
            box = QLineEdit("、".join(value) if key == "keywords" else value or "")
            if key != "keywords":
                box.setMaxLength(64)
            self.inputs[key] = box
            form.addRow(caption, box)
            box.textChanged.connect(self.render_text)
        self.time_hint = label("", "secondary")
        form.addRow(self.time_hint)
        self.preview = QPlainTextEdit()
        self.preview.setFixedHeight(80)
        form.addRow("规范描述", self.preview)
        self.render_text()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确认回填")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.confirm)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def render_text(self):
        values = [box.text().strip() for box in self.inputs.values() if box.text().strip()]
        # 用户直接修改预览后，不再用自动生成的文本覆盖其修改。
        if not self.preview.document().isModified():
            self.preview.setPlainText(
                "，".join(dict.fromkeys(values)) or self.fields.raw_description
            )
        self.when = event_time(self.inputs["event_time_text"].text(), self.base)
        self.time_hint.setText(
            f"将回填 {self.when:%Y-%m-%d %H:%M}（缺失部分沿用表单）"
            if self.when
            else "未识别具体时间，将保留表单时间。"
        )

    def confirm(self):
        try:
            text = validate_description(self.preview.toPlainText(), field="规范描述")
        except AppError as exc:
            self.time_hint.setText(str(exc))
            return
        values = {key: box.text().strip() or None for key, box in self.inputs.items()}
        values["keywords"] = tuple(
            filter(None, re.split(r"[、,，;；]\s*", values["keywords"] or ""))
        )
        self.fields = replace(
            self.fields, **values, normalized_description=text, requires_user_confirmation=False
        )
        self.accept()


class AssistButton(QPushButton):
    def __init__(self, config, editor, category, date, location, title=None):
        super().__init__("AI 智能整理")
        self.editor, self.category, self.date = editor, category, date
        self.location, self.title = location, title
        self.fields = None
        self.config = config
        self.reload_settings()
        self.clicked.connect(self.start)
        self.editor.textChanged.connect(self.reset_fields)

    def reload_settings(self):
        profile = read_desktop_llm(self.config)
        self.endpoint = profile.settings.base_url
        self.parser = DescriptionParser(profile.client())
        self.setToolTip(
            "发送描述到已配置的云端服务" if self.parser.is_available else "未配置云端，使用本地规则"
        )

    def reset_fields(self):
        self.fields = None

    def payload(self):
        if self.fields:
            return dict(
                structured_description=replace(
                    self.fields, category=self.category.text().strip() or None
                ),
                category=self.category.text(),
                raw_description=self.fields.raw_description,
            )
        return dict(
            category=self.category.text(), raw_description=self.editor.toPlainText().strip()
        )

    def start(self):
        try:
            text = validate_description(self.payload()["raw_description"], field="物品描述")
        except AppError as exc:
            QMessageBox.information(self, "AI 智能整理", str(exc))
            return
        if not self.parser.is_available:
            self.review(text, None)
            return
        if (
            QMessageBox.question(self, "云端整理", f"将描述文字发送至 {self.endpoint}，是否继续？")
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.setEnabled(False)
        self.setText("整理中…")
        request = _Request(self.parser, text)
        request.signals.ready.connect(self.review)
        QThreadPool.globalInstance().start(request)

    @Slot(str, object)
    def review(self, text, fields):
        self.setEnabled(True)
        self.setText("AI 智能整理")
        if (
            not self.isVisible()
            or not self.isEnabled()
            or text != self.payload()["raw_description"]
        ):
            return
        if fields is None or fields.is_empty():
            fields = local_fields(text)
            note = "云端未启用或暂不可用，以下为本地规则建议。可修改或取消后手填。"
        else:
            note = "请核对云端建议，确认后才会回填。"
        dialog = ReviewDialog(self, fields, note, self.date)
        if dialog.exec():
            values = dialog.fields
            self.editor.setPlainText(values.normalized_description)
            self.fields = values
            if values.category:
                self.category.setText(values.category)
            if self.title is not None and values.item_name and not self.title.text().strip():
                self.title.setText(values.item_name)
            if values.location_hint:
                self.location.custom.setText(values.location_hint)
            if dialog.when:
                value = dialog.when
                self.date.setDate(QDate(value.year, value.month, value.day))
                self.date.setTime(QTime(value.hour, value.minute))
        dialog.deleteLater()
