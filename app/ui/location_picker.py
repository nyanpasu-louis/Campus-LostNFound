"""Native campus directory and interactive campus map."""

from __future__ import annotations

import json
import re
from functools import cache

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.paths import PROJECT_ROOT
from app.ui.theme import SM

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
    place_clicked = Signal(str)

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
                scene.addPolygon(_polygon(building["polygon"]), pen, palette.alternateBase())
        marked = []
        for place in campus["places"]:
            brush = palette.highlight() if place["id"] == selected_id else palette.alternateBase()
            if "polygon" in place:
                feature = scene.addPolygon(_polygon(place["polygon"]), pen, brush)
            elif "position" in place:
                x, y = place["position"]
                feature = scene.addEllipse(x - 9, -y - 9, 18, 18, pen, brush)
            else:
                continue
            feature.setData(0, place["id"])
            feature.setToolTip(place["name"])
            feature.setCursor(Qt.CursorShape.PointingHandCursor)
            if place["id"] == selected_id:
                marked.append(feature)
        for feature in marked:
            outline = QPen(palette.link().color(), 2)
            outline.setCosmetic(True)
            feature.setPen(outline)
            feature.setZValue(1)
        scene.setSceneRect(boundary.boundingRect().adjusted(-12, -12, 12, 12))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            for feature in self.items(event.position().toPoint()):
                if place_id := feature.data(0):
                    self.place_clicked.emit(place_id)
                    return
        super().mouseReleaseEvent(event)


def _polygon(points: list) -> QPolygonF:
    return QPolygonF([QPointF(x, -y) for x, y in points])


class LocationPicker(QWidget):
    def __init__(self) -> None:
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
        self.room_combo.setEditable(True)
        self.room_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.room_combo.lineEdit().setPlaceholderText("选择目录教室或手动输入")

        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(SM)
        map_button = QPushButton("校区地图")
        map_button.clicked.connect(self._show_map)
        campus_row = QHBoxLayout()
        campus_row.addWidget(self.campus_combo, 1)
        campus_row.addWidget(map_button)
        form.addRow("校区", campus_row)
        self.campus_combo.setAccessibleName("校区")
        for name, combo in (
            ("建筑 / 地点", self.place_combo), ("楼层", self.floor_combo),
            ("房间 / 教室", self.room_combo),
        ):
            label = QLabel(name)
            label.setBuddy(combo)
            combo.setAccessibleName(name)
            form.addRow(label, combo)

        for campus_id, campus in self.campuses.items():
            self.campus_combo.addItem(campus["name"], campus_id)
        self.campus_combo.currentIndexChanged.connect(self._populate_places)
        self.place_combo.currentIndexChanged.connect(self._populate_floors)
        self.floor_combo.currentIndexChanged.connect(self._populate_rooms)
        self._populate_places()

    def _populate_places(self) -> None:
        campus = self.campuses[self.campus_combo.currentData()]
        self.place_combo.blockSignals(True)
        self.place_combo.clear()
        self.place_combo.addItem("请选择地点", None)
        places = [place for place in campus["locations"] if place.get("status") == "existing"]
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

    def select_place(self, place_id: str) -> bool:
        for index in range(1, self.place_combo.count()):
            if self.place_combo.itemData(index)["id"] == place_id:
                self.place_combo.setCurrentIndex(index)
                return True
        return False

    def _show_map(self) -> None:
        geometry = _read_catalog("campus_map_geometry.json")
        campus_id = self.campus_combo.currentData()
        campus = next(entry for entry in geometry["campuses"] if entry["id"] == campus_id)
        place = self.place_combo.currentData()
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{campus['name']} · 校区地图")
        dialog.resize(640, 540)
        layout = QVBoxLayout(dialog)
        view = CampusMap(campus, place["id"] if place else None)
        layout.addWidget(view, 1)
        credit = QLabel(geometry["attribution"])
        credit.setProperty("role", "secondary")
        credit.setWordWrap(True)
        layout.addWidget(credit)
        view.place_clicked.connect(
            lambda place_id: dialog.accept() if self.select_place(place_id) else None
        )
        close_button = QPushButton("关闭")
        close_button.clicked.connect(dialog.reject)
        layout.addWidget(close_button, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def value(self) -> str:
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
