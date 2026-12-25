"""Native campus directory and interactive campus map."""

from __future__ import annotations

import json
import re
from functools import cache

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QBrush, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.paths import PROJECT_ROOT
from app.ui.common.backdrop import FluentDialog
from app.ui.common.icons import icon
from app.ui.theme import MD, SM, XL

CATALOG_DIR = PROJECT_ROOT / "docs" / "reference" / "campus_location_demo"


@cache
def _read_catalog(filename: str) -> dict:
    return json.loads((CATALOG_DIR / filename).read_text(encoding="utf-8"))


def _room_token(name: str) -> str:
    digits = re.fullmatch(r"(?:.*?(?<!\d))?(\d{2,4})(?:室|教室)?", name)
    if digits:
        return f"{digits.group(1)}室"
    return name


class CampusMap(QGraphicsView):
    place_previewed = Signal(str)

    def __init__(self, campus: dict, selected_id: str | None):
        scene = QGraphicsScene()
        super().__init__(scene)
        scene.setParent(self)
        self.setAccessibleName("校区地图")
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        palette = self.palette()
        pen = QPen(palette.mid().color())
        pen.setCosmetic(True)
        accent = palette.accent().color()
        self._normal_pen = QPen(accent, 1.4)
        self._normal_pen.setCosmetic(True)
        self._selected_brush = QBrush(accent)
        self._selected_pen = QPen(palette.text().color(), 2)
        self._selected_pen.setCosmetic(True)
        accent.setAlphaF(0.26)
        self._normal_brush = QBrush(accent)
        muted = palette.text().color()
        muted.setAlphaF(0.06)
        inactive_brush = QBrush(muted)
        self._place_features = {}
        boundary = _polygon(campus["boundary"])
        scene.addPolygon(boundary, pen, palette.base())
        place_ids = {place["id"] for place in campus["places"]}
        for area in campus["areas"]:
            if area["id"] not in place_ids:
                scene.addPolygon(_polygon(area["polygon"]), pen, palette.alternateBase())
        road_pen = QPen(palette.mid().color())
        road_pen.setCosmetic(True)
        for road in campus["roads"]:
            for start, end in zip(road["points"], road["points"][1:], strict=False):
                scene.addLine(start[0], -start[1], end[0], -end[1], road_pen)
        for building in campus["buildings"]:
            if building["id"] not in place_ids:
                scene.addPolygon(_polygon(building["polygon"]), pen, inactive_brush)
        for place in campus["places"]:
            if "polygon" in place:
                feature = scene.addPolygon(
                    _polygon(place["polygon"]), self._normal_pen, self._normal_brush
                )
            elif "position" in place:
                x, y = place["position"]
                feature = scene.addEllipse(
                    x - 9, -y - 9, 18, 18, self._normal_pen, self._normal_brush
                )
            else:
                continue
            feature.setData(0, place["id"])
            feature.setToolTip(place["name"])
            feature.setCursor(Qt.CursorShape.PointingHandCursor)
            self._place_features[place["id"]] = feature
        self.set_previewed_place(selected_id)
        scene.setSceneRect(boundary.boundingRect().adjusted(-12, -12, 12, 12))

    def set_previewed_place(self, place_id: str | None) -> bool:
        if place_id is not None and place_id not in self._place_features:
            return False
        for feature_id, feature in self._place_features.items():
            selected = feature_id == place_id
            feature.setBrush(
                self._selected_brush if selected else self._normal_brush
            )
            feature.setPen(self._selected_pen if selected else self._normal_pen)
            feature.setZValue(1 if selected else 0)
        self._previewed_place_id = place_id
        return True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            for feature in self.items(event.position().toPoint()):
                if (place_id := feature.data(0)) and self.set_previewed_place(place_id):
                    self.place_previewed.emit(place_id)
                    return
        super().mouseReleaseEvent(event)


def _polygon(points: list) -> QPolygonF:
    return QPolygonF([QPointF(x, -y) for x, y in points])


class LocationPicker(QWidget):
    def __init__(self, *, wide=False) -> None:
        super().__init__()
        self.campuses = {
            campus["id"]: campus
            for campus in _read_catalog("campus_location_catalog.json")["campuses"]
        }
        self.rooms = _read_catalog("classroom_catalog.json")["rooms"]
        self.campus_combo = QComboBox()
        self.place_combo = QComboBox()
        self.place_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.place_combo.setMinimumContentsLength(10)
        self.floor_combo = QComboBox()
        self.room_combo = QComboBox()
        for combo in (self.campus_combo, self.place_combo, self.floor_combo, self.room_combo):
            combo.setView(QListView())
            combo.setMaxVisibleItems(10)
        self.room_combo.setEditable(True)
        self.room_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.room_combo.lineEdit().setPlaceholderText("选择目录教室或手动输入")

        form = QGridLayout(self) if wide else QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(SM)
        map_button = QPushButton(icon("map"), "校区地图")
        map_button.clicked.connect(self._show_map)
        campus_row = QHBoxLayout()
        campus_row.setSpacing(SM)
        campus_row.addWidget(self.campus_combo, 1)
        campus_row.addWidget(map_button)
        if wide:
            form.addWidget(QLabel("校区"), 0, 0)
            form.addLayout(campus_row, 1, 0)
            form.setHorizontalSpacing(MD)
            form.setColumnStretch(0, 1)
            form.setColumnStretch(1, 1)
        else:
            form.addRow("校区", campus_row)
        self.campus_combo.setAccessibleName("校区")
        for index, (name, combo) in enumerate((
            ("建筑 / 地点", self.place_combo), ("楼层", self.floor_combo),
            ("房间 / 教室", self.room_combo),
        ), start=1):
            label = QLabel(name)
            label.setBuddy(combo)
            combo.setAccessibleName(name)
            if wide:
                row, col = divmod(index, 2)
                form.addWidget(label, 2 * row, col)
                form.addWidget(combo, 2 * row + 1, col)
            else:
                form.addRow(label, combo)

        for campus_id, campus in self.campuses.items():
            self.campus_combo.addItem(campus["name"], campus_id)
        self.campus_combo.currentIndexChanged.connect(self._populate_places)
        self.place_combo.currentIndexChanged.connect(self._populate_floors)
        self.floor_combo.currentIndexChanged.connect(self._populate_rooms)
        self._populate_places()
        self.custom = QLineEdit()
        self.custom.setAccessibleName("手动填写地点")
        self.custom.setPlaceholderText("或填写地点，优先使用此处内容")
        if wide:
            form.addWidget(self.custom, 4, 0, 1, 2)
        else:
            form.addRow("自填地点", self.custom)
        for combo in (self.campus_combo, self.place_combo, self.floor_combo, self.room_combo):
            combo.currentTextChanged.connect(self.custom.clear)

    def _populate_places(self) -> None:
        campus = self.campuses[self.campus_combo.currentData()]
        self.place_combo.blockSignals(True)
        self.place_combo.clear()
        self.place_combo.addItem("请选择地点", None)
        places = [
            place for place in campus["locations"]
            if place.get("status") in {"existing", "unmarked"}
        ]
        names = [place.get("display_name") or place["name"] for place in places]
        for name, place in zip(names, places, strict=True):
            label = f"{name} · {place['id']}" if names.count(name) > 1 else name
            self.place_combo.addItem(label, place)
        self.place_combo.blockSignals(False)
        self._populate_floors()

    def _populate_floors(self) -> None:
        campus_id = self.campus_combo.currentData()
        place = self.place_combo.currentData()
        self.linked_rooms = [
            room for room in self.rooms
            if place and room.get("mapping_status") == "mapped"
            and room["campus_id"] == campus_id and room["location_id"] == place["id"]
        ]
        floors = {int(room["floor"]) for room in self.linked_rooms if room.get("floor") is not None}
        if place and not floors:
            floors = set(range(1, int(place.get("floor_count") or 0) + 1))
        self.floor_combo.blockSignals(True)
        self.floor_combo.clear()
        self.floor_combo.addItem("不限楼层", None)
        for floor in sorted(floors):
            self.floor_combo.addItem(f"{floor} 层", floor)
        self.floor_combo.setEnabled(bool(floors))
        self.floor_combo.blockSignals(False)
        self._populate_rooms()

    def _populate_rooms(self) -> None:
        floor = self.floor_combo.currentData()
        self.room_combo.clear()
        self.room_combo.addItems(
            [room["name"] for room in self.linked_rooms if room.get("floor") == floor]
        )
        self.room_combo.setCurrentIndex(-1)
        self.room_combo.setEnabled(self.place_combo.currentData() is not None)

    def select_place(self, place_id: str, campus_id: str | None = None) -> bool:
        if campus_id is not None and self.campus_combo.currentData() != campus_id:
            campus_index = self.campus_combo.findData(campus_id)
            if campus_index < 0:
                return False
            self.campus_combo.setCurrentIndex(campus_index)
        for index in range(1, self.place_combo.count()):
            place = self.place_combo.itemData(index)
            if place and place["id"] == place_id:
                self.place_combo.setCurrentIndex(index)
                return True
        return False

    def _show_map(self) -> None:
        geometry = _read_catalog("campus_map_geometry.json")
        campus_id = self.campus_combo.currentData()
        campus = next(entry for entry in geometry["campuses"] if entry["id"] == campus_id)
        place = self.place_combo.currentData()
        dialog = FluentDialog(self)
        dialog.setWindowTitle(f"{campus['name']} · 校区地图")
        dialog.resize(640, 540)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(XL, XL, XL, XL)
        layout.setSpacing(MD)

        selected_id = place["id"] if place else None
        selected_label = QLabel(
            f"地图预选：{place.get('display_name') or place['name']}"
            if place
            else "绿色区域和标记可选，灰色建筑不可选。"
        )
        selected_label.setWordWrap(True)
        layout.addWidget(selected_label)

        view = CampusMap(campus, place["id"] if place else None)
        layout.addWidget(view, 1)
        credit = QLabel(geometry["attribution"])
        credit.setProperty("role", "secondary")
        credit.setWordWrap(True)
        layout.addWidget(credit)

        pending_selection = {"place_id": selected_id}

        def preview_place(place_id: str) -> None:
            pending_selection["place_id"] = place_id
            preview = next(
                entry
                for entry in self.campuses[campus_id]["locations"]
                if entry["id"] == place_id
            )
            selected_label.setText(
                f"地图预选：{preview.get('display_name') or preview['name']}"
            )
            confirm_button.setEnabled(True)

        view.place_previewed.connect(preview_place)

        def confirm_selection() -> None:
            place_id = pending_selection["place_id"]
            if place_id and self.select_place(place_id, campus_id):
                dialog.accept()

        actions = QHBoxLayout()
        actions.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.clicked.connect(dialog.reject)
        actions.addWidget(cancel_button)
        confirm_button = QPushButton("确认")
        confirm_button.setProperty("role", "primary")
        confirm_button.setEnabled(selected_id is not None)
        confirm_button.clicked.connect(confirm_selection)
        actions.addWidget(confirm_button)
        layout.addLayout(actions)
        dialog.exec()
        dialog.deleteLater()

    def value(self) -> str:
        if self.custom.text().strip():
            return self.custom.text().strip()
        place = self.place_combo.currentData()
        if not place:
            return ""
        floor = self.floor_combo.currentData()
        return "".join((
            self.campus_combo.currentText(),
            place.get("display_name") or place["name"],
            f"{floor}层" if floor is not None else "",
            _room_token(self.room_combo.currentText().strip()),
        ))
