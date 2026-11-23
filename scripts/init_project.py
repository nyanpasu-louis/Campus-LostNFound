"""项目初始化脚本。

执行内容（幂等）：
1. 加载配置并创建全部运行时目录；
2. 若 ``.env`` 不存在，则从 ``.env.example`` 复制一份；
3. 创建 SQLite 表结构与索引，写入 schema 版本。

用法::

    python scripts/init_project.py
    python scripts/init_project.py --config config.json
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import load_config  # noqa: E402
from app.core.exceptions import AppError  # noqa: E402
from app.storage.database import Database  # noqa: E402
from app.storage.db_initializer import SCHEMA_VERSION, initialize_database  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="初始化校园寻物通项目目录与数据库")
    parser.add_argument("--config", type=Path, default=None, help="配置文件路径")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        paths = config.resolved_paths(PROJECT_ROOT)
        paths.ensure_directories()
        print(f"[OK] 已创建运行时目录：{paths.data_dir}")

        _ensure_env_file()

        database = Database(paths.database_file)
        initialize_database(database)
        print(f"[OK] 数据库已就绪（schema v{SCHEMA_VERSION}）：{paths.database_file}")
        print("[OK] 初始化完成。下一步：python scripts/check_environment.py")
        return 0
    except AppError as exc:
        print(f"[ERR] 初始化失败：{exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"[ERR] 文件操作失败：{exc}", file=sys.stderr)
        return 1


def _ensure_env_file() -> None:
    env_path = PROJECT_ROOT / ".env"
    example_path = PROJECT_ROOT / ".env.example"
    if env_path.exists() or not example_path.is_file():
        return
    shutil.copyfile(example_path, env_path)
    print("[OK] 已从 .env.example 创建 .env（请按需修改）")


if __name__ == "__main__":
    raise SystemExit(main())
