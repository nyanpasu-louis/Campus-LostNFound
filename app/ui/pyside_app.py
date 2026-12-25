"""Qt Widgets workbench for the project's local matching workflow."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QDate, QPropertyAnimation, QSize, Qt, QThread, QTime, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QImageReader, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from app.ai.image_processor import ImageProcessor
from app.core.config import AppConfig
from app.core.exceptions import AppError
from app.core.logger import get_logger
from app.models.claim import AppealStatus, ClaimStatus
from app.models.found_item import FoundItem
from app.models.lost_item import LostItem
from app.models.matching import MatchCandidate, MatchResult
from app.models.user import User
from app.services.accounts import Accounts
from app.services.permission_service import Action, PermissionService
from app.ui.common.artwork import BrandMark
from app.ui.common.backdrop import FluentDialog, FluentWindow
from app.ui.common.icons import icon
from app.ui.common.widgets import (
    ActionDialog,
    CommandButton,
    RecordList,
    date_field,
    icon_button,
    motion_duration,
    restyle,
)
from app.ui.common.widgets import label as _label
from app.ui.common.widgets import rule as _rule
from app.ui.description_assist import AssistButton
from app.ui.location_picker import LocationPicker
from app.ui.pages.accounts import AccountDialog, role_name
from app.ui.pages.claim_center import ClaimCenterDialog, QueryHistoryDialog
from app.ui.pages.llm_settings import LLMSettingsDialog
from app.ui.pages.notifications import NotificationCenterDialog
from app.ui.pages.user_admin import UserAdminDialog
from app.ui.result_export import candidate_rows, export_report, save_rows
from app.ui.theme import LG, MD, SM, XL, FluentTheme
from app.ui.validation_matching import (
    SAMPLE_PLACE_ID,
    SAMPLE_QUERY_TIME,
    ValidationMatchingRuntime,
)

PaperTheme = FluentTheme  # Backward-compatible import for existing desktop clients.
LOCAL_TZ = timezone(timedelta(hours=8))
LOGGER = get_logger(__name__)


def _readonly(name: str) -> QPlainTextEdit:
    field = QPlainTextEdit()
    field.setAccessibleName(name)
    field.setReadOnly(True)
    return field


def _preview(label: QLabel, path: str, size: QSize) -> bool:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    if reader.size().isValid():
        reader.setScaledSize(reader.size().scaled(size, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        label.setText("照片无法预览")
        return False
    pixmap = QPixmap.fromImage(image).scaled(
        size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    label.setPixmap(pixmap)
    return True


def _found_status_label(status: str) -> str:
    return {
        "available": "可匹配",
        "reserved": "等待交还",
        "returned": "已归还",
        "closed": "已关闭",
    }.get(status, status)


def _found_details(found: FoundItem) -> str:
    time = found.found_at.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M") if found.found_at else "—"
    state = _found_status_label(found.status.value)
    return (
        f"{found.description}\n\n拾得时间  {time}\n"
        f"拾得地点  {found.location or '—'}\n记录状态  {state}"
    )


class FoundRecordPublishDialog(FluentDialog):
    """发布招领或修改已有的寻物、招领记录。"""

    def __init__(
        self,
        runtime: ValidationMatchingRuntime,
        image_processor: ImageProcessor,
        theme: FluentTheme,
        parent: QWidget | None = None,
        record: FoundItem | LostItem | None = None,
    ) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.image_processor = image_processor
        self.theme = theme
        self.created_item: FoundItem | LostItem | None = None
        self.selected_image_path: Path | None = None
        self.record = record
        lost = isinstance(record, LostItem)
        name = "遗失" if lost else "拾得"
        self.setWindowTitle(("修改" if record else "发布") + name + "信息")
        self.setMinimumWidth(680)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(LG, MD, LG, LG)
        layout.setSpacing(MD)
        panel = QFrame()
        panel.setObjectName("publishPanel")
        content = QVBoxLayout(panel)
        content.setContentsMargins(XL, LG, XL, LG)
        content.setSpacing(MD)
        layout.addWidget(panel)
        header = QHBoxLayout()
        header.addWidget(_label(name + "物品", "heading"), 1)
        content.addLayout(header)
        item = QHBoxLayout()
        item.setSpacing(LG)
        self.photo_tile = QPushButton(icon("photo"), "选择照片")
        self.photo_tile.setObjectName("photoTile")
        self.photo_tile.setAccessibleName("选择" + name + "照片")
        self.photo_tile.setAutoDefault(False)
        self.photo_tile.setFixedSize(162, 152)
        self.photo_tile.setIconSize(QSize(22, 22))
        self.photo_tile.clicked.connect(self._choose_photo)
        item.addWidget(self.photo_tile)
        fields = QVBoxLayout()
        fields.setSpacing(SM)
        self.title_input = QLineEdit()
        self.title_input.setAccessibleName(name + "物品名称")
        self.title_input.setPlaceholderText("物品名称，例如黑色无线耳机盒")
        self.category = QLineEdit()
        self.category.setPlaceholderText("类别（选填）")
        self.category.setAccessibleName("物品类别")
        names = QHBoxLayout()
        names.addWidget(self.title_input, 2)
        names.addWidget(self.category, 1)
        fields.addLayout(names)
        self.description_input = QPlainTextEdit()
        self.description_input.setAccessibleName(name + "物品描述")
        self.description_input.setPlaceholderText("描述物品的颜色、外观或明显特征")
        self.description_input.setFixedHeight(76)
        fields.addWidget(self.description_input)
        self.image_path_input = _label("请添加一张能看清物品特征的照片。", "secondary")
        self.image_path_input.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        fields.addWidget(self.image_path_input)
        item.addLayout(fields, 1)
        content.addLayout(item)
        content.addWidget(_rule())
        when = QHBoxLayout()
        when.addWidget(_label(name + "时间与地点", "section"), 1)
        self.found_time = date_field(name + "时间，中国标准时间", theme)
        now = datetime.now(LOCAL_TZ)
        self.found_time.setDate(QDate(now.year, now.month, now.day))
        self.found_time.setTime(QTime(now.hour, now.minute))
        when.addWidget(self.found_time)
        content.addLayout(when)

        self.location = LocationPicker(wide=True)
        self.location.floor_combo.setFont(theme.numeric_font())
        self.location.room_combo.setFont(theme.numeric_font())
        if self.location.place_combo.count() > 1:
            self.location.place_combo.setCurrentIndex(1)
        content.addWidget(self.location)
        self.assist = AssistButton(runtime.config, self.description_input, self.category,
                                   self.found_time, self.location, self.title_input)
        header.addWidget(self.assist)

        self.message = _label(
            "记录将保存在本机拾得档案。", "secondary", wrap=True
        )
        footer = QHBoxLayout()
        footer.addWidget(self.message, 1)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        save = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        save.setText("发布记录")
        save.setProperty("role", "primary")
        save.setDefault(True)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.buttons.accepted.connect(self._save_record)
        self.buttons.rejected.connect(self.reject)
        footer.addWidget(self.buttons)
        layout.addLayout(footer)
        if record:
            save.setText("保存修改")
            self.title_input.setText(record.title)
            self.description_input.setPlainText(record.description)
            self.assist.fields = record.structured_description
            self.category.setText(record.category or "")
            self.location.custom.setText(record.location or "")
            when = record.lost_at if lost else record.found_at
            if when:
                value = when.astimezone(LOCAL_TZ)
                self.found_time.setDate(QDate(value.year, value.month, value.day))
                self.found_time.setTime(QTime(value.hour, value.minute, value.second))
            if record.image_paths:
                path = Path(record.image_paths[0])
                self._show_photo(
                    path if path.is_absolute() else runtime.image_storage.absolute_path(path)
                )
            else:
                self.image_path_input.setText("未添加照片")
            self.message.setText("修改后需重新匹配，原匹配分数将失效。")
        self.title_input.setFocus()

    def _choose_photo(self) -> None:
        formats = self.runtime.config.ai.allowed_image_formats
        filters = " ".join(f"*.{ext.lstrip('.')}" for ext in formats)
        path, _ = QFileDialog.getOpenFileName(
            self, self.photo_tile.accessibleName(), "", f"图片 ({filters})"
        )
        if not path:
            return
        try:
            validated = self.image_processor.validate(path)
            self.image_processor.load(validated)
        except AppError as exc:
            self._error(str(exc))
            return
        self.selected_image_path = validated
        self._show_photo(validated)

    def _show_photo(self, validated: Path) -> None:
        preview = QLabel()
        if _preview(preview, str(validated), QSize(288, 268)):
            self.photo_tile.setIcon(QIcon(preview.pixmap()))
            self.photo_tile.setIconSize(QSize(144, 134))
            self.photo_tile.setText("")
            self.photo_tile.setToolTip("点击更换照片")
        self.image_path_input.setText(self.fontMetrics().elidedText(
            validated.name, Qt.TextElideMode.ElideMiddle, 314
        ))
        self.image_path_input.setToolTip(str(validated))
        self.message.setText("点击照片可更换，发布后保存在本机。")
        restyle(self.message, "role", "secondary")

    def _error(self, message: str) -> None:
        self.message.setText(message)
        restyle(self.message, "role", "error")

    def _save_record(self) -> None:
        if self.record is None and self.selected_image_path is None:
            self._error("请选择一张拾得物品照片。")
            return
        found_at = self.found_time.dateTime().toPython().replace(tzinfo=LOCAL_TZ)
        try:
            data = self.assist.payload()
            if self.record:
                self.created_item = self.runtime.edit_item(
                    self.record, title=self.title_input.text(), when=found_at,
                    replacement=self.selected_image_path, location=self.location.value(), **data,
                )
            else:
                self.created_item = self.runtime.publish_found_item(
                    title=self.title_input.text(), description=data.pop("raw_description"),
                    image_path=self.selected_image_path, found_at=found_at,
                    location=self.location.value(), **data,
                )
        except AppError as exc:
            self._error(str(exc))
            return
        self.accept()


class MatchWorker(QThread):
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, runtime: ValidationMatchingRuntime, query: dict, parent: QWidget):
        super().__init__(parent)
        self.runtime = runtime
        self.query = query

    def run(self) -> None:
        try:
            if "existing_id" in self.query:
                result = self.runtime.service.run_for_lost_item(
                    self.runtime.actor, self.query["existing_id"]
                )
            else:
                result = self.runtime.run(**self.query)
        except Exception as exc:
            LOGGER.exception("匹配运行失败")
            self.failed.emit(str(exc))
        else:
            self.result_ready.emit(result)


class CardDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        # 整行由自定义控件绘制，保留模型文本供屏幕阅读器读取。
        pass


class CardLabel(QLabel):
    """Keep the original value available when a narrow pane needs an ellipsis."""

    def __init__(self, value: str, role="secondary"):
        super().__init__()
        self.value = value
        self.setProperty("role", role)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAccessibleName(value)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(value)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        visible = self.fontMetrics().elidedText(
            self.value, Qt.TextElideMode.ElideRight, self.contentsRect().width()
        )
        self.setText(visible)
        self.setToolTip(self.value if visible != self.value else "")


class CandidateList(QListWidget):
    """滚动条出现或分栏缩放后，让嵌入卡片始终贴合当前行。"""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.doItemsLayout()
        self.updateEditorGeometries()


class MatchingWindow(FluentWindow):
    signed_out = Signal(str)
    ARCHIVE_BREAKPOINT = 1060

    def __init__(
        self, runtime: ValidationMatchingRuntime, theme: FluentTheme,
        *, accounts: Accounts | None = None, user: User | None = None,
    ) -> None:
        super().__init__()
        self.accounts = accounts
        self.user = user
        self.runtime = runtime
        self.theme = theme
        self.worker: MatchWorker | None = None
        self._closing = False
        self._candidates: tuple[MatchCandidate, ...] = ()
        self._candidate_claim_buttons: dict[int, QPushButton] = {}
        self._claimable_lost_item_id: int | None = None
        self._active_claim_found_ids: set[int] = set()
        self.claim_button: QPushButton | None = None
        self._current_result: MatchResult | None = None
        self._found = {found.id: found for found in runtime.found_items}
        self._images = ImageProcessor(
            allowed_formats=runtime.config.ai.allowed_image_formats,
            max_size_mb=runtime.config.ai.max_image_size_mb,
        )
        self.setWindowTitle("校园寻物通")
        self.resize(1240, 780)
        self.setMinimumSize(780, 590)

        self.dark_mode_action = QAction("深色主题", self)
        self.dark_mode_action.setCheckable(True)
        self.dark_mode_action.setChecked(theme.dark)
        self.dark_mode_action.toggled.connect(theme.apply)

        self.archive_action = QAction("拾得档案", self)
        self.archive_action.setCheckable(True)
        self.archive_dock = self._archive()
        opacity = QGraphicsOpacityEffect(self.archive_dock)
        self.archive_dock.setGraphicsEffect(opacity)
        self.archive_fade = QPropertyAnimation(opacity, b"opacity", self)
        self.archive_fade.setDuration(motion_duration(self, 160))
        self.archive_fade.setStartValue(0.25)
        self.archive_fade.setEndValue(1.0)
        self.archive_dock.hide()
        self.archive_action.toggled.connect(self._toggle_archive)
        QShortcut("Alt+H", self, self._show_technical_info)

        workspace = QWidget()
        workspace.setObjectName("workspace")
        root = QVBoxLayout(workspace)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(self._masthead())
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(1)
        self.left_side = QSplitter(Qt.Orientation.Horizontal)
        self.left_side.setChildrenCollapsible(False)
        self.left_side.setHandleWidth(1)
        self.left_side.setMaximumWidth(440)
        self.left_side.addWidget(self.archive_dock)
        self.query_page = self._query_page()
        self.left_side.addWidget(self.query_page)
        self.split.addWidget(self.left_side)
        self.split.addWidget(self._results_page())
        self.split.setSizes([410, 830])
        self.split.setStretchFactor(1, 1)
        root.addWidget(self.split, 1)
        self.setCentralWidget(workspace)
        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().showMessage("就绪")
        self.notification_timer = None
        if getattr(self, "notifications_button", None) is not None:
            self.notification_timer = QTimer(self)
            self.notification_timer.setInterval(5000)
            self.notification_timer.timeout.connect(self._refresh_notification_count)
            self.notification_timer.start()
        self.found_list.setCurrentRow(0)
        self.description.setFocus()

    def _update_appearance(self, dark: bool) -> None:
        self.appearance.setIcon(icon("sun" if dark else "moon"))
        title = "切换到浅色主题" if dark else "切换到深色主题"
        self.appearance.setAccessibleName(title)
        self.appearance.setToolTip(title)

    def _toggle_archive(self, visible: bool) -> None:
        if visible:
            self._previous_sizes = self.split.sizes()
            self.archive_dock.show()
            self.archive_fade.start()
            self._layout_archive()
            self.found_list.setFocus()
        else:
            self.archive_dock.hide()
            self.left_side.setMinimumWidth(360)
            self.left_side.setMaximumWidth(440)
            self.query_page.show()
            self.split.setSizes(self._previous_sizes)

    def _layout_archive(self) -> None:
        wide = self.width() >= self.ARCHIVE_BREAKPOINT
        self.query_page.setVisible(wide)
        self.left_side.setMaximumWidth(721 if wide else 280)
        self.left_side.setMinimumWidth(601 if wide else 240)
        left = 660 if wide else 280
        self.split.setSizes([left, self.width() - left])
        if wide:
            self.left_side.setSizes([260, left - 260])

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        was_wide = event.oldSize().width() >= self.ARCHIVE_BREAKPOINT
        is_wide = event.size().width() >= self.ARCHIVE_BREAKPOINT
        if self.archive_action.isChecked() and was_wide != is_wide:
            self._layout_archive()

    def _masthead(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(4)
        row.setContentsMargins(MD, 6, MD, SM)
        self.publish_button = CommandButton("plus", "发布拾得信息")
        self.publish_button.clicked.connect(self._open_publish_dialog)
        row.addWidget(self.publish_button)
        archive_button = CommandButton("archive", "拾得档案")
        archive_button.setCheckable(True)
        self.archive_action.toggled.connect(archive_button.setChecked)
        archive_button.clicked.connect(self.archive_action.trigger)
        row.addWidget(archive_button)
        if self.accounts and self.user:
            self.history_button = CommandButton("search", "查询历史")
            self.history_button.clicked.connect(self._open_query_history)
            row.addWidget(self.history_button)
            self.claims_button = CommandButton("user", "认领申请")
            self.claims_button.clicked.connect(self._open_claim_center)
            row.addWidget(self.claims_button)
            self.notifications_button = CommandButton("bell", "消息")
            self.notifications_button.clicked.connect(self._open_notifications)
            row.addWidget(self.notifications_button)
            self._refresh_notification_count()
        self.llm_action = None
        self.admin_button = None
        self.backup_button = None
        self.restore_button = None
        if self.accounts and self.user:
            if PermissionService().can(self.user, Action.MANAGE_USERS):
                self.admin_button = CommandButton("shield", "账号权限管理")
                self.admin_button.clicked.connect(self._manage_users)
                row.addWidget(self.admin_button)
            if PermissionService().can(self.user, Action.BACKUP_DATABASE):
                self.backup_button = CommandButton("archive", "备份数据库")
                self.backup_button.clicked.connect(self._backup_database)
                row.addWidget(self.backup_button)
            if PermissionService().can(self.user, Action.RESTORE_DATABASE):
                self.restore_button = CommandButton("archive", "恢复备份")
                self.restore_button.clicked.connect(self._restore_database)
                row.addWidget(self.restore_button)
            row.addStretch()
            menu = QMenu(self)
            menu.setFont(self.theme.numeric_font())
            identity = f"{self.user.display_name}  /  {self.user.username}"
            menu.addAction(identity.replace("&", "&&")).setEnabled(False)
            menu.addSeparator()
            self.password_action = menu.addAction(icon("lock"), "修改密码")
            self.password_action.triggered.connect(self._change_password)
            if PermissionService().can(self.user, Action.CONFIGURE_LLM):
                self.llm_action = menu.addAction(icon("shield"), "云端大模型 API")
                self.llm_action.triggered.connect(self._configure_llm)
            technical_action = menu.addAction(icon("info"), "技术信息")
            technical_action.triggered.connect(self._show_technical_info)
            menu.addSeparator()
            self.logout_action = menu.addAction(icon("logout"), "退出登录")
            self.logout_action.triggered.connect(lambda: self._logout())
            name = self.fontMetrics().elidedText(
                self.user.username, Qt.TextElideMode.ElideRight, 64
            )
            self.account_button = QPushButton(icon("user"), f"{name} · {role_name(self.user)}")
            self.account_button.setObjectName("accountButton")
            self.account_button.setMenu(menu)
            self.account_button.setToolTip(f"{self.user.username} · 账号选项和技术信息")
            row.addWidget(self.account_button)
        else:
            row.addStretch()
        self.appearance = icon_button("moon", "切换到深色主题")
        self.appearance.clicked.connect(self.dark_mode_action.trigger)
        self.dark_mode_action.toggled.connect(self._update_appearance)
        self._update_appearance(self.theme.dark)
        row.addWidget(self.appearance)
        return row

    def _logout(self, message: str = "") -> None:
        self.accounts.auth.logout()
        self.signed_out.emit(message)
        self.close()

    def _change_password(self) -> None:
        dialog = AccountDialog(self.accounts, user=self.user, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._logout("密码已修改，请使用新密码登录。")
        dialog.deleteLater()

    def _configure_llm(self) -> None:
        if self.accounts is None:
            return
        try:
            dialog = LLMSettingsDialog(self.accounts, self.runtime.config, self)
        except AppError as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.assist.reload_settings()
            mode = "云端整理已启用" if self.assist.parser.is_available else "已使用本地规则"
            self.statusBar().showMessage(f"设置已保存，{mode}。", 6000)
        dialog.deleteLater()

    def _manage_users(self) -> None:
        dialog = UserAdminDialog(self.accounts, self.user, self)
        dialog.exec()
        dialog.deleteLater()

    def _open_claim_center(self) -> None:
        self._show_claim_center()

    def _show_claim_center(self, focus_claim_id: int | None = None) -> None:
        if self.user is None:
            return
        dialog = ClaimCenterDialog(
            self.runtime,
            self.user,
            self.theme,
            self,
            focus_claim_id=focus_claim_id,
        )
        dialog.exec()
        dialog.deleteLater()
        self._refresh_notification_count()

    def _backup_database(self) -> None:
        if self.user is None or self.accounts is None:
            return
        suggested = (
            self.runtime.paths.database_file.parent
            / "backups"
            / f"campus_lost_found_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "备份本机数据库",
            str(suggested),
            "SQLite 数据库 (*.db)",
        )
        if not filename:
            return
        destination = Path(filename)
        if destination.suffix.lower() != ".db":
            destination = destination.with_suffix(".db")
        try:
            backup_path = self.accounts.admin.backup_database(self.user, destination)
        except AppError as exc:
            QMessageBox.warning(self, "数据库备份失败", exc.message)
            return
        QMessageBox.information(
            self,
            "数据库已备份",
            f"备份文件已保存到\n{backup_path}",
        )

    def _restore_database(self) -> None:
        if self.user is None or self.accounts is None:
            return
        backup_dir = self.runtime.paths.database_file.parent / "backups"
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "选择数据库备份",
            str(backup_dir),
            "SQLite 数据库 (*.db)",
        )
        if not filename:
            return
        confirmation = ActionDialog(
            self,
            "恢复数据库备份",
            "恢复会用备份文件替换当前数据库。系统会先自动备份当前数据，完成后需要重新登录。",
            action="恢复数据库",
        )
        if confirmation.exec() != ActionDialog.DialogCode.Accepted:
            return
        try:
            self.accounts.admin.restore_database(self.user, Path(filename))
        except AppError as exc:
            QMessageBox.warning(self, "数据库恢复失败", exc.message)
            return
        self._logout("数据库已恢复，请重新登录。")

    def _refresh_notification_count(self) -> None:
        button = getattr(self, "notifications_button", None)
        if button is None or self.user is None:
            return
        try:
            unread = self.runtime.notifications.count_unread(self.user)
        except AppError:
            unread = 0
        button.setText("消息" if unread == 0 else f"消息 · {unread}")
        button.setToolTip("查看站内消息" if unread == 0 else f"有 {unread} 条未读消息")

    def _open_notifications(self) -> None:
        if self.user is None:
            return
        dialog = NotificationCenterDialog(self.runtime, self.user, self.theme, self)
        result = dialog.exec()
        claim_id = (
            dialog.selected_claim_id
            if result == QDialog.DialogCode.Accepted
            else None
        )
        dialog.deleteLater()
        self._refresh_notification_count()
        if claim_id is not None:
            self._show_claim_center(claim_id)

    def _open_query_history(self) -> None:
        if self.user is None:
            return
        dialog = QueryHistoryDialog(self.runtime, self.user, self)
        dialog.exec()
        if self._current_result and self._current_result.query.lost_item_id in dialog.deleted_ids:
            self._discard_result()
        if dialog.selected_result is not None:
            self._show_result(dialog.selected_result)
            self.statusBar().showMessage("已从查询历史打开保存的匹配结果。", 5000)
        elif dialog.edit_request:
            self._edit_record(dialog.edit_request)
        elif dialog.rematch_id:
            self._start_match({"existing_id": dialog.rematch_id})
        dialog.deleteLater()

    def _submit_claim(self, candidate: MatchCandidate | None = None) -> None:
        if self.user is None or self._current_result is None:
            return
        lost_item_id = self._current_result.query.lost_item_id
        if lost_item_id is None:
            return
        if candidate is None:
            row = self.results.currentRow()
            if not 0 <= row < len(self._candidates):
                return
            candidate = self._candidates[row]
        message, accepted = QInputDialog.getMultiLineText(
            self,
            "提交认领申请",
            "请补充只有失主知道的细节，帮助拾得者核验。",
        )
        if not accepted:
            return
        try:
            claim = self.runtime.claims.submit(
                self.user,
                lost_item_id=lost_item_id,
                found_item_id=candidate.found_item_id,
                message=message.strip(),
            )
        except AppError as exc:
            QMessageBox.warning(self, "认领申请未提交", str(exc))
            self.statusBar().showMessage(str(exc), 6000)
            return
        claim_button = self._candidate_claim_buttons.get(candidate.found_item_id)
        if claim_button is not None:
            claim_button.setText("已提交认领申请")
            claim_button.setToolTip("这条候选已有等待处理的认领申请")
            claim_button.setEnabled(False)
        self.claim_button = claim_button
        QMessageBox.information(
            self,
            "认领申请已提交",
            f"申请编号 #{claim.id} 已保存。\n拾得者登录后可在「认领申请」中处理。",
        )
        self.statusBar().showMessage(
            f"认领申请 #{claim.id} 已提交，等待拾得者处理。",
            8000,
        )

    def _archive(self) -> QWidget:
        archive = QFrame()
        archive.setObjectName("archive")
        archive.setMinimumWidth(240)
        archive.setMaximumWidth(280)
        layout = QVBoxLayout(archive)
        layout.setContentsMargins(LG, LG, LG, LG)
        layout.setSpacing(MD)
        heading = QHBoxLayout()
        heading.addWidget(_label("拾得档案", "heading"), 1)
        close_archive = icon_button("close", "关闭拾得档案")
        close_archive.clicked.connect(self.archive_action.trigger)
        heading.addWidget(close_archive)
        layout.addLayout(heading)
        shortcut = QShortcut("Escape", archive, self.archive_action.trigger)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.archive_count = _label(
            f"{len(self._found)} 条拾得记录 · 发布内容保存在本机", "secondary", wrap=True
        )
        self.archive_count.setFont(self.theme.numeric_font(13))
        layout.addWidget(self.archive_count)
        self.found_list = RecordList()
        self.found_list.setFrameShape(QFrame.Shape.NoFrame)
        self.found_list.setObjectName("records")
        self.found_list.setAccessibleName("拾得记录")
        self.found_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.found_list.setFont(self.theme.numeric_font())
        self.found_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        for item in self.runtime.manifest["items"]:
            found = self._found[int(item["record_id"])]
            state = _found_status_label(found.status.value)
            row = QListWidgetItem(
                f"{item['id']}  ·  {item['source_note']}  ·  {state}"
            )
            row.setData(Qt.ItemDataRole.UserRole, int(item["record_id"]))
            row.setToolTip(str(item["source_note"]))
            self.found_list.addItem(row)
        self.found_list.currentItemChanged.connect(self._show_found_item)
        layout.addWidget(self.found_list, 2)
        layout.addWidget(_rule())
        self.found_preview = _label()
        self.found_preview.setAccessibleName("拾得照片")
        self.found_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.found_preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.found_preview.setFixedHeight(128)
        layout.addWidget(self.found_preview)
        self.found_details = _readonly("拾得记录详情")
        self.found_details.setFont(self.theme.numeric_font())
        layout.addWidget(self.found_details, 2)
        self.close_found_button = QPushButton("关闭这条记录")
        self.close_found_button.setProperty("role", "danger")
        self.close_found_button.clicked.connect(self._close_selected_found_item)
        changes = QHBoxLayout()
        self.edit_found_button = QPushButton("修改")
        self.delete_found_button = QPushButton("删除")
        for button in (self.edit_found_button, self.delete_found_button):
            button.setEnabled(False)
            changes.addWidget(button)
        self.edit_found_button.clicked.connect(self._edit_found)
        self.delete_found_button.clicked.connect(self._delete_found)
        layout.addLayout(changes)
        layout.addWidget(self.close_found_button)
        self.close_found_button.setEnabled(False)
        return archive

    def _query_page(self) -> QWidget:
        self.query_form = QWidget()
        self.query_form.setObjectName("queryForm")
        layout = QVBoxLayout(self.query_form)
        layout.setContentsMargins(LG, LG, LG, LG)
        layout.setSpacing(MD)
        heading = QHBoxLayout()
        heading.addWidget(_label("失物查询", "heading"), 1)
        layout.addLayout(heading)
        self.description = QPlainTextEdit()
        self.description.setAccessibleName("物品描述")
        self.description.setPlaceholderText("例如：银色保温瓶，配黑色杯盖")
        self.description.setFixedHeight(76)
        self.description.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        description_label = _label("物品描述", "section")
        description_label.setBuddy(self.description)
        layout.addWidget(description_label)
        layout.addWidget(self.description)
        self.category = QLineEdit()
        self.category.setPlaceholderText("物品类别（选填）")
        self.category.setAccessibleName("物品类别")
        layout.addWidget(self.category)

        photo_row = QHBoxLayout()
        self.photo_path = QLineEdit()
        self.photo_path.setAccessibleName("失主照片路径")
        self.photo_path.setReadOnly(True)
        self.photo_path.setPlaceholderText("未选择失主照片")
        choose = QPushButton(icon("photo"), "选择照片")
        choose.clicked.connect(self._choose_photo)
        clear = icon_button("close", "清除照片")
        clear.setEnabled(False)
        clear.clicked.connect(self._clear_photo)
        self.photo_path.textChanged.connect(lambda value: clear.setEnabled(bool(value)))
        photo_row.addWidget(self.photo_path, 1)
        photo_row.addWidget(choose)
        photo_row.addWidget(clear)
        layout.addLayout(photo_row)
        self.owner_preview = _label()
        self.owner_preview.setAccessibleName("失主照片预览")
        self.owner_preview.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.owner_preview.hide()
        layout.addWidget(self.owner_preview)
        layout.addWidget(_label("描述和照片至少填写一项。", "secondary"))
        layout.addWidget(_rule())
        self.date = date_field("遗失时间，中国标准时间", self.theme)
        self._set_date(datetime.now(LOCAL_TZ))
        time_row = QHBoxLayout()
        time_label = _label("遗失时间", "section")
        time_label.setBuddy(self.date)
        time_row.addWidget(time_label)
        time_row.addWidget(self.date)
        timezone_label = _label("UTC+8", "secondary")
        timezone_label.setFont(self.theme.numeric_font(13))
        time_row.addWidget(timezone_label)
        time_row.addStretch()
        layout.addLayout(time_row)
        self.location = LocationPicker()
        self.location.floor_combo.setFont(self.theme.numeric_font())
        self.location.room_combo.setFont(self.theme.numeric_font())
        layout.addWidget(self.location)
        self.assist = AssistButton(
            self.runtime.config, self.description, self.category, self.date, self.location
        )
        heading.addWidget(self.assist)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setObjectName("queryScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.query_form)
        self.query_form.setAutoFillBackground(False)
        scroll.viewport().setAutoFillBackground(False)
        scroll.verticalScrollBar().setObjectName("queryScrollBar")
        form_width = self.query_form.minimumSizeHint().width()
        scrollbar_width = scroll.verticalScrollBar().sizeHint().width()
        scroll.setMinimumWidth(form_width + scrollbar_width)

        page = QFrame()
        page.setObjectName("sheet")
        page.setMinimumWidth(360)
        page.setMaximumWidth(440)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(1, 4, 1, 0)
        outer.setSpacing(0)
        outer.addWidget(scroll, 1)
        outer.addWidget(_rule())
        actions = QHBoxLayout()
        actions.setContentsMargins(LG, MD, LG, MD)
        self.query_hint = _label("匹配在本机运行", "secondary", wrap=True)
        actions.addWidget(self.query_hint, 1)
        self.match_button = QPushButton(icon("search", QPalette.ColorRole.Base), "开始匹配")
        self.match_button.setProperty("role", "primary")
        self.match_button.setShortcut("Ctrl+Return")
        self.match_button.setToolTip("开始匹配（Ctrl+Enter）")
        self.match_button.clicked.connect(self._run_matching)
        actions.addWidget(self.match_button)
        outer.addLayout(actions)
        return page

    def _results_page(self) -> QWidget:
        page = QFrame()
        page.setObjectName("resultSheet")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(LG, LG, LG, LG)
        layout.setSpacing(MD)
        heading = QVBoxLayout()
        title = QHBoxLayout()
        title.addWidget(_label("匹配结果", "heading"), 1)
        self.export_button = QPushButton("导出候选")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_candidates)
        title.addWidget(self.export_button)
        evaluation = QPushButton("导出评估")
        menu = QMenu(evaluation)
        self.scores_action = menu.addAction("当前匹配评分明细")
        self.scores_action.setEnabled(False)
        self.scores_action.triggered.connect(lambda: self._export_candidates(True))
        menu.addAction("从评估报告导出汇总与明细…", lambda: export_report(self))
        evaluation.setMenu(menu)
        title.addWidget(evaluation)
        heading.addLayout(title)
        self.result_summary = _label("", "secondary", wrap=True)
        self.result_summary.hide()
        self.result_summary.setFont(self.theme.numeric_font(13))
        heading.addWidget(self.result_summary)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("匹配进度")
        self.progress.hide()
        heading.addWidget(self.progress)
        layout.addLayout(heading)

        self.empty_state = QWidget()
        empty = QVBoxLayout(self.empty_state)
        empty.setSpacing(MD)
        empty.addStretch()
        empty.addWidget(BrandMark(108, records=True), 0, Qt.AlignmentFlag.AlignHCenter)
        empty.addWidget(_label("查找遗失物品", "emptyTitle"), 0, Qt.AlignmentFlag.AlignHCenter)
        hint = _label("填写描述或选择照片，再选择遗失地点并开始匹配。", "secondary", wrap=True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.addWidget(hint)
        empty.addStretch()
        self.results = CandidateList()
        self.results.setObjectName("candidateList")
        self.results.setAccessibleName("匹配候选记录")
        self.results.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.results.setSpacing(4)
        self.results.currentRowChanged.connect(self._show_candidate)
        self.results.setItemDelegate(CardDelegate(self.results))
        self.results.setMinimumHeight(144)
        layout.addWidget(self.results, 1)
        viewport_layout = QVBoxLayout(self.results.viewport())
        viewport_layout.addWidget(self.empty_state)
        self.empty_state.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.details_prompt = _label(
            "点击一条候选记录，查看图文、时间和地点匹配依据。", "secondary"
        )
        self.details_prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.details_prompt.setWordWrap(True)
        self.details_prompt.hide()
        layout.addWidget(self.details_prompt)

        self.details_panel = QFrame()
        self.details_panel.setObjectName("matchDetails")
        self.details_panel.setMaximumHeight(232)
        evidence = QVBoxLayout(self.details_panel)
        evidence.setContentsMargins(MD, MD, MD, MD)
        evidence.setSpacing(SM)
        evidence.addWidget(_label("匹配依据", "section"))
        detail = QHBoxLayout()
        self.candidate_photo = _label("候选照片", "secondary", wrap=True)
        self.candidate_photo.setAccessibleName("候选照片")
        self.candidate_photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.candidate_photo.setFixedSize(96, 96)
        detail.addWidget(self.candidate_photo)
        self.explanation = _readonly("候选匹配依据")
        self.explanation.setFont(self.theme.numeric_font(13))
        self.explanation.setMinimumHeight(96)
        detail.addWidget(self.explanation, 1)
        evidence.addLayout(detail, 1)
        self.details_panel.hide()
        layout.addWidget(self.details_panel)
        return page

    def _set_date(self, value: datetime) -> None:
        self.date.setDate(QDate(value.year, value.month, value.day))
        self.date.setTime(QTime(value.hour, value.minute))

    def _load_sample(self) -> None:
        self._query_feedback()
        self._clear_photo()
        self.category.clear()
        self.location.custom.clear()
        self.description.setPlainText("银色保温壶，黑色杯盖")
        self._set_date(datetime.fromisoformat(SAMPLE_QUERY_TIME))
        self.location.campus_combo.setCurrentIndex(0)
        self.location.select_place(SAMPLE_PLACE_ID)
        self.location.floor_combo.setCurrentIndex(0)
        self.location.room_combo.clearEditText()
        self.description.setFocus()

    def _choose_photo(self) -> None:
        formats = self.runtime.config.ai.allowed_image_formats
        filters = " ".join(f"*.{ext.lstrip('.')}" for ext in formats)
        path, _ = QFileDialog.getOpenFileName(self, "选择失主照片", "", f"图片 ({filters})")
        if not path:
            return
        try:
            path = str(self._images.validate(path))
        except AppError as exc:
            self._query_feedback(str(exc))
            return
        if _preview(self.owner_preview, path, QSize(196, 92)):
            self._query_feedback()
            self.photo_path.setText(path)
            self.owner_preview.show()
        else:
            self._clear_photo()
            self._query_feedback("无法解码所选照片，请重新选择。")

    def _query_feedback(self, error: str = "") -> None:
        self.query_hint.setText(error or "匹配在本机运行")
        restyle(self.query_hint, "role", "error" if error else "secondary")

    def _clear_photo(self) -> None:
        self.photo_path.clear()
        self.owner_preview.clear()
        self.owner_preview.hide()

    def _show_found_item(
        self, item: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        self.edit_found_button.setEnabled(False)
        self.delete_found_button.setEnabled(False)
        if item is not None:
            found = self._found[item.data(Qt.ItemDataRole.UserRole)]
            if found.image_paths:
                _preview(self.found_preview, found.image_paths[0], QSize(156, 128))
            else:
                self.found_preview.clear()
            self.found_details.setPlainText(_found_details(found))
            self.close_found_button.setEnabled(
                found.status.value == "available"
                and self.user is not None
                and (found.finder_id == self.user.id or self.user.is_admin())
            )
            self.edit_found_button.setEnabled(self.close_found_button.isEnabled())
            self.delete_found_button.setEnabled(
                found.status.value in ("available", "closed") and self.user is not None
                and (found.finder_id == self.user.id or self.user.is_admin())
            )
            self.close_found_button.setText(
                "关闭这条记录"
                if found.status.value == "available"
                else f"{_found_status_label(found.status.value)}（不可关闭）"
            )
        else:
            self.found_preview.clear()
            self.found_details.clear()
            self.close_found_button.setEnabled(False)

    def _open_publish_dialog(self) -> None:
        dialog = FoundRecordPublishDialog(self.runtime, self._images, self.theme, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.created_item is None:
            return
        self._append_published_item(dialog.created_item)

    def _append_published_item(self, found: FoundItem) -> None:
        self._found[found.id] = found
        metadata = self.runtime.items_by_id[found.id]
        row = QListWidgetItem(f"{metadata['id']}  ·  {found.title}  ·  可匹配")
        row.setData(Qt.ItemDataRole.UserRole, found.id)
        row.setToolTip(found.description)
        self.found_list.addItem(row)
        self.archive_count.setText(
            f"{self.found_list.count()} 条拾得记录 · 发布内容保存在本机"
        )
        self.found_list.setCurrentItem(row)
        self.statusBar().showMessage("拾得信息已发布，可以开始查找。", 5000)

    def _export_candidates(self, evaluation=False):
        if self._current_result:
            rows = candidate_rows(self._current_result, self._found, evaluation=evaluation)
            save_rows(self, "评分明细" if evaluation else "候选结果", rows)

    def _discard_result(self):
        self._current_result = None
        self.export_button.setEnabled(False)
        self.scores_action.setEnabled(False)
        self._candidates = ()
        self.results.clear()
        self._clear_candidate_details()
        self.result_summary.hide()
        self.empty_state.show()

    def _edit_found(self):
        row = self.found_list.currentItem()
        if row:
            self._edit_record(self._found[row.data(Qt.ItemDataRole.UserRole)])

    def _edit_record(self, record):
        dialog = FoundRecordPublishDialog(self.runtime, self._images, self.theme, self, record)
        dialog.exec()
        saved = dialog.created_item
        dialog.deleteLater()
        if isinstance(saved, LostItem):
            self._start_match({"existing_id": saved.id})
        elif saved:
            self._found[saved.id] = saved
            row = self.found_list.currentItem()
            row.setText(f"{self.runtime.items_by_id[saved.id]['id']}  ·  {saved.title}  ·  可匹配")
            row.setToolTip(saved.description)
            self._show_found_item(row, None)
            self._discard_result()
            self.statusBar().showMessage("拾得记录已更新，请重新匹配。", 5000)

    def _delete_found(self):
        row = self.found_list.currentItem()
        if row is None:
            return
        item_id = row.data(Qt.ItemDataRole.UserRole)
        confirm = ActionDialog(
            self, "删除拾得记录", "将移出拾得档案和匹配结果，保留本机存档。", action="删除"
        )
        if not confirm.exec():
            return
        try:
            self.runtime.delete_found_item(item_id)
        except AppError as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        self.found_list.takeItem(self.found_list.row(row))
        self._found.pop(item_id)
        self.archive_count.setText(f"{self.found_list.count()} 条拾得记录 · 发布内容保存在本机")
        if any(c.found_item_id == item_id for c in self._candidates):
            self._discard_result()
        self.statusBar().showMessage("已删除拾得记录。", 5000)

    def _close_selected_found_item(self) -> None:
        selected = self.found_list.currentItem()
        if selected is None:
            return
        item_id = int(selected.data(Qt.ItemDataRole.UserRole))
        dialog = ActionDialog(
            self,
            "关闭拾得记录",
            "关闭后不再参与匹配，记录和照片会保留在拾得档案中。",
            action="关闭记录",
        )
        if dialog.exec() != ActionDialog.DialogCode.Accepted:
            return
        try:
            closed = self.runtime.close_found_item(item_id)
        except AppError as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        self._found[item_id] = closed
        metadata = self.runtime.items_by_id[item_id]
        selected.setText(f"{metadata['id']}  ·  {closed.title}  ·  已关闭")
        selected.setToolTip(closed.raw_description)
        self.found_list.setCurrentItem(selected)
        self._show_found_item(selected, None)
        self.archive_count.setText(
            f"{self.found_list.count()} 条拾得记录 · 关闭记录仍保存在本机"
        )
        self.statusBar().showMessage("记录已关闭并保留在拾得档案中。", 5000)

    def _run_matching(self) -> None:
        if self.worker is not None:
            return
        data = self.assist.payload()
        raw_text = data.pop("raw_description")
        image_path = self.photo_path.text() or None
        location = self.location.value()
        if not raw_text and not image_path:
            self._query_feedback("填写物品描述或选择一张照片。")
            self.description.setFocus()
            return
        if not location:
            self._query_feedback("请选择校区内的建筑或地点。")
            self.location.place_combo.setFocus()
            return
        if image_path:
            try:
                self._images.validate(image_path)
            except AppError as exc:
                self._query_feedback(str(exc))
                return
        self._query_feedback()
        lost_at = self.date.dateTime().toPython().replace(tzinfo=LOCAL_TZ)
        self._start_match(dict(raw_text=raw_text, image_path=image_path, lost_at=lost_at,
                               location=location, **data))

    def _start_match(self, query):
        if self.accounts:
            self.history_button.setEnabled(False)
        self.archive_dock.setEnabled(False)
        self.export_button.setEnabled(False)
        self.scores_action.setEnabled(False)
        self._current_result = None
        self.results.clear()
        self._candidates = ()
        self._clear_candidate_details()
        self.match_button.setEnabled(False)
        self.publish_button.setEnabled(False)
        if self.accounts:
            self.account_button.setEnabled(False)
        self.query_form.setEnabled(False)
        self.empty_state.hide()
        self.result_summary.show()
        self.result_summary.setText("正在查找可能匹配的拾得记录。")
        self.progress.show()
        self.statusBar().showMessage("匹配中")
        worker = MatchWorker(
            self.runtime,
            query,
            self,
        )
        self.worker = worker
        worker.result_ready.connect(self._show_result)
        worker.failed.connect(self._show_error)
        worker.finished.connect(self._worker_finished)
        worker.start()

    def _worker_finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker = None
        if self._closing:
            self.close()
            return
        if self.accounts:
            self.history_button.setEnabled(True)
        self.archive_dock.setEnabled(True)
        self.query_form.setEnabled(True)
        self.match_button.setEnabled(True)
        self.publish_button.setEnabled(True)
        if self.accounts:
            self.account_button.setEnabled(True)
        self.progress.hide()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is not None:
            self._closing = True
            self.statusBar().showMessage("当前匹配结束后关闭窗口")
            event.ignore()
        else:
            super().closeEvent(event)

    def _show_error(self, message: str) -> None:
        self._current_result = None
        self.result_summary.setText(f"匹配失败。{message}")
        self._clear_candidate_details()
        self.statusBar().showMessage("匹配失败")

    def _show_result(self, result: MatchResult) -> None:
        self.empty_state.hide()
        self.result_summary.show()
        self._current_result = result
        self._candidates = result.candidates
        self.export_button.setEnabled(bool(self._candidates))
        self.scores_action.setEnabled(bool(self._candidates))
        self._candidate_claim_buttons.clear()
        self._claimable_lost_item_id = None
        self._active_claim_found_ids.clear()
        if (
            self.user is not None
            and self.user.id is not None
            and result.query.lost_item_id is not None
        ):
            query_owner = self.runtime.lost_repository.get_by_id(result.query.lost_item_id)
            if (
                query_owner is not None
                and query_owner.id is not None
                and query_owner.owner_id == self.user.id
            ):
                self._claimable_lost_item_id = int(query_owner.id)
                self._active_claim_found_ids = {
                    claim.found_item_id
                    for claim in self.runtime.claims.list_mine(self.user, limit=500)
                    if claim.lost_item_id == query_owner.id
                    and (
                        claim.status in (ClaimStatus.PENDING_REVIEW, ClaimStatus.APPROVED)
                        or claim.appeal_status == AppealStatus.PENDING
                    )
                }
        self.results.clear()
        self._clear_candidate_details()
        for row, candidate in enumerate(self._candidates):
            found = self._found[candidate.found_item_id]
            list_item = QListWidgetItem(
                f"第 {row + 1} 名，{found.title}，{found.location or '地点未填写'}"
            )
            list_item.setData(Qt.ItemDataRole.UserRole, candidate.found_item_id)
            list_item.setToolTip(f"{found.description}")
            list_item.setSizeHint(QSize(0, 116))
            self.results.addItem(list_item)
            self.results.setItemWidget(list_item, self._candidate_card(row + 1, candidate))
        summary = (
            f"找到 {len(self._candidates)} 条可能匹配的拾得记录，点击查看详情。"
            if self._candidates
            else "暂时没有找到符合条件的记录，可以调整描述、时间或地点后再试。"
        )
        for warning in result.warnings:
            summary += "\n" + warning
        self.result_summary.setText(summary)
        self.statusBar().showMessage("查找完成")

    def _show_candidate(self, row: int) -> None:
        if not 0 <= row < len(self._candidates):
            self._clear_candidate_details()
            return
        for index in range(self.results.count()):
            card = self.results.itemWidget(self.results.item(index))
            if card is not None:
                card.setProperty("selected", index == row)
                card.style().unpolish(card)
                card.style().polish(card)
                card.update()
        candidate = self._candidates[row]
        found = self._found[candidate.found_item_id]
        self.details_prompt.hide()
        self.candidate_photo.clear()
        if found.image_paths:
            _preview(self.candidate_photo, found.image_paths[0], self.candidate_photo.size())
        lines = [f"排序分  {candidate.final_score:.4f}", *candidate.explanation]
        self.explanation.setPlainText("\n".join(lines))
        self.claim_button = self._candidate_claim_buttons.get(found.id)
        self.details_panel.show()

    def _clear_candidate_details(self) -> None:
        self.results.clearSelection()
        self.candidate_photo.clear()
        self.explanation.clear()
        self.details_panel.hide()
        self.claim_button = None
        self.details_prompt.setVisible(bool(self._candidates))

    def _show_technical_info(self) -> None:
        model_state = (
            "Chinese-CLIP RN50 权重已就绪"
            if self.runtime.local_model_available
            else "未检测到 Chinese-CLIP 权重，将使用可用的结构化评分"
        )
        ranker_state = (
            "已加载训练后的模态融合排序器"
            if self.runtime.trained_ranker_loaded
            else "使用配置中的固定融合权重"
        )
        ActionDialog(
            self,
            "技术信息",
            f"模型：{model_state}\n排序器：{ranker_state}\n"
            f"候选记录：{len(self.runtime.found_items)} 条\n匹配过程在本机运行。",
        ).exec()

    def _candidate_card(self, rank: int, candidate: MatchCandidate) -> QFrame:
        found = self._found[candidate.found_item_id]
        card = QFrame()
        card.setObjectName("candidateCard")
        card.setProperty("selected", False)
        card.setMinimumHeight(112)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        found_time = (
            found.found_at.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M")
            if found.found_at
            else "时间未填写"
        )
        card.setAccessibleName(
            f"第 {rank} 名，{found.title}，拾得时间 {found_time}，"
            f"拾得地点 {found.location or '未填写'}"
        )

        row = QHBoxLayout(card)
        row.setContentsMargins(MD, SM, MD, SM)
        row.setSpacing(MD)

        rank_label = _label(f"{rank:02d}", "candidate-rank")
        rank_label.setMinimumWidth(32)
        rank_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rank_label.setFont(self.theme.numeric_font(20))
        row.addWidget(rank_label)

        photo = _label("无照片", "secondary", wrap=True)
        photo.setAccessibleName(f"{found.title}照片")
        photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo.setFixedSize(78, 78)
        if found.image_paths:
            _preview(photo, found.image_paths[0], QSize(78, 78))
        row.addWidget(photo)

        content = QVBoxLayout()
        content.setSpacing(4)
        title = CardLabel(found.title, "candidate-title")
        title.setObjectName("candidateTitle")
        title.setFont(self.theme.numeric_font(16))
        content.addWidget(title)
        content.addWidget(CardLabel(" ".join(found.description.split())))
        content.addWidget(CardLabel(f"拾得时间  {found_time}"))
        content.addWidget(CardLabel(f"拾得地点  {found.location or '地点未填写'}"))
        row.addLayout(content, 1)
        claim_button = self._candidate_claim_button(candidate)
        if claim_button is not None:
            row.addWidget(claim_button, 0, Qt.AlignmentFlag.AlignVCenter)
        return card

    def _candidate_claim_button(self, candidate: MatchCandidate) -> QPushButton | None:
        """为当前用户已保存的失物查询生成候选认领按钮。"""
        if self._claimable_lost_item_id is None:
            return None
        found = self._found[candidate.found_item_id]
        button = QPushButton("申请认领")
        button.setObjectName("candidateClaimButton")
        button.setAccessibleName(f"申请认领{found.title}")
        button.setProperty("role", "primary")
        button.setAutoDefault(False)
        button.setMinimumWidth(104)
        self._candidate_claim_buttons[candidate.found_item_id] = button

        if found.status.value != "available":
            button.setText(_found_status_label(found.status.value))
            button.setToolTip("这条拾得记录当前不可认领")
            button.setEnabled(False)
        elif self.user is not None and self.user.id == found.finder_id:
            button.setText("本人拾得记录")
            button.setToolTip("不能认领自己发布的拾得记录")
            button.setEnabled(False)
        elif found.id in self._active_claim_found_ids:
            button.setText("已提交认领申请")
            button.setToolTip("这条候选已有等待处理的认领申请")
            button.setEnabled(False)
        else:
            finder = self.runtime.users.get_by_id(found.finder_id)
            if finder is None or not finder.is_active:
                button.setText("无法认领")
                button.setToolTip("该历史拾得记录没有可登录的拾得者账号")
                button.setEnabled(False)
            else:
                button.clicked.connect(
                    lambda _checked=False, item=candidate: self._submit_claim(item)
                )
                button.setToolTip("填写核验说明后提交认领申请")
        return button


class Desktop:
    """切换账号时重建工作台，不保留上一位用户的查询和匹配结果。"""

    def __init__(self, config: AppConfig, theme: FluentTheme):
        self.config = config
        self.theme = theme
        self.window = None
        self.accounts = Accounts.open(config.resolved_paths().database_file)
        self.accounts.ensure_initial_admin()
        self.login = AccountDialog(self.accounts, load_workspace=self._load_workspace)
        self.login.authenticated.connect(self._open)

    def _load_workspace(self):
        return ValidationMatchingRuntime(
            config=self.config,
            manifest_path=None,
            auth=self.accounts.auth,
        )

    def _open(self, user: User, runtime: ValidationMatchingRuntime) -> None:
        self.window = MatchingWindow(
            runtime, self.theme, accounts=self.accounts, user=user,
        )
        self.window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.window.signed_out.connect(self._return_to_login)
        self.window.show()
        self.login.hide()

    def _return_to_login(self, message: str) -> None:
        self.login.set_mode("login")
        if message:
            self.login.notify(message, "success")
        self.login.show()
        self.window = None


def run_pyside_app(config: AppConfig) -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("校园寻物通")
    theme = FluentTheme(app)
    theme.apply()
    try:
        desktop = Desktop(config, theme)
    except (AppError, OSError, ValueError, KeyError, TypeError) as exc:
        LOGGER.exception("桌面工作台启动失败")
        ActionDialog(None, "启动失败", str(exc)).exec()
        return 2
    startup_log = os.environ.pop("CAMPUS_STARTUP_LOG", None)
    if startup_log:
        path = Path(startup_log)
        desktop.login.add_startup_log(path.read_text(encoding="utf-8", errors="replace"))
    desktop.login.show()
    if startup_log:
        path.with_suffix(".ready").touch()
    return int(app.exec())
