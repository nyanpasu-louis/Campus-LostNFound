"""资源状态检查脚本。

统计磁盘空间、运行数据目录大小、数据库/特征缓存/图片数量与模型权重状态，
帮助排查“磁盘不足”“模型未放置”等常见问题。本脚本不下载任何资源。

用法::

    python scripts/check_resources.py
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import load_config  # noqa: E402
from app.core.exceptions import AppError  # noqa: E402
from app.utils.image_utils import human_readable_size  # noqa: E402

MIN_FREE_BYTES = 1024 * 1024 * 1024  # 1 GiB


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查校园寻物通资源状态")
    parser.add_argument("--config", type=Path, default=None, help="配置文件路径")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        paths = config.resolved_paths(PROJECT_ROOT)
    except AppError as exc:
        print(f"[ERR] 配置加载失败：{exc}", file=sys.stderr)
        return 1

    warnings: list[str] = []

    usage = shutil.disk_usage(paths.data_dir if paths.data_dir.exists() else PROJECT_ROOT)
    print(f"数据目录    : {paths.data_dir}")
    print(f"磁盘可用    : {human_readable_size(usage.free)} / {human_readable_size(usage.total)}")
    if usage.free < MIN_FREE_BYTES:
        warnings.append("数据分区可用空间不足 1 GiB")

    print(f"运行数据    : {human_readable_size(_directory_size(paths.data_dir))}")
    print(f"数据库      : {_database_detail(paths.database_file)}")
    print(f"图片文件    : {_count_files(paths.images_dir)} 个")
    print(f"特征缓存    : {_count_files(paths.features_dir)} 个")
    print(f"模型目录    : {config.resolved_model_dir(PROJECT_ROOT)}")

    model_dir = config.resolved_model_dir(PROJECT_ROOT)
    model_size = _directory_size(model_dir)
    if model_size == 0:
        warnings.append("模型目录为空，AI 匹配将不可用（系统可降级运行）")
    else:
        print(f"模型占用    : {human_readable_size(model_size)}")

    if warnings:
        print("\n[WARN] 需要注意：")
        for item in warnings:
            print(f"  - {item}")
    else:
        print("\n资源状态正常。")
    return 0


def _directory_size(directory: Path) -> int:
    total = 0
    if not directory.exists():
        return total
    for root, _dirs, files in os.walk(directory):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def _count_files(directory: Path) -> int:
    if not directory.exists():
        return 0
    return sum(
        1
        for item in directory.rglob("*")
        if item.is_file() and not item.name.startswith(".")
    )


def _database_detail(database_file: Path) -> str:
    if not database_file.exists():
        return "未初始化（运行 python scripts/init_project.py）"
    detail = human_readable_size(database_file.stat().st_size)
    try:
        with sqlite3.connect(database_file) as connection:
            tables = connection.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"
            ).fetchone()[0]
    except sqlite3.Error:
        return f"{detail}，但无法读取（文件可能损坏或被占用）"
    return f"{detail}，{tables} 张表"


if __name__ == "__main__":
    raise SystemExit(main())
