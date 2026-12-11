"""Prepare a local, explicitly synthetic lost/found dataset from the collection sheet.

The source workbook has photos and short notes, not event timestamps or locations.
This script never treats questionnaire submission time as a lost/found event time.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.paths import PROJECT_ROOT as APP_PROJECT_ROOT

PROJECT_ROOT = APP_PROJECT_ROOT

WORKSPACE_ROOT = PROJECT_ROOT.parent
DEFAULT_SOURCE_XLSX = (
    WORKSPACE_ROOT / "材料收集" / "文件收集表（收集结果）" / "文件收集表（收集结果）.xlsx"
)
DEFAULT_IMAGE_DIR = DEFAULT_SOURCE_XLSX.parent / "图片"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "local_validation" / "collected_items.json"
LOCATION_CATALOG = (
    PROJECT_ROOT / "docs" / "reference" / "campus_location_demo" / "campus_location_catalog.json"
)
CLASSROOM_CATALOG = (
    PROJECT_ROOT / "docs" / "reference" / "campus_location_demo" / "classroom_catalog.json"
)
LOCAL_TZ = timezone(timedelta(hours=8))
OWNER_TEMPLATES = (
    "我遗失的物品是{label}，这是目前能提供的外观描述。",
    "请帮我找一件{label}；若有相似候选，我会再核对细节。",
    "失物外观备注：{label}。",
)
FOUNDER_TEMPLATES = (
    "我在校园里捡到一件物品，外观备注为{label}，可由失主补充核验。",
    "拾得物品的主要特征是{label}，照片可供进一步确认。",
    "招领物品外观备注：{label}，可联系拾得者进一步核验。",
)


def _parse_filenames(upload_cell: Any) -> list[str]:
    """Split concatenated upload names at image extensions, preserving spaces."""
    raw = str(upload_cell or "").strip()
    if not raw:
        return []
    names: list[str] = []
    cursor = 0
    for match in re.finditer(r"\.(?:png|jpe?g|webp)(?=\s|$)", raw, flags=re.IGNORECASE):
        name = raw[cursor : match.end()].strip()
        if name:
            names.append(name)
        cursor = match.end()
    if raw[cursor:].strip():
        raise ValueError(f"图片字段中有无法识别的尾部内容：{raw[cursor:]!r}")
    return names


def _read_locations(seed: int) -> list[dict[str, Any]]:
    catalog = json.loads(LOCATION_CATALOG.read_text(encoding="utf-8"))
    classroom_catalog = json.loads(CLASSROOM_CATALOG.read_text(encoding="utf-8"))
    rooms_by_location: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for room in classroom_catalog["rooms"]:
        if room.get("mapping_status") != "mapped" or room.get("floor") is None:
            continue
        room_number = re.search(r"(\d{2,4})$", str(room.get("name", "")))
        if room_number is None:
            continue
        key = (room["campus_id"], room["location_id"])
        rooms_by_location.setdefault(key, []).append(
            {"floor": int(room["floor"]), "room": room_number.group(1)}
        )

    places: list[dict[str, Any]] = []
    for campus in catalog["campuses"]:
        for place in campus["locations"]:
            if place.get("status") != "existing":
                continue
            display_name = place.get("display_name") or place["name"]
            rooms = rooms_by_location.get((campus["id"], place["id"]), [])
            places.append(
                {
                    "campus_id": campus["id"],
                    "campus_name": campus["name"],
                    "location_id": place["id"],
                    "name": display_name,
                    "rooms": rooms,
                }
            )
    if not places:
        raise ValueError("校内地点目录中没有可用地点")
    return places


def _event_locations(
    place: dict[str, Any],
    rng: random.Random,
) -> tuple[str, str, str | None, int | None, str | None]:
    """Return lost/found locations with controlled granularity variation."""
    base = f"{place['campus_name']}{place['name']}"
    rooms = place["rooms"]
    if not rooms:
        return base, base, None, None, None

    room = rng.choice(rooms)
    found = f"{base}{room['floor']}层{room['room']}室"
    granularity = rng.choices(("room", "floor", "building"), weights=(55, 30, 15), k=1)[0]
    if granularity == "room":
        lost = found
    elif granularity == "floor":
        lost = f"{base}{room['floor']}层"
    else:
        lost = base
    return lost, found, granularity, room["floor"], room["room"]


def _workspace_relative(path: Path) -> str:
    return Path(os.path.relpath(path.resolve(), WORKSPACE_ROOT)).as_posix()


def prepare_dataset(
    source_xlsx: Path,
    image_dir: Path,
    output_path: Path,
    *,
    seed: int = 20261205,
) -> dict[str, Any]:
    source_xlsx = source_xlsx.expanduser().resolve()
    image_dir = image_dir.expanduser().resolve()
    if not source_xlsx.is_file():
        raise FileNotFoundError(f"找不到收集表：{source_xlsx}")
    if not image_dir.is_dir():
        raise FileNotFoundError(f"找不到图片文件夹：{image_dir}")

    workbook = load_workbook(source_xlsx, read_only=True, data_only=True)
    sheet = workbook.active
    headers = [str(value or "").strip() for value in next(sheet.iter_rows(values_only=True))]
    note_header = next(
        (name for name in ("备注（必填）", "备注（选填）") if name in headers),
        None,
    )
    required = {"上传图片（必填）", "提交时间（自动）"}
    if not required.issubset(set(headers)) or note_header is None:
        missing = sorted(required - set(headers))
        if note_header is None:
            missing.append("备注（必填/选填）")
        raise ValueError(f"收集表缺少列：{missing}")
    columns = {
        "上传图片（必填）": headers.index("上传图片（必填）"),
        "提交时间（自动）": headers.index("提交时间（自动）"),
        note_header: headers.index(note_header),
    }

    rng = random.Random(seed)
    places = _read_locations(seed)
    source_items: list[dict[str, Any]] = []
    errors: list[str] = []
    source_rows = list(sheet.iter_rows(min_row=2, values_only=True))
    for source_row, row in enumerate(source_rows, start=2):
        uploaded = _parse_filenames(row[columns["上传图片（必填）"]])
        label = str(row[columns[note_header]] or "未填写物品描述").strip()
        if len(uploaded) != 2:
            errors.append(f"第 {source_row} 行应有两张图片，实际 {len(uploaded)} 张")
            continue
        by_suffix = {"_01": None, "_02": None}
        for name in uploaded:
            path = Path(name)
            role = (
                "_01" if path.stem.endswith("_01") else "_02" if path.stem.endswith("_02") else None
            )
            if role is None or by_suffix[role] is not None:
                errors.append(f"第 {source_row} 行无法唯一识别 _01/_02 图片：{name}")
                continue
            full_path = image_dir / name
            if not full_path.is_file():
                errors.append(f"第 {source_row} 行找不到图片：{full_path}")
                continue
            try:
                with Image.open(full_path) as image:
                    image.verify()
            except Exception as exc:  # pragma: no cover - depends on collected files
                errors.append(f"第 {source_row} 行图片无法解码：{name} ({exc})")
                continue
            by_suffix[role] = full_path
        if any(path is None for path in by_suffix.values()):
            continue

        item_index = len(source_items)
        place = rng.choice(places)
        owner_location, found_location, granularity, floor, room = _event_locations(place, rng)
        found_at = datetime(2026, 12, 1, 8, tzinfo=LOCAL_TZ) + timedelta(hours=rng.randrange(0, 96))
        lost_at = found_at - timedelta(hours=rng.randrange(1, 73))
        source_submission = row[columns["提交时间（自动）"]]
        source_items.append(
            {
                "id": f"OBJ{item_index + 1:03d}",
                "record_id": 1001 + item_index,
                "source_row": source_row,
                "source_note": label,
                "owner_text": OWNER_TEMPLATES[item_index % len(OWNER_TEMPLATES)].format(
                    label=label
                ),
                "found_text": FOUNDER_TEMPLATES[(item_index + 1) % len(FOUNDER_TEMPLATES)].format(
                    label=label
                ),
                "owner_image_path": _workspace_relative(Path(by_suffix["_01"])),
                "found_image_path": _workspace_relative(Path(by_suffix["_02"])),
                "assumed_pair_roles": {"_01": "owner_loss_image", "_02": "found_record_image"},
                "owner_at": lost_at.isoformat(timespec="minutes"),
                "found_at": found_at.isoformat(timespec="minutes"),
                "owner_location": owner_location,
                "found_location": found_location,
                "location_catalog": {
                    "campus_id": place["campus_id"],
                    "campus_name": place["campus_name"],
                    "location_id": place["location_id"],
                    "location_name": place["name"],
                    "owner_granularity": granularity or "building",
                    "floor": floor,
                    "room": room,
                },
                "synthetic_event_metadata": True,
                "source_submission_time": (
                    source_submission.isoformat()
                    if isinstance(source_submission, datetime)
                    else str(source_submission or "")
                ),
            }
        )

    if errors:
        raise ValueError("收集表校验失败：\n" + "\n".join(errors[:30]))
    if len(source_items) < 10:
        raise ValueError(f"有效配对样本过少：{len(source_items)}，至少需要 10 条")

    manifest = {
        "schema_version": 1,
        "created_at": datetime.now(LOCAL_TZ).isoformat(timespec="seconds"),
        "source_workbook": source_xlsx.name,
        "source_image_directory": _workspace_relative(image_dir),
        "item_count": len(source_items),
        "role_assumption": "文件名以 _01 结尾的照片视作失主侧；以 _02 结尾的照片视作拾得者侧。",
        "synthetic_data_notice": (
            "owner_text/found_text 是从备注扩写的模拟描述；owner_at/found_at 与地点为"
            "随机生成的配对模拟字段；source_submission_time 只用于来源追溯，未当作事件时间。"
        ),
        "items": source_items,
    }
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-xlsx", type=Path, default=DEFAULT_SOURCE_XLSX)
    parser.add_argument("--image-dir", type=Path, default=DEFAULT_IMAGE_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=20261205)
    args = parser.parse_args()
    manifest = prepare_dataset(args.source_xlsx, args.image_dir, args.output, seed=args.seed)
    print(f"有效配对数：{manifest['item_count']}")
    print("模拟字段：每条生成失主描述/拾得描述、遗失时间/拾得时间和地点层级")
    print(f"角色假设：{manifest['role_assumption']}")
    print(f"清单已写入：{args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
