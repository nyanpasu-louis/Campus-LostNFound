"""当前账号的站内消息收件箱。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.exceptions import AppError
from app.models.notification import Notification
from app.models.user import User
from app.ui.common.backdrop import FluentDialog
from app.ui.common.widgets import label
from app.ui.theme import LG, MD, SM, XL, FluentTheme

if TYPE_CHECKING:
    from app.ui.validation_matching import ValidationMatchingRuntime


class NotificationCenterDialog(FluentDialog):
    """展示当前账号收到的消息，并支持单条或批量标记已读。"""

    def __init__(
        self,
        runtime: ValidationMatchingRuntime,
        user: User,
        theme: FluentTheme,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.user = user
        self.theme = theme
        self._rows: list[Notification] = []
        self.selected_claim_id: int | None = None
        self.setWindowTitle("消息通知")
        self.resize(760, 480)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(XL, LG, XL, LG)
        outer.setSpacing(MD)
        header = QHBoxLayout()
        header.addWidget(label("消息通知", "heading"))
        header.addStretch()
        self.mark_all_button = QPushButton("全部标为已读")
        self.mark_all_button.clicked.connect(self._mark_all_read)
        header.addWidget(self.mark_all_button)
        outer.addLayout(header)

        content = QHBoxLayout()
        content.setSpacing(MD)
        self.list = QListWidget()
        self.list.setAccessibleName("消息通知列表")
        self.list.setMinimumWidth(280)
        self.list.currentRowChanged.connect(self._selection_changed)
        self.list.itemDoubleClicked.connect(lambda _item: self._open_related_claim())
        self.details = QPlainTextEdit()
        self.details.setAccessibleName("消息通知详情")
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("选择一条消息查看详情")
        content.addWidget(self.list, 2)
        content.addWidget(self.details, 3)
        outer.addLayout(content, 1)

        footer = QHBoxLayout()
        footer.setSpacing(SM)
        self.mark_read_button = QPushButton("标为已读")
        self.mark_read_button.setEnabled(False)
        self.mark_read_button.clicked.connect(self._mark_selected_read)
        footer.addWidget(self.mark_read_button)
        self.open_claim_button = QPushButton("查看认领申请")
        self.open_claim_button.setProperty("role", "primary")
        self.open_claim_button.setEnabled(False)
        self.open_claim_button.clicked.connect(self._open_related_claim)
        footer.addWidget(self.open_claim_button)
        footer.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        footer.addWidget(buttons)
        outer.addLayout(footer)
        self._refresh()

    def _refresh(self, *, selected_id: int | None = None) -> None:
        self._rows = self.runtime.notifications.list_for_user(self.user, limit=200)
        self.list.clear()
        for notification in self._rows:
            marker = "●  " if not notification.is_read else "    "
            when = notification.created_at.astimezone().strftime("%m-%d %H:%M")
            item = QListWidgetItem(f"{marker}{notification.title}\n       {when}")
            item.setData(Qt.ItemDataRole.UserRole, notification.id)
            self.list.addItem(item)
        if self._rows:
            target = next(
                (i for i, item in enumerate(self._rows) if item.id == selected_id),
                0,
            )
            self.list.setCurrentRow(target)
        else:
            self.details.clear()
            self.mark_read_button.setEnabled(False)
            self.open_claim_button.setEnabled(False)
        self.mark_all_button.setEnabled(any(not item.is_read for item in self._rows))

    def _selected(self) -> Notification | None:
        current = self.list.currentItem()
        if current is None:
            return None
        notification_id = current.data(Qt.ItemDataRole.UserRole)
        return next((row for row in self._rows if row.id == notification_id), None)

    def _selection_changed(self, row: int) -> None:
        del row
        notification = self._selected()
        if notification is None:
            self.details.clear()
            self.mark_read_button.setEnabled(False)
            self.open_claim_button.setEnabled(False)
            return
        when = notification.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
        self.details.setPlainText(
            f"{notification.title}\n{when}\n\n{notification.message}"
        )
        self.mark_read_button.setEnabled(not notification.is_read)
        self.open_claim_button.setEnabled(notification.related_claim_id is not None)

    def _open_related_claim(self) -> None:
        notification = self._selected()
        if notification is None or notification.related_claim_id is None:
            return
        try:
            if notification.id is not None and not notification.is_read:
                self.runtime.notifications.mark_read(self.user, notification.id)
            self.selected_claim_id = notification.related_claim_id
            self.accept()
        except AppError as exc:
            self.details.setPlainText(exc.message)

    def _mark_selected_read(self) -> None:
        notification = self._selected()
        if notification is None or notification.id is None:
            return
        try:
            self.runtime.notifications.mark_read(self.user, notification.id)
            self._refresh(selected_id=notification.id)
        except AppError as exc:
            self.details.setPlainText(exc.message)

    def _mark_all_read(self) -> None:
        try:
            self.runtime.notifications.mark_all_read(self.user)
            self._refresh(selected_id=(self._selected().id if self._selected() else None))
        except AppError as exc:
            self.details.setPlainText(exc.message)


__all__ = ["NotificationCenterDialog"]
