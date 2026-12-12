"""Qt Widgets workbench for the project's local matching workflow."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QDate, QSize, Qt, QThread, QTime, QTimeZone, Signal
from PySide6.QtGui import QCloseEvent, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.ai.image_processor import ImageProcessor
from app.core.config import AppConfig
from app.core.exceptions import AppError
from app.core.logger import get_logger
from app.models.found_item import FoundItem
from app.models.matching import MatchCandidate, MatchResult
from app.ui.location_picker import LocationPicker
from app.ui.theme import LG, MD, SM, PaperTheme
from app.ui.validation_matching import (
    DEFAULT_MANIFEST,
    DEMO_PLACE_ID,
    DEMO_QUERY_TIME,
    ValidationMatchingRuntime,
)

LOCAL_TZ = timezone(timedelta(hours=8))
LOGGER = get_logger(__name__)


def _label(text: str = "", role: str = "", *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setProperty("role", role)
    label.setWordWrap(wrap)
    return label


def _rule() -> QFrame:
    frame = QFrame()
    frame.setProperty("role", "rule")
    frame.setFixedHeight(1)
    return frame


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


def _found_details(found: FoundItem) -> str:
    time = found.found_at.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M") if found.found_at else "—"
    return f"{found.raw_description}\n\n拾得时间  {time}\n拾得地点  {found.location or '—'}"


class FoundRecordPublishDialog(QDialog):
    """Publish and persist one image-plus-text found record."""

    def __init__(
        self,
        runtime: ValidationMatchingRuntime,
        image_processor: ImageProcessor,
        theme: PaperTheme,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.image_processor = image_processor
        self.theme = theme
        self.created_item: FoundItem | None = None
        self.selected_image_path: Path | None = None
        self.setWindowTitle("发布拾得信息")
        self.setMinimumWidth(680)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.title_input = QLineEdit()
        self.title_input.setAccessibleName("拾得物品名称")
        self.title_input.setPlaceholderText("例如：黑色无线耳机盒")
        form.addRow("物品名称", self.title_input)

        self.description_input = QPlainTextEdit()
        self.description_input.setAccessibleName("拾得物品描述")
        self.description_input.setPlaceholderText("描述颜色、外观或明显特征")
        self.description_input.setFixedHeight(76)
        form.addRow("物品描述", self.description_input)

        photo_row = QHBoxLayout()
        self.image_path_input = QLineEdit()
        self.image_path_input.setAccessibleName("拾得照片路径")
        self.image_path_input.setReadOnly(True)
        self.image_path_input.setPlaceholderText("选择一张拾得物品照片")
        choose_photo = QPushButton("选择照片")
        choose_photo.clicked.connect(self._choose_photo)
        photo_row.addWidget(self.image_path_input, 1)
        photo_row.addWidget(choose_photo)
        form.addRow("拾得照片", photo_row)

        self.found_time = QDateTimeEdit()
        self.found_time.setAccessibleName("拾得时间，中国标准时间")
        self.found_time.setFont(theme.numeric_font())
        self.found_time.setCalendarPopup(True)
        self.found_time.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.found_time.setTimeZone(QTimeZone(8 * 3600))
        now = datetime.now(LOCAL_TZ)
        self.found_time.setDate(QDate(now.year, now.month, now.day))
        self.found_time.setTime(QTime(now.hour, now.minute))
        form.addRow("拾得时间", self.found_time)

        self.location = LocationPicker()
        self.location.floor_combo.setFont(theme.numeric_font())
        self.location.room_combo.setFont(theme.numeric_font())
        if self.location.place_combo.count() > 1:
            self.location.place_combo.setCurrentIndex(1)
        form.addRow("拾得地点", self.location)
        layout.addLayout(form)

        self.message = _label(
            "照片、名称、描述、时间和地点会保存到本机拾得档案。", "secondary", wrap=True
        )
        layout.addWidget(self.message)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("发布记录")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.buttons.accepted.connect(self._save_record)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _choose_photo(self) -> None:
        formats = self.runtime.config.ai.allowed_image_formats
        filters = " ".join(f"*.{ext.lstrip('.')}" for ext in formats)
        path, _ = QFileDialog.getOpenFileName(self, "选择拾得照片", "", f"图片 ({filters})")
        if not path:
            return
        try:
            validated = self.image_processor.validate(path)
            self.image_processor.load(validated)
        except AppError as exc:
            QMessageBox.warning(self, "无法使用照片", str(exc))
            return
        self.selected_image_path = validated
        self.image_path_input.setText(validated.name)
        self.image_path_input.setToolTip(str(validated))

    def _save_record(self) -> None:
        if self.selected_image_path is None:
            QMessageBox.warning(self, "缺少拾得照片", "请选择一张拾得物品照片。")
            return
        found_at = self.found_time.dateTime().toPython().replace(tzinfo=LOCAL_TZ)
        try:
            self.created_item = self.runtime.publish_found_item(
                title=self.title_input.text(),
                description=self.description_input.toPlainText(),
                image_path=self.selected_image_path,
                found_at=found_at,
                location=self.location.value(),
            )
        except AppError as exc:
            QMessageBox.warning(self, "无法发布记录", str(exc))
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
            result = self.runtime.run(**self.query)
        except Exception as exc:
            LOGGER.exception("匹配运行失败")
            self.failed.emit(str(exc))
        else:
            self.result_ready.emit(result)


class MatchingWindow(QMainWindow):
    def __init__(self, runtime: ValidationMatchingRuntime, theme: PaperTheme) -> None:
        super().__init__()
        self.runtime = runtime
        self.theme = theme
        self.worker: MatchWorker | None = None
        self._closing = False
        self._candidates: tuple[MatchCandidate, ...] = ()
        self._found = {found.id: found for found in runtime.found_items}
        self._images = ImageProcessor(
            allowed_formats=runtime.config.ai.allowed_image_formats,
            max_size_mb=runtime.config.ai.max_image_size_mb,
        )
        self.setWindowTitle("校园寻物通")
        self.resize(1240, 780)
        self.setMinimumSize(780, 590)

        self.view_menu = self.menuBar().addMenu("视图(&V)")
        self.dark_mode_action = self.view_menu.addAction("深色主题")
        self.dark_mode_action.setCheckable(True)
        self.dark_mode_action.toggled.connect(theme.apply)
        help_menu = self.menuBar().addMenu("帮助(&H)")
        technical_action = help_menu.addAction("技术信息")
        technical_action.triggered.connect(self._show_technical_info)

        self.archive_dock = QDockWidget("拾得档案", self)
        self.archive_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.archive_dock.setWidget(self._archive())
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.archive_dock)
        self.archive_dock.hide()
        self.archive_action = self.archive_dock.toggleViewAction()
        self.view_menu.addAction(self.archive_action)

        workspace = QWidget()
        workspace.setObjectName("workspace")
        root = QVBoxLayout(workspace)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(self._masthead())
        root.addWidget(_rule())
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(1)
        self.split.addWidget(self._query_page())
        self.split.addWidget(self._results_page())
        self.split.setSizes([400, 768])
        root.addWidget(self.split, 1)
        self.setCentralWidget(workspace)
        self.statusBar().showMessage("就绪")
        self.found_list.setCurrentRow(0)

    def _masthead(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(LG, MD, LG, MD)
        brand = QVBoxLayout()
        brand.setSpacing(SM)
        brand.addWidget(_label("校园寻物通", "title"))
        brand.addWidget(_label("发布拾得信息，查找可能匹配的失物", "secondary"))
        row.addLayout(brand)
        row.addStretch()
        self.publish_button = QPushButton("发布拾得信息")
        self.publish_button.clicked.connect(self._open_publish_dialog)
        row.addWidget(self.publish_button)
        row.addSpacing(SM)
        archive_button = QPushButton("拾得档案")
        archive_button.clicked.connect(self.archive_action.trigger)
        row.addWidget(archive_button)
        return row

    def _archive(self) -> QWidget:
        archive = QWidget()
        archive.setObjectName("archive")
        archive.setMinimumWidth(190)
        layout = QVBoxLayout(archive)
        layout.setContentsMargins(LG, LG, LG, LG)
        layout.setSpacing(MD)
        self.archive_count = _label(
            f"{len(self._found)} 条拾得记录 · 发布内容保存在本机", "secondary", wrap=True
        )
        self.archive_count.setFont(self.theme.numeric_font(13))
        layout.addWidget(self.archive_count)
        self.found_list = QListWidget()
        self.found_list.setObjectName("records")
        self.found_list.setAccessibleName("拾得记录")
        self.found_list.setFont(self.theme.numeric_font())
        self.found_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        for item in self.runtime.manifest["items"]:
            row = QListWidgetItem(f"{item['id']}  ·  {item['source_note']}")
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
        return archive

    def _query_page(self) -> QWidget:
        self.query_form = QWidget()
        self.query_form.setObjectName("sheet")
        layout = QVBoxLayout(self.query_form)
        layout.setContentsMargins(LG, LG, LG, LG)
        layout.setSpacing(MD)
        heading = QHBoxLayout()
        heading.addWidget(_label("失物查询", "heading"), 1)
        if self.runtime.bundled_samples:
            sample = QPushButton("填入示例")
            sample.clicked.connect(self._load_sample)
            heading.addWidget(sample)
        layout.addLayout(heading)
        layout.addWidget(_rule())
        self.description = QPlainTextEdit()
        self.description.setAccessibleName("物品描述")
        self.description.setPlaceholderText("例如：银色保温瓶，配黑色杯盖")
        self.description.setFixedHeight(76)
        description_label = _label("物品描述", "section")
        description_label.setBuddy(self.description)
        layout.addWidget(description_label)
        layout.addWidget(self.description)

        photo_row = QHBoxLayout()
        self.photo_path = QLineEdit()
        self.photo_path.setAccessibleName("失主照片路径")
        self.photo_path.setReadOnly(True)
        self.photo_path.setPlaceholderText("未选择失主照片")
        choose = QPushButton("选择照片")
        choose.clicked.connect(self._choose_photo)
        clear = QPushButton("清除")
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
        self.date = QDateTimeEdit()
        self.date.setFont(self.theme.numeric_font())
        self.date.setAccessibleName("遗失时间，中国标准时间")
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.date.setTimeZone(QTimeZone(8 * 3600))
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
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.query_form)
        scroll.verticalScrollBar().setObjectName("queryScrollBar")
        form_width = self.query_form.minimumSizeHint().width()
        scrollbar_width = scroll.verticalScrollBar().sizeHint().width()
        scroll.setMinimumWidth(form_width + scrollbar_width)

        page = QWidget()
        page.setObjectName("sheet")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(scroll, 1)
        outer.addWidget(_rule())
        actions = QHBoxLayout()
        actions.setContentsMargins(LG, MD, LG, MD)
        actions.addWidget(_label("查询仅在本机处理", "secondary"), 1)
        self.match_button = QPushButton("开始匹配")
        self.match_button.setProperty("role", "primary")
        self.match_button.setShortcut("Ctrl+Return")
        self.match_button.setToolTip("开始匹配（Ctrl+Enter）")
        self.match_button.clicked.connect(self._run_matching)
        actions.addWidget(self.match_button)
        outer.addLayout(actions)
        return page

    def _results_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("sheet")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(LG, LG, LG, LG)
        layout.setSpacing(MD)
        heading = QVBoxLayout()
        heading.addWidget(_label("匹配结果", "heading"))
        self.result_summary = _label(
            "填写物品描述或选择照片，查找可能匹配的拾得记录。", "secondary", wrap=True
        )
        self.result_summary.setFont(self.theme.numeric_font(13))
        heading.addWidget(self.result_summary)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("匹配进度")
        self.progress.hide()
        heading.addWidget(self.progress)
        layout.addLayout(heading)

        self.results = QListWidget()
        self.results.setObjectName("candidateList")
        self.results.setAccessibleName("匹配候选记录")
        self.results.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.results.setSpacing(SM)
        self.results.currentRowChanged.connect(self._show_candidate)
        self.results.setMinimumHeight(224)
        layout.addWidget(self.results, 1)

        self.details_prompt = _label(
            "点击一条候选记录，查看图文、时间和地点匹配依据。", "secondary"
        )
        self.details_prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.details_prompt.setMinimumHeight(76)
        layout.addWidget(self.details_prompt)

        self.details_panel = QFrame()
        self.details_panel.setObjectName("matchDetails")
        evidence = QVBoxLayout(self.details_panel)
        evidence.setContentsMargins(MD, MD, MD, MD)
        evidence.setSpacing(SM)
        evidence.addWidget(_label("匹配依据", "section"))
        detail = QHBoxLayout()
        self.candidate_photo = _label("候选照片", "secondary", wrap=True)
        self.candidate_photo.setAccessibleName("候选照片")
        self.candidate_photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.candidate_photo.setFixedSize(112, 104)
        detail.addWidget(self.candidate_photo)
        self.explanation = _readonly("候选匹配依据")
        self.explanation.setFont(self.theme.numeric_font(13))
        self.explanation.setMinimumHeight(112)
        detail.addWidget(self.explanation, 1)
        evidence.addLayout(detail, 1)
        self.details_panel.hide()
        layout.addWidget(self.details_panel)
        return page

    def _set_date(self, value: datetime) -> None:
        self.date.setDate(QDate(value.year, value.month, value.day))
        self.date.setTime(QTime(value.hour, value.minute))

    def _load_sample(self) -> None:
        self._clear_photo()
        self.description.setPlainText("银色保温壶，黑色杯盖")
        self._set_date(datetime.fromisoformat(DEMO_QUERY_TIME))
        self.location.campus_combo.setCurrentIndex(0)
        self.location.select_place(DEMO_PLACE_ID)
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
            QMessageBox.warning(self, "无法使用照片", str(exc))
            return
        if _preview(self.owner_preview, path, QSize(196, 92)):
            self.photo_path.setText(path)
            self.owner_preview.show()
        else:
            self._clear_photo()
            QMessageBox.warning(self, "无法使用照片", "无法解码所选照片。")

    def _clear_photo(self) -> None:
        self.photo_path.clear()
        self.owner_preview.clear()
        self.owner_preview.hide()

    def _show_found_item(
        self, item: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if item is not None:
            found = self._found[item.data(Qt.ItemDataRole.UserRole)]
            _preview(self.found_preview, found.image_paths[0], QSize(156, 128))
            self.found_details.setPlainText(_found_details(found))

    def _open_publish_dialog(self) -> None:
        dialog = FoundRecordPublishDialog(self.runtime, self._images, self.theme, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.created_item is None:
            return
        self._append_published_item(dialog.created_item)

    def _append_published_item(self, found: FoundItem) -> None:
        self._found[found.id] = found
        metadata = self.runtime.items_by_id[found.id]
        row = QListWidgetItem(f"{metadata['id']}  ·  {found.title}")
        row.setData(Qt.ItemDataRole.UserRole, found.id)
        row.setToolTip(found.raw_description)
        self.found_list.addItem(row)
        self.archive_count.setText(
            f"{self.found_list.count()} 条拾得记录 · 发布内容保存在本机"
        )
        self.found_list.setCurrentItem(row)
        self.statusBar().showMessage("拾得信息已发布，可以开始查找。", 5000)

    def _run_matching(self) -> None:
        if self.worker is not None:
            return
        raw_text = self.description.toPlainText().strip()
        image_path = self.photo_path.text() or None
        location = self.location.value()
        if not raw_text and not image_path:
            QMessageBox.warning(self, "缺少查询内容", "填写物品描述或选择一张照片。")
            self.description.setFocus()
            return
        if not location:
            QMessageBox.warning(self, "缺少遗失地点", "请选择校区内的建筑或地点。")
            self.location.place_combo.setFocus()
            return
        if image_path:
            try:
                self._images.validate(image_path)
            except AppError as exc:
                QMessageBox.warning(self, "无法使用照片", str(exc))
                return
        lost_at = self.date.dateTime().toPython().replace(tzinfo=LOCAL_TZ)
        self.results.clear()
        self._candidates = ()
        self._clear_candidate_details()
        self.match_button.setEnabled(False)
        self.query_form.setEnabled(False)
        self.result_summary.setText("正在查找可能匹配的拾得记录。")
        self.progress.show()
        self.statusBar().showMessage("匹配中")
        worker = MatchWorker(
            self.runtime,
            dict(raw_text=raw_text, image_path=image_path, lost_at=lost_at, location=location),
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
        self.query_form.setEnabled(True)
        self.match_button.setEnabled(True)
        self.progress.hide()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is not None:
            self._closing = True
            self.statusBar().showMessage("当前匹配结束后关闭窗口")
            event.ignore()
        else:
            super().closeEvent(event)

    def _show_error(self, message: str) -> None:
        self.result_summary.setText(f"匹配失败。{message}")
        self._clear_candidate_details()
        self.statusBar().showMessage("匹配失败")

    def _show_result(self, result: MatchResult) -> None:
        self._candidates = result.candidates
        self.results.clear()
        self._clear_candidate_details()
        for row, candidate in enumerate(self._candidates):
            found = self._found[candidate.found_item_id]
            list_item = QListWidgetItem(
                f"第 {row + 1} 名，{found.title}，{found.location or '地点未填写'}"
            )
            list_item.setData(Qt.ItemDataRole.UserRole, candidate.found_item_id)
            list_item.setToolTip(f"{found.raw_description}")
            list_item.setSizeHint(QSize(360, 116))
            self.results.addItem(list_item)
            self.results.setItemWidget(list_item, self._candidate_card(row + 1, candidate))
        summary = (
            f"找到 {len(self._candidates)} 条可能匹配的拾得记录，点击查看详情。"
            if self._candidates
            else "暂时没有找到符合条件的记录，可以调整描述、时间或地点后再试。"
        )
        if result.warnings:
            summary += "\n" + "\n".join(result.warnings)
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
        _preview(self.candidate_photo, found.image_paths[0], QSize(130, 118))
        lines = [f"排序分  {candidate.final_score:.4f}", *candidate.explanation]
        self.explanation.setPlainText("\n".join(lines))
        self.details_panel.show()

    def _clear_candidate_details(self) -> None:
        self.results.clearSelection()
        self.candidate_photo.clear()
        self.explanation.clear()
        self.details_panel.hide()
        self.details_prompt.show()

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
        QMessageBox.information(
            self,
            "技术信息",
            f"模型：{model_state}\n排序器：{ranker_state}\n"
            f"候选记录：{len(self.runtime.found_items)} 条\n匹配过程在本机运行。",
        )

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

        rank_box = QVBoxLayout()
        rank_box.setSpacing(0)
        rank_label = _label(f"{rank:02d}", "candidate-rank")
        rank_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rank_label.setFont(self.theme.numeric_font(20))
        rank_box.addWidget(rank_label)
        rank_caption = _label("名次", "secondary")
        rank_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rank_box.addWidget(rank_caption)
        rank_box.addStretch()
        row.addLayout(rank_box)

        photo = _label("无照片", "secondary", wrap=True)
        photo.setAccessibleName(f"{found.title}照片")
        photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo.setFixedSize(78, 78)
        if found.image_paths:
            _preview(photo, found.image_paths[0], QSize(78, 78))
        row.addWidget(photo)

        content = QVBoxLayout()
        content.setSpacing(4)
        title = _label(found.title, "candidate-title", wrap=True)
        title.setObjectName("candidateTitle")
        title.setFont(self.theme.numeric_font(16))
        content.addWidget(title)
        description = " ".join(found.raw_description.split())
        if len(description) > 76:
            description = description[:73] + "…"
        content.addWidget(_label(description, "secondary", wrap=True))
        location = found.location or "地点未填写"
        metadata = _label(
            f"拾得时间  {found_time}     拾得地点  {location}",
            "secondary",
            wrap=True,
        )
        metadata.setToolTip(location)
        content.addWidget(metadata)
        row.addLayout(content, 1)
        return card


def run_pyside_app(config: AppConfig) -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("校园寻物通")
    theme = PaperTheme(app)
    theme.apply()
    try:
        runtime = ValidationMatchingRuntime(
            config=config, bundled_samples=not DEFAULT_MANIFEST.exists()
        )
        window = MatchingWindow(runtime, theme)
    except (AppError, OSError, ValueError, KeyError, TypeError) as exc:
        LOGGER.exception("桌面工作台启动失败")
        QMessageBox.critical(None, "启动失败", str(exc))
        return 2
    window.show()
    return int(app.exec())
