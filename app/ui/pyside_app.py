"""PySide6 desktop UI for local multimodal matching validation."""

from __future__ import annotations

import json
import re
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.ai.modality_fusion import MODALITY_NAMES
from app.core.config import AppConfig
from app.core.paths import PROJECT_ROOT
from app.models.matching import MatchCandidate, MatchResult
from app.ui.qt_compat import (
    FRAME_STYLED_PANEL,
    TABLE_NO_EDIT,
    TABLE_SELECT_ROWS,
    TABLE_SINGLE_SELECTION,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPixmap,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    Qt,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QThread,
    QUrl,
    QVBoxLayout,
    QWebEngineView,
    QWidget,
    Signal,
    prepare_webengine_application,
    run_application,
)
from app.ui.validation_matching import ValidationMatchingRuntime, resolve_workspace_path

CATALOG_DIR = PROJECT_ROOT / "docs" / "reference" / "campus_location_demo"
LOCAL_TZ = timezone(timedelta(hours=8))
MODALITY_LABELS = {
    "image_to_image": "图→图",
    "image_to_text": "图→文",
    "text_to_image": "文→图",
    "text_to_text": "文→文",
}


def _load_location_data() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    locations = json.loads(
        (CATALOG_DIR / "campus_location_catalog.json").read_text(encoding="utf-8")
    )
    classrooms = json.loads((CATALOG_DIR / "classroom_catalog.json").read_text(encoding="utf-8"))
    campuses = [
        {
            "id": campus["id"],
            "name": campus["name"],
            "locations": [
                place for place in campus["locations"] if place.get("status") == "existing"
            ],
        }
        for campus in locations["campuses"]
    ]
    return campuses, classrooms["rooms"]


def _room_token(name: str) -> str:
    digits = re.search(r"(\d{2,4})$", name)
    if digits:
        return f"{digits.group(1)}室"
    return name if name.endswith(("室", "教室", "入口", "大厅")) else f"{name}室"


class MatchWorker(QThread):
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        runtime: ValidationMatchingRuntime,
        *,
        raw_text: str,
        image_path: str | None,
        lost_at: datetime,
        location: str,
    ) -> None:
        super().__init__()
        self.runtime = runtime
        self.raw_text = raw_text
        self.image_path = image_path
        self.lost_at = lost_at
        self.location = location

    def run(self) -> None:
        try:
            self.result_ready.emit(
                self.runtime.run(
                    raw_text=self.raw_text,
                    image_path=self.image_path,
                    lost_at=self.lost_at,
                    location=self.location,
                )
            )
        except Exception as exc:  # pragma: no cover - displayed in the UI
            self.failed.emit(f"{exc}\n\n{traceback.format_exc()}")


class LocationPicker(QWidget):
    """Cascading campus, place, floor and room controls."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.campuses, self.rooms = _load_location_data()
        self._place_by_id: dict[tuple[str, str], dict[str, Any]] = {}

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.campus_combo = QComboBox()
        self.place_combo = QComboBox()
        self.floor_combo = QComboBox()
        self.room_combo = QComboBox()
        self.manual_room = QLineEdit()
        self.manual_room.setPlaceholderText("例如：201室、北侧入口")
        self.room_catalog_radio = QRadioButton("选择目录教室")
        self.room_manual_radio = QRadioButton("手动填写")
        self.room_catalog_radio.setChecked(True)
        self.room_mode = QButtonGroup(self)
        self.room_mode.addButton(self.room_catalog_radio)
        self.room_mode.addButton(self.room_manual_radio)

        layout.addWidget(QLabel("校区"), 0, 0)
        layout.addWidget(self.campus_combo, 0, 1)
        layout.addWidget(QLabel("建筑 / 地点"), 0, 2)
        layout.addWidget(self.place_combo, 0, 3)
        layout.addWidget(QLabel("楼层"), 1, 0)
        layout.addWidget(self.floor_combo, 1, 1)
        room_mode_row = QHBoxLayout()
        room_mode_row.addWidget(self.room_catalog_radio)
        room_mode_row.addWidget(self.room_manual_radio)
        room_mode_row.addStretch(1)
        layout.addLayout(room_mode_row, 1, 2)
        room_input = QWidget()
        room_input_layout = QVBoxLayout(room_input)
        room_input_layout.setContentsMargins(0, 0, 0, 0)
        room_input_layout.addWidget(self.room_combo)
        room_input_layout.addWidget(self.manual_room)
        layout.addWidget(room_input, 1, 3)
        self.hint = QLabel("选择地点后可选楼层；有房间目录的楼层会联动显示教室。")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint, 2, 0, 1, 4)

        for campus in self.campuses:
            self.campus_combo.addItem(campus["name"], campus["id"])
        self.campus_combo.currentIndexChanged.connect(self._populate_places)
        self.place_combo.currentIndexChanged.connect(self._populate_floors)
        self.floor_combo.currentIndexChanged.connect(self._populate_rooms)
        self.room_catalog_radio.toggled.connect(self._toggle_room_mode)
        self._populate_places()

    def _current_campus(self) -> dict[str, Any] | None:
        campus_id = self.campus_combo.currentData()
        return next((campus for campus in self.campuses if campus["id"] == campus_id), None)

    def _populate_places(self) -> None:
        self.place_combo.blockSignals(True)
        self.place_combo.clear()
        campus = self._current_campus()
        if campus is not None:
            for place in campus["locations"]:
                display_name = place.get("display_name") or place["name"]
                key = (campus["id"], place["id"])
                count = sum(
                    1
                    for candidate in campus["locations"]
                    if (candidate.get("display_name") or candidate["name"]) == display_name
                )
                label = f"{display_name} · {place['id']}" if count > 1 else display_name
                self._place_by_id[key] = place
                self.place_combo.addItem(label, place["id"])
        self.place_combo.blockSignals(False)
        self._populate_floors()

    def _selected_place(self) -> dict[str, Any] | None:
        campus = self._current_campus()
        if campus is None:
            return None
        place_id = self.place_combo.currentData()
        return self._place_by_id.get((campus["id"], place_id))

    def _populate_floors(self) -> None:
        self.floor_combo.blockSignals(True)
        self.floor_combo.clear()
        place = self._selected_place()
        campus = self._current_campus()
        linked_rooms = []
        if place is not None and campus is not None:
            linked_rooms = [
                room
                for room in self.rooms
                if room.get("mapping_status") == "mapped"
                and room.get("campus_id") == campus["id"]
                and room.get("location_id") == place["id"]
                and room.get("floor") is not None
            ]
        floors = sorted({int(room["floor"]) for room in linked_rooms})
        if not floors and place and place.get("floor_count"):
            floors = list(range(1, int(place["floor_count"]) + 1))
        for floor in floors:
            self.floor_combo.addItem(f"{floor}层", floor)
        self.floor_combo.setEnabled(bool(floors))
        self.floor_combo.blockSignals(False)
        self._populate_rooms()

    def _populate_rooms(self) -> None:
        self.room_combo.clear()
        place = self._selected_place()
        campus = self._current_campus()
        floor = self.floor_combo.currentData()
        if place is not None and campus is not None and floor is not None:
            linked_rooms = [
                room
                for room in self.rooms
                if room.get("mapping_status") == "mapped"
                and room.get("campus_id") == campus["id"]
                and room.get("location_id") == place["id"]
                and room.get("floor") == floor
            ]
            for room in linked_rooms:
                self.room_combo.addItem(room["name"], room["name"])
        has_rooms = self.room_combo.count() > 0
        self.room_combo.setEnabled(has_rooms and self.room_catalog_radio.isChecked())
        self.room_catalog_radio.setEnabled(has_rooms)
        if not has_rooms and self.room_catalog_radio.isChecked():
            self.room_manual_radio.setChecked(True)
        self.manual_room.setEnabled(self.room_manual_radio.isChecked())
        if self.floor_combo.isEnabled():
            self.hint.setText("楼层和教室按地点目录联动；手动输入与目录选教室二选一。")
        else:
            self.hint.setText("该地点没有收录楼层/教室，可保留建筑地点或手动补充位置。")

    def _toggle_room_mode(self, catalog_selected: bool) -> None:
        self.room_combo.setEnabled(catalog_selected and self.room_combo.count() > 0)
        self.manual_room.setEnabled(not catalog_selected)

    def value(self) -> str:
        campus = self._current_campus()
        place = self._selected_place()
        if campus is None or place is None:
            return ""
        place_name = place.get("display_name") or place["name"]
        path = f"{campus['name']}{place_name}"
        floor = self.floor_combo.currentData()
        if floor is not None:
            path += f"{floor}层"
        if self.room_catalog_radio.isChecked() and self.room_combo.currentData():
            path += _room_token(str(self.room_combo.currentData()))
        elif self.room_manual_radio.isChecked() and self.manual_room.text().strip():
            manual = self.manual_room.text().strip()
            path += manual if manual.endswith(("室", "教室", "入口", "大厅")) else f"{manual}室"
        return path


class MatchingWindow(QMainWindow):
    def __init__(self, runtime: ValidationMatchingRuntime) -> None:
        super().__init__()
        self.runtime = runtime
        self.worker: MatchWorker | None = None
        self._result_by_id: dict[int, MatchCandidate] = {}
        self.setWindowTitle("校园寻物通 · 多模态匹配验证")
        self.resize(1480, 960)
        self.setMinimumSize(1100, 720)

        central = QWidget()
        root_layout = QVBoxLayout(central)
        heading = QLabel("校园失物招领 · AI 匹配验证")
        heading.setStyleSheet("font-size: 22px; font-weight: 700;")
        subtitle = QLabel(
            f"已载入 {len(runtime.found_items)} 条拾得者模拟记录。"
            "照片配对假设：_01 为失主图，_02 为拾得图。"
        )
        subtitle.setWordWrap(True)
        root_layout.addWidget(heading)
        root_layout.addWidget(subtitle)

        model_state = (
            "训练排序器已载入"
            if runtime.trained_ranker_loaded
            else "未找到训练排序器，将使用固定权重基线"
        )
        local_state = (
            "Chinese-CLIP 权重可用" if runtime.local_model_available else "缺少 Chinese-CLIP 权重"
        )
        banner = QLabel(
            f"{model_state} · {local_state}。时间/地点/描述中合成的数据会在结果中标明。"
        )
        banner.setWordWrap(True)
        banner.setStyleSheet(
            "padding: 8px 10px; border-radius: 6px; background: #eef5ff; color: #17436b;"
        )
        root_layout.addWidget(banner)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        root_layout.addWidget(splitter, 1)
        splitter.addWidget(self._build_found_panel())
        splitter.addWidget(self._build_owner_panel())
        splitter.setSizes([350, 1080])
        self.setCentralWidget(central)

        self.status_label = QLabel("准备就绪。失主文字必填；图文模式还需要上传一张失主图片。")
        self.status_label.setWordWrap(True)
        root_layout.addWidget(self.status_label)

    def _build_found_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        title = QLabel(f"拾得者候选 · {len(self.runtime.found_items)} 条")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(title)
        notice = QLabel("所有候选均来自收集照片；文本、事件时间和地点为本地模拟生成。")
        notice.setWordWrap(True)
        layout.addWidget(notice)
        self.found_list = QListWidget()
        self.found_detail = QLabel("选择一条拾得记录查看输入内容。")
        self.found_detail.setWordWrap(True)
        self.found_preview = QLabel()
        self.found_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.found_preview.setMinimumHeight(170)
        self.found_preview.setFrameShape(FRAME_STYLED_PANEL)
        for item in self.runtime.manifest["items"]:
            row = QListWidgetItem(f"{item['id']} · {item['source_note']}")
            row.setData(Qt.ItemDataRole.UserRole, int(item["record_id"]))
            self.found_list.addItem(row)
        self.found_list.currentItemChanged.connect(self._show_found_item)
        layout.addWidget(self.found_list, 1)
        layout.addWidget(self.found_preview)
        layout.addWidget(self.found_detail)
        return panel

    def _build_owner_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        query_box = QGroupBox("失主输入")
        query_layout = QVBoxLayout(query_box)
        self.text_only_radio = QRadioButton("失主只输入文字")
        self.image_text_radio = QRadioButton("失主输入图片 + 文字")
        self.text_only_radio.setChecked(True)
        self.input_mode_group = QButtonGroup(self)
        self.input_mode_group.addButton(self.text_only_radio)
        self.input_mode_group.addButton(self.image_text_radio)
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.text_only_radio)
        mode_row.addWidget(self.image_text_radio)
        mode_row.addStretch(1)
        query_layout.addLayout(mode_row)

        image_row = QHBoxLayout()
        self.image_path = QLineEdit()
        self.image_path.setReadOnly(True)
        self.image_path.setPlaceholderText("图文模式下选择失主照片")
        self.image_button = QPushButton("选择失主图片")
        self.image_button.clicked.connect(self._choose_owner_image)
        self.clear_image_button = QPushButton("清除")
        self.clear_image_button.clicked.connect(self._clear_owner_image)
        image_row.addWidget(self.image_path, 1)
        image_row.addWidget(self.image_button)
        image_row.addWidget(self.clear_image_button)
        query_layout.addWidget(QLabel("失主图片（图文模式必填）"))
        query_layout.addLayout(image_row)
        self.owner_preview = QLabel("未选择失主图片")
        self.owner_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.owner_preview.setFixedHeight(90)
        query_layout.addWidget(self.owner_preview)

        query_layout.addWidget(
            QLabel("填写失主描述、遗失时间与地点。地点表单复用校区地图、楼层和教室目录。")
        )
        self.location_web = QWebEngineView()
        self.location_web.setMinimumHeight(360)
        self.location_web.loadFinished.connect(self._adapt_location_page)
        self.location_web.load(QUrl.fromLocalFile(str(CATALOG_DIR / "location_picker_demo.html")))
        query_layout.addWidget(self.location_web, 1)
        self.match_button = QPushButton("开始匹配")
        self.match_button.setMinimumHeight(38)
        self.match_button.clicked.connect(self._run_matching)
        query_layout.addWidget(self.match_button)
        layout.addWidget(query_box)

        results_box = QGroupBox("候选排序与逐项解释")
        results_layout = QVBoxLayout(results_box)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        results_layout.addWidget(self.progress)
        self.results = QTableWidget(0, 10)
        self.results.setHorizontalHeaderLabels(
            [
                "名次",
                "记录",
                "拾得描述",
                "排序分",
                "图→图",
                "图→文",
                "文→图",
                "文→文",
                "时间",
                "地点",
            ]
        )
        self.results.setEditTriggers(TABLE_NO_EDIT)
        self.results.setSelectionBehavior(TABLE_SELECT_ROWS)
        self.results.setSelectionMode(TABLE_SINGLE_SELECTION)
        self.results.horizontalHeader().setStretchLastSection(True)
        self.results.horizontalHeader().setMinimumSectionSize(54)
        self.results.itemSelectionChanged.connect(self._show_candidate_detail)
        results_layout.addWidget(self.results, 1)

        detail_box = QGroupBox("当前候选的匹配过程")
        detail_layout = QHBoxLayout(detail_box)
        self.candidate_preview = QLabel("运行匹配后选择候选查看")
        self.candidate_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.candidate_preview.setFixedSize(180, 150)
        self.candidate_preview.setFrameShape(FRAME_STYLED_PANEL)
        self.candidate_explanation = QTextEdit()
        self.candidate_explanation.setReadOnly(True)
        self.candidate_explanation.setMinimumHeight(150)
        detail_layout.addWidget(self.candidate_preview)
        detail_layout.addWidget(self.candidate_explanation, 1)
        results_layout.addWidget(detail_box)
        layout.addWidget(results_box, 1)
        self.text_only_radio.toggled.connect(self._update_mode)
        self._update_mode()
        return panel

    def _adapt_location_page(self, loaded: bool) -> None:
        if not loaded:
            self.status_label.setText("校区地图页面加载失败，请检查本地地点目录文件。")
            return
        script = """
        (() => {
          const heading = document.querySelector('header h1');
          if (heading) heading.textContent = '失主信息与地点选择';
          const lead = document.querySelector('header .lede');
          if (lead) lead.textContent = '填写失主物品描述、遗失时间和地点。' +
            '地图、楼层与教室选项复用校内地点目录；数据仅在本机处理。';
          const section = document.querySelector('.section-title');
          if (section) section.textContent = '01 失主查询信息';
          const timeLabel = document.querySelector('label[for=\"foundTime\"]');
          if (timeLabel) timeLabel.textContent = '遗失时间';
          const locationLabel = document.querySelector('label[for=\"location\"]');
          if (locationLabel) locationLabel.textContent = '遗失地点';
          const button = document.getElementById('renderResult');
          if (button) button.textContent = '更新失主查询信息';
          return true;
        })()
        """
        self.location_web.page().runJavaScript(script)

    def _update_mode(self) -> None:
        image_mode = self.image_text_radio.isChecked()
        self.image_button.setEnabled(image_mode)
        self.clear_image_button.setEnabled(image_mode)
        self.image_path.setEnabled(image_mode)
        self.owner_preview.setEnabled(image_mode)

    def _choose_owner_image(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "选择失主照片",
            str(resolve_workspace_path("材料收集")),
            "图片 (*.jpg *.jpeg *.png *.webp)",
        )
        if not path:
            return
        self.image_path.setText(path)
        self._set_preview(self.owner_preview, path, "未选择失主图片", width=360, height=90)

    def _clear_owner_image(self) -> None:
        self.image_path.clear()
        self.owner_preview.setPixmap(QPixmap())
        self.owner_preview.setText("未选择失主图片")

    @staticmethod
    def _set_preview(label: QLabel, path: str, empty_text: str, *, width: int, height: int) -> None:
        pixmap = QPixmap(path)
        if pixmap.isNull():
            label.setPixmap(QPixmap())
            label.setText(empty_text)
            return
        label.setText("")
        label.setPixmap(
            pixmap.scaled(
                width,
                height,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _show_found_item(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        item_id = int(current.data(Qt.ItemDataRole.UserRole))
        item = self.runtime.items_by_id[item_id]
        image_path = str(resolve_workspace_path(item["found_image_path"]))
        self._set_preview(self.found_preview, image_path, "拾得图片无法显示", width=300, height=170)
        self.found_detail.setText(
            f"拾得者描述：{item['found_text']}\n"
            f"模拟拾得时间：{item['found_at']}\n"
            f"模拟拾得地点：{item['found_location']}\n"
            f"图片：{Path(image_path).name}"
        )

    def _run_matching(self) -> None:
        image_path = self.image_path.text().strip() if self.image_text_radio.isChecked() else None
        if self.image_text_radio.isChecked() and not image_path:
            QMessageBox.warning(self, "缺少失主图片", "图文模式需要选择一张失主图片。")
            return
        if image_path and not Path(image_path).is_file():
            QMessageBox.warning(self, "图片无效", "所选失主图片不存在，请重新选择。")
            return
        self.status_label.setText("正在读取地图表单中的失主描述、时间和地点。")
        script = """
        (() => {
          const button = document.getElementById('renderResult');
          if (button) button.click();
          try {
            const record = JSON.parse(document.getElementById('recordOutput').textContent);
            record.record_type = 'lost';
            return JSON.stringify(record);
          } catch (error) {
            return JSON.stringify({error: String(error)});
          }
        })()
        """
        self.location_web.page().runJavaScript(script, self._start_matching_from_record)

    def _start_matching_from_record(self, payload: str | None) -> None:
        try:
            record = json.loads(payload or "{}")
        except json.JSONDecodeError:
            record = {}
        if record.get("error"):
            QMessageBox.warning(self, "失主信息无效", str(record["error"]))
            return
        raw_text = str(record.get("item_description") or "").strip()
        if not raw_text:
            QMessageBox.warning(self, "缺少失主描述", "请在地图表单中填写物品描述。")
            return
        campus = record.get("campus") or {}
        place = record.get("location") or {}
        if not campus.get("name") or not place.get("display_name"):
            QMessageBox.warning(self, "缺少失主地点", "请在地图上选择校区和建筑/地点。")
            return
        time_text = str(record.get("found_at_local") or "")
        if not time_text:
            QMessageBox.warning(self, "缺少遗失时间", "请在地图表单中选择遗失时间。")
            return
        try:
            lost_at = datetime.fromisoformat(time_text)
        except ValueError:
            QMessageBox.warning(self, "遗失时间无效", "无法解析地图表单中的遗失时间。")
            return
        lost_at = (
            lost_at.replace(tzinfo=LOCAL_TZ)
            if lost_at.tzinfo is None
            else lost_at.astimezone(LOCAL_TZ)
        )
        location_parts = [str(campus["name"]), str(place["display_name"])]
        floor = record.get("floor")
        if floor is not None:
            location_parts.append(f"{floor}层")
        room = str(record.get("room_or_classroom") or "").strip()
        if room:
            location_parts.append(_room_token(room))
        location = "".join(location_parts)
        image_path = self.image_path.text().strip() if self.image_text_radio.isChecked() else None
        self._launch_worker(raw_text, image_path, lost_at, location)

    def _launch_worker(
        self,
        raw_text: str,
        image_path: str | None,
        lost_at: datetime,
        location: str,
    ) -> None:
        self.match_button.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.status_label.setText("正在提取特征并计算候选排序；首次运行需要加载本地 Chinese-CLIP。")
        self.candidate_explanation.clear()
        self.candidate_preview.setText("匹配中…")
        self.worker = MatchWorker(
            self.runtime,
            raw_text=raw_text,
            image_path=image_path,
            lost_at=lost_at,
            location=location,
        )
        self.worker.result_ready.connect(self._show_result)
        self.worker.failed.connect(self._show_error)
        self.worker.finished.connect(self._worker_finished)
        self.worker.start()

    def _worker_finished(self) -> None:
        self.match_button.setEnabled(True)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.hide()

    def _show_error(self, message: str) -> None:
        self.status_label.setText("匹配失败。")
        QMessageBox.critical(self, "匹配失败", message)

    def _show_result(self, result: MatchResult) -> None:
        self.results.setRowCount(0)
        self._result_by_id.clear()
        for rank, candidate in enumerate(result.candidates, start=1):
            found = next(
                item for item in self.runtime.found_items if item.id == candidate.found_item_id
            )
            self._result_by_id[candidate.found_item_id] = candidate
            modality_scores = dict(candidate.breakdown.modality_scores)
            values = [
                str(rank),
                f"OBJ{candidate.found_item_id - 1000:03d}",
                found.title,
                f"{candidate.final_score:.3f}",
                *[
                    f"{modality_scores[name]:.3f}" if name in modality_scores else "—"
                    for name in MODALITY_NAMES
                ],
                (
                    f"{candidate.breakdown.time_score:.3f}"
                    if candidate.breakdown.time_score is not None
                    else "—"
                ),
                (
                    f"{candidate.breakdown.location_score:.3f}"
                    if candidate.breakdown.location_score is not None
                    else "—"
                ),
            ]
            row = self.results.rowCount()
            self.results.insertRow(row)
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.ItemDataRole.UserRole, candidate.found_item_id)
                if column == 2:
                    cell.setToolTip(found.raw_description)
                self.results.setItem(row, column, cell)
        self.results.resizeColumnsToContents()
        if self.results.rowCount():
            self.results.selectRow(0)
        mode = "失主图文" if self.image_text_radio.isChecked() else "失主纯文字"
        expected_state = (
            "训练排序器"
            if self.runtime.trained_ranker_loaded
            else "固定权重基线（先运行训练脚本以启用训练排序器）"
        )
        warning_text = "；".join(result.warnings) if result.warnings else ""
        self.status_label.setText(
            f"{mode}匹配完成：排序 {len(result.candidates)} 条拾得候选，"
            f"使用{expected_state}。所有综合分仅用于排序，不是匹配概率。"
            + (f" 警告：{warning_text}" if warning_text else "")
        )

    def _show_candidate_detail(self) -> None:
        selected = self.results.selectedItems()
        if not selected:
            return
        candidate_id = int(selected[0].data(Qt.ItemDataRole.UserRole))
        candidate = self._result_by_id.get(candidate_id)
        found = next((item for item in self.runtime.found_items if item.id == candidate_id), None)
        if candidate is None or found is None:
            return
        found_meta = self.runtime.items_by_id[candidate_id]
        self._set_preview(
            self.candidate_preview,
            found.image_paths[0],
            "拾得图片无法显示",
            width=180,
            height=150,
        )
        mode_note = (
            "训练排序器已载入" if self.runtime.trained_ranker_loaded else "当前使用固定权重基线"
        )
        lines = [
            f"候选：{found.title}（OBJ{candidate_id - 1000:03d}）",
            f"拾得描述：{found.raw_description}",
            f"拾得时间（模拟）：{found.found_at.isoformat() if found.found_at else '无'}",
            f"拾得地点（模拟）：{found.location or '无'}",
            f"排序方式：{mode_note}",
            f"最终排序分：{candidate.final_score:.4f}（不是匹配概率）",
            "",
            "分项与决策过程：",
            *[f"• {reason}" for reason in candidate.explanation],
            "",
            "失主和拾得时间、地点以及描述均为本地模拟生成；问卷提交时间没有参与匹配。",
            f"来源行：{found_meta['source_row']}；拾得图：{Path(found.image_paths[0]).name}",
        ]
        self.candidate_explanation.setPlainText("\n".join(lines))


def run_pyside_app(config: AppConfig) -> int:
    prepare_webengine_application()
    app = QApplication.instance() or QApplication([])
    try:
        runtime = ValidationMatchingRuntime(config=config)
    except Exception as exc:
        QMessageBox.critical(None, "验证界面启动失败", str(exc))
        return 2
    window = MatchingWindow(runtime)
    window.show()
    return run_application(app)


__all__ = ["MatchingWindow", "run_pyside_app"]
