"""Qt Widgets workbench for the project's local matching workflow."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QDate, QSize, Qt, QThread, QTime, QTimeZone, Signal
from PySide6.QtGui import QCloseEvent, QImageReader, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QDateTimeEdit,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ai.image_processor import ImageProcessor
from app.ai.modality_fusion import MODALITY_NAMES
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
    return f"{found.raw_description}\n\n模拟拾得时间  {time}\n模拟拾得地点  {found.location or '—'}"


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


class CandidateTable(QTableWidget):
    """Give surplus width to the record names and keep scores compact."""

    RECORD_COLUMN = 1
    MIN_RECORD_WIDTH = 156

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.fit_record_column()

    def fit_record_column(self) -> None:
        header = self.horizontalHeader()
        record_width = header.sectionSize(self.RECORD_COLUMN)
        other_width = header.length() - record_width
        width = max(self.MIN_RECORD_WIDTH, self.viewport().width() - other_width)
        if record_width != width:
            header.resizeSection(self.RECORD_COLUMN, width)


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
        brand.setSpacing(0)
        brand.addWidget(_label("Campus Lost & Found", "imprint"))
        brand.addWidget(_label("校园寻物通", "title"))
        row.addLayout(brand)
        row.addStretch()
        archive_button = QPushButton("拾得档案")
        archive_button.clicked.connect(self.archive_action.trigger)
        row.addWidget(archive_button)
        row.addSpacing(LG)
        info = QVBoxLayout()
        info.setSpacing(SM)
        mode = "内置演示样本" if self.runtime.bundled_samples else "本地采集验证"
        info.addWidget(_label(mode, "section"))
        if self.runtime.local_model_available:
            ranker = "训练排序器" if self.runtime.trained_ranker_loaded else "固定权重排序"
            info.addWidget(_label(f"Chinese-CLIP 权重已找到 · {ranker}", "secondary"))
        else:
            info.addWidget(_label("未找到模型权重 · 基于时间和地点排序", "warning"))
        row.addLayout(info)
        return row

    def _archive(self) -> QWidget:
        archive = QWidget()
        archive.setObjectName("archive")
        archive.setMinimumWidth(190)
        layout = QVBoxLayout(archive)
        layout.setContentsMargins(LG, LG, LG, LG)
        layout.setSpacing(MD)
        count = _label(f"{len(self._found)} 条样本 · 时间和地点为模拟数据", "secondary", wrap=True)
        count.setFont(self.theme.numeric_font(13))
        layout.addWidget(count)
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
        actions.addWidget(_label("匹配仅在本机运行", "secondary"), 1)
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
        layout.setContentsMargins(0, LG, 0, LG)
        layout.setSpacing(MD)
        heading = QVBoxLayout()
        heading.setContentsMargins(LG, 0, LG, 0)
        heading.addWidget(_label("匹配结果", "heading"))
        self.result_summary = _label("运行匹配后，候选按排序分显示。", "secondary", wrap=True)
        self.result_summary.setFont(self.theme.numeric_font(13))
        heading.addWidget(self.result_summary)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("匹配进度")
        self.progress.hide()
        heading.addWidget(self.progress)
        layout.addLayout(heading)

        self.results = CandidateTable(0, 10)
        self.results.setAccessibleName("候选排序表")
        self.results.setMinimumHeight(128)
        self.results.setHorizontalHeaderLabels(
            ["名次", "记录", "排序分", "图→图", "图→文", "文→图", "文→文", "类别", "时间", "地点"]
        )
        self.results.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.results.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.results.setShowGrid(False)
        self.results.setAlternatingRowColors(True)
        self.results.setWordWrap(False)
        self.results.verticalHeader().hide()
        header = self.results.horizontalHeader()
        header.setMinimumSectionSize(52)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(
            CandidateTable.RECORD_COLUMN, QHeaderView.ResizeMode.Interactive
        )
        self.results.fit_record_column()
        self.results.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.results.currentCellChanged.connect(self._show_candidate)
        layout.addWidget(self.results, 2)
        layout.addWidget(_rule())
        evidence = QVBoxLayout()
        evidence.setContentsMargins(LG, 0, LG, 0)
        evidence.addWidget(_label("匹配依据", "section"))
        detail = QHBoxLayout()
        self.candidate_photo = _label("暂无选中候选", "secondary", wrap=True)
        self.candidate_photo.setAccessibleName("候选照片")
        self.candidate_photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.candidate_photo.setFixedWidth(136)
        detail.addWidget(self.candidate_photo)
        self.explanation = _readonly("候选匹配依据")
        self.explanation.setFont(self.theme.numeric_font())
        detail.addWidget(self.explanation, 1)
        evidence.addLayout(detail, 1)
        layout.addLayout(evidence, 2)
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
        self.results.setRowCount(0)
        self._candidates = ()
        self.candidate_photo.setText("暂无选中候选")
        self.explanation.clear()
        self.match_button.setEnabled(False)
        self.query_form.setEnabled(False)
        self.result_summary.setText("正在计算候选排序。首次使用模型时需要加载本地权重。")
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
        self.statusBar().showMessage("匹配失败")

    def _show_result(self, result: MatchResult) -> None:
        self._candidates = result.candidates
        self.results.setRowCount(len(self._candidates))
        numeric_font = self.theme.numeric_font(13)
        numeric_alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for row, candidate in enumerate(self._candidates):
            found = self._found[candidate.found_item_id]
            item = self.runtime.items_by_id[candidate.found_item_id]
            score = candidate.breakdown
            modalities = dict(score.modality_scores)
            points = (
                candidate.final_score, *(modalities.get(name) for name in MODALITY_NAMES),
                score.category_score, score.time_score, score.location_score,
            )
            cells = (
                str(row + 1), f"{item['id']} · {found.title}",
                *("—" if value is None else f"{value:.3f}" for value in points),
            )
            for column, value in enumerate(cells):
                cell = QTableWidgetItem(value)
                cell.setFont(numeric_font)
                if column == 1:
                    cell.setToolTip(found.raw_description)
                else:
                    cell.setTextAlignment(numeric_alignment)
                self.results.setItem(row, column, cell)
        if self._candidates:
            self.results.setCurrentCell(0, 1)
        self.results.fit_record_column()
        summary = (
            f"{len(self._candidates)} 条候选 · 分数用于辅助排序"
            if self._candidates else "本次查询没有候选记录。"
        )
        if result.warnings:
            summary += "\n" + "\n".join(result.warnings)
        self.result_summary.setText(summary)
        self.statusBar().showMessage("匹配完成")

    def _show_candidate(self, row: int, _column: int, _old_row: int, _old_column: int) -> None:
        if not 0 <= row < len(self._candidates):
            return
        candidate = self._candidates[row]
        found = self._found[candidate.found_item_id]
        item = self.runtime.items_by_id[candidate.found_item_id]
        _preview(self.candidate_photo, found.image_paths[0], QSize(130, 118))
        lines = [
            f"{item['id']} · {found.title}",
            _found_details(found),
            f"排序分  {candidate.final_score:.4f}",
            *candidate.explanation,
        ]
        if item.get("source_row") is not None:
            lines.append(f"来源行  {item['source_row']} · {Path(found.image_paths[0]).name}")
        self.explanation.setPlainText("\n\n".join(lines))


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
