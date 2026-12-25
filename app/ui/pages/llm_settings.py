"""管理员的云端描述整理配置。"""

from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from app.ui.common.widgets import label
from app.ui.pages.accounts import PasswordField, TaskDialog
from app.ui.theme import MD, XL


class LLMSettingsDialog(TaskDialog):
    def __init__(self, accounts, config, parent=None):
        super().__init__(parent)
        self.accounts = accounts
        self.config = config
        self.settings, has_key, unreadable = accounts.admin.llm_settings(
            accounts.auth.current_user(), config
        )
        self.setWindowTitle("云端大模型 API")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(XL, XL, XL, XL)
        layout.setSpacing(MD)
        layout.addWidget(label("云端大模型 API", "heading"))
        layout.addWidget(
            label(
                "用于所有账号的 AI 智能整理。仅在用户确认后发送物品描述，不上传照片。",
                "secondary",
                wrap=True,
            )
        )
        self.enabled = QCheckBox("启用云端整理")
        self.enabled.setChecked(self.settings.enabled)
        layout.addWidget(self.enabled)
        form = QFormLayout()
        form.setSpacing(MD)
        layout.addLayout(form)
        self.url = QLineEdit(self.settings.base_url)
        self.url.setPlaceholderText("https://api.example.com/v1")
        form.addRow("接口地址", self.url)
        form.addRow(
            label("兼容 OpenAI Chat Completions，自动补全 /chat/completions。", "secondary")
        )
        self.model = QLineEdit(self.settings.model)
        self.model.setPlaceholderText("服务商提供的模型 ID")
        form.addRow("模型名称", self.model)
        self.key = PasswordField()
        self.key.setPlaceholderText("已配置，留空沿用原密钥" if has_key else "输入 API Key")
        form.addRow("API Key", self.key)
        self.clear_key = QCheckBox("清除桌面密钥并关闭云端")
        self.clear_key.setEnabled(has_key or unreadable)
        self.clear_key.toggled.connect(self._clear_changed)
        form.addRow("", self.clear_key)
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 300)
        self.timeout.setValue(round(self.settings.timeout_seconds))
        self.timeout.setSuffix(" 秒")
        form.addRow("请求超时", self.timeout)
        self.retries = QSpinBox()
        self.retries.setRange(0, 10)
        self.retries.setValue(self.settings.max_retries)
        self.retries.setSuffix(" 次")
        form.addRow("最大重试", self.retries)
        layout.addWidget(
            label(
                "密钥由当前 Windows 用户加密保存。更换接口需重新输入密钥。"
                "测试连接仅发送“请只回复 OK”，可能产生少量费用。",
                "secondary",
                wrap=True,
            )
        )
        layout.addWidget(self.progress)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        self.test = QPushButton("测试连接")
        self.test.clicked.connect(self._test)
        buttons.addWidget(self.test)
        buttons.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.save = QPushButton("保存设置")
        self.save.setProperty("role", "primary")
        self.save.clicked.connect(self._save)
        buttons.addWidget(self.save)
        for button in (self.test, cancel, self.save):
            button.setAutoDefault(False)
        layout.addLayout(buttons)
        if unreadable:
            self.notify("无法读取原设置，当前使用本地规则。保存将覆盖原设置。", "error")
        for edit in (self.url, self.model, self.key):
            edit.textEdited.connect(lambda _: self.notify(""))

    def _clear_changed(self, clear):
        if clear:
            self.enabled.setChecked(False)
            self.key.clear()
        self.enabled.setEnabled(not clear)
        self.key.setEnabled(not clear)
        self.test.setEnabled(not clear)

    def _values(self):
        return replace(
            self.settings,
            enabled=self.enabled.isChecked(),
            base_url=self.url.text(),
            model=self.model.text(),
            timeout_seconds=self.timeout.value(),
            max_retries=self.retries.value(),
        )

    def _test(self):
        values, key = self._values(), self.key.text()
        self.start_task(
            "正在测试连接，单次超时不超过 15 秒…",
            lambda: self.accounts.admin.test_llm_connection(
                self.accounts.auth.current_user(), self.config, values, key
            ),
            lambda _: self.notify("连接成功。点击保存设置后生效。", "success"),
        )

    def _save(self):
        values, key, clear = self._values(), self.key.text(), self.clear_key.isChecked()
        self.start_task(
            "正在保存…",
            lambda: self.accounts.admin.save_llm_settings(
                self.accounts.auth.current_user(), self.config, values, key, clear=clear
            ),
            lambda _: self.accept(),
        )
