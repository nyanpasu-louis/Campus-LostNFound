"""pytest 公共夹具。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import DEFAULT_CONFIG, AppConfig, load_config  # noqa: E402
from app.storage.database import Database  # noqa: E402
from app.storage.db_initializer import initialize_database  # noqa: E402


@pytest.fixture
def project_root() -> Path:
    return PROJECT_ROOT


@pytest.fixture
def raw_config() -> dict[str, Any]:
    """内置默认配置的深拷贝，测试可安全修改。"""
    return json.loads(json.dumps(DEFAULT_CONFIG))


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def config(config_file: Path) -> AppConfig:
    return load_config(config_file, env={})


@pytest.fixture
def database(tmp_path: Path) -> Database:
    instance = Database(tmp_path / "test.db")
    initialize_database(instance)
    return instance
