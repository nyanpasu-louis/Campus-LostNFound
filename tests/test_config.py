"""配置读取与校验测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.core.config import (
    DEFAULT_CONFIG,
    ConfigManager,
    get_llm_api_key,
    load_config,
)
from app.core.exceptions import ConfigError


def test_default_config_matches_config_file(project_root: Path) -> None:
    file_raw = json.loads((project_root / "config.json").read_text(encoding="utf-8"))
    assert file_raw == DEFAULT_CONFIG


def test_load_project_config(project_root: Path) -> None:
    config = load_config(project_root / "config.json", env={})
    assert config.meta.name == "校园寻物通"
    assert config.ui.framework == "pyside6"
    assert config.matching.weights.total() > 0
    assert config.ai.allowed_image_formats[0] == "jpg"


def test_missing_explicit_config_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.json", env={})


def test_invalid_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path, env={})


def test_negative_weight_rejected(tmp_path: Path, raw_config: dict) -> None:
    raw_config["matching"]["weights"]["image_similarity"] = -0.1
    path = tmp_path / "config.json"
    path.write_text(json.dumps(raw_config, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path, env={})


def test_env_overrides_paths_and_ui(tmp_path: Path, config_file: Path) -> None:
    custom_data = tmp_path / "custom_data"
    config = load_config(
        config_file,
        env={
            "CAMPUS_LOST_FOUND_DATA_DIR": str(custom_data),
            "CAMPUS_LOST_FOUND_UI_FRAMEWORK": "streamlit",
            "CAMPUS_LOST_FOUND_LOG_LEVEL": "DEBUG",
        },
    )
    paths = config.resolved_paths(tmp_path)
    assert paths.data_dir == custom_data.resolve()
    assert paths.database_file == (custom_data / "database" / "campus_lost_found.db").resolve()
    assert config.ui.framework == "streamlit"
    assert config.logging.level == "DEBUG"


def test_invalid_env_value_raises(config_file: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(config_file, env={"CAMPUS_LOST_FOUND_LLM_ENABLED": "maybe"})


def test_api_key_only_from_environment(project_root: Path) -> None:
    config = load_config(project_root / "config.json", env={})
    assert not hasattr(config.llm, "api_key")
    assert get_llm_api_key(config, env={}) is None
    assert (
        get_llm_api_key(
            config,
            env={"CAMPUS_LOST_FOUND_LLM_API_KEY": "secret-value"},
        )
        == "secret-value"
    )


def test_config_manager_save_roundtrip(config_file: Path) -> None:
    manager = ConfigManager(config_file, env={})
    original = manager.load()
    saved = manager.save()
    assert saved == config_file.resolve()
    reloaded = load_config(config_file, env={})
    assert reloaded == original
