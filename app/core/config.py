"""应用配置读取、校验与读写接口。

优先级（从低到高）：

1. 模块内置默认值 :data:`DEFAULT_CONFIG`（必须与 ``config.json`` 保持一致）；
2. ``config.json`` 配置文件；
3. 环境变量（未显式传入 ``env`` 时，会尝试加载项目根目录的 ``.env``）。

安全约定：

- 本模块从环境变量读取 API Key，桌面端另支持使用 Windows 加密存储；
- ``config.json`` 中仅保存环境变量名称（``llm.api_key_env``），不保存密钥本体。
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.core.exceptions import ConfigError
from app.core.paths import (
    PROJECT_ROOT,
    ProjectPaths,
    resolve_path,
)

DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"
ENV_PREFIX = "CAMPUS_LOST_FOUND_"

SUPPORTED_ENVIRONMENTS = ("development", "testing", "production")
SUPPORTED_UI_FRAMEWORKS = ("pyside6",)
SUPPORTED_DEVICES = ("auto", "cpu", "cuda", "mps")
SUPPORTED_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

#: 内置默认配置。修改本字典时必须同步修改 ``config.json``（测试会校验一致性）。
DEFAULT_CONFIG: dict[str, Any] = {
    "app": {
        "name": "校园寻物通",
        "version": "0.1.0",
        "environment": "production",
    },
    "paths": {
        "data_dir": "data",
        "database_file": "data/database/campus_lost_found.db",
        "images_dir": "data/images",
        "features_dir": "data/features",
        "models_dir": "data/models",
        "logs_dir": "data/logs",
        "exports_dir": "data/exports",
    },
    "ai": {
        "model_name": "RN50",
        "model_dir": "data/clipcn",
        "device": "auto",
        "batch_size": 8,
        "feature_cache_enabled": True,
        "max_image_size_mb": 10,
        "allowed_image_formats": ["jpg", "jpeg", "png", "webp"],
    },
    "matching": {
        "weights": {
            "image_similarity": 0.55,
            "category": 0.15,
            "time": 0.15,
            "location": 0.15,
        },
        "candidate_limit": 20,
        "low_confidence_threshold": 0.35,
        "time_window_hours": 168,
        "location_radius_km": 3.0,
    },
    "ui": {
        "framework": "pyside6",
    },
    "llm": {
        "enabled": False,
        "provider": "openai-compatible",
        "base_url": "",
        "model": "",
        "api_key_env": "CAMPUS_LOST_FOUND_LLM_API_KEY",
        "timeout_seconds": 15,
        "max_retries": 2,
        "temperature": 0.2,
    },
    "logging": {
        "level": "INFO",
        "file_name": "campus_lost_found.log",
        "max_bytes": 5242880,
        "backup_count": 5,
    },
}

_DERIVED_DATA_PATHS: Mapping[str, Path] = {
    "database_file": Path("database") / "campus_lost_found.db",
    "images_dir": Path("images"),
    "features_dir": Path("features"),
    "models_dir": Path("models"),
    "logs_dir": Path("logs"),
    "exports_dir": Path("exports"),
}


@dataclass(frozen=True, slots=True)
class AppMeta:
    """应用元信息。"""

    name: str
    version: str
    environment: str


@dataclass(frozen=True, slots=True)
class PathsConfig:
    """原始路径配置（可能是相对路径，使用前需转换为 :class:`ProjectPaths`）。"""

    data_dir: str
    database_file: str
    images_dir: str
    features_dir: str
    models_dir: str
    logs_dir: str
    exports_dir: str


@dataclass(frozen=True, slots=True)
class AIConfig:
    """本地图文模型相关配置。"""

    model_name: str
    model_dir: str
    device: str
    batch_size: int
    feature_cache_enabled: bool
    max_image_size_mb: float
    allowed_image_formats: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MatchingWeights:
    """业务融合排序权重。

    ``image_similarity`` 只作用于归一化后的模型相似度，不直接代表物品相同的概率。
    """

    image_similarity: float
    category: float
    time: float
    location: float

    def total(self) -> float:
        return self.image_similarity + self.category + self.time + self.location

    def as_dict(self) -> dict[str, float]:
        return {
            "image_similarity": self.image_similarity,
            "category": self.category,
            "time": self.time,
            "location": self.location,
        }


@dataclass(frozen=True, slots=True)
class MatchingConfig:
    """候选筛选与排序配置。"""

    weights: MatchingWeights
    candidate_limit: int
    low_confidence_threshold: float
    time_window_hours: float
    location_radius_km: float


@dataclass(frozen=True, slots=True)
class UIConfig:
    """桌面界面配置。"""

    framework: str


@dataclass(frozen=True, slots=True)
class LLMConfig:
    """云端 LLM 辅助配置（不包含密钥本体）。"""

    enabled: bool
    provider: str
    base_url: str
    model: str
    api_key_env: str
    timeout_seconds: float
    max_retries: int
    temperature: float

    @property
    def is_remote_ready(self) -> bool:
        """配置层面是否具备发起请求的条件（不检查密钥是否存在）。"""
        return self.enabled and bool(self.base_url) and bool(self.model)


@dataclass(frozen=True, slots=True)
class LoggingConfig:
    """日志配置。"""

    level: str
    file_name: str
    max_bytes: int
    backup_count: int


@dataclass(frozen=True, slots=True)
class AppConfig:
    """不可变的应用配置快照。"""

    meta: AppMeta
    paths: PathsConfig
    ai: AIConfig
    matching: MatchingConfig
    ui: UIConfig
    llm: LLMConfig
    logging: LoggingConfig

    def resolved_paths(self, project_root: Path | None = None) -> ProjectPaths:
        """把路径配置转换为绝对路径集合。"""
        return ProjectPaths.from_mapping(
            asdict(self.paths),
            project_root=project_root or PROJECT_ROOT,
        )

    def resolved_model_dir(self, project_root: Path | None = None) -> Path:
        """模型权重目录的绝对路径。"""
        return resolve_path(self.ai.model_dir, base=project_root or PROJECT_ROOT)

    def to_dict(self) -> dict[str, Any]:
        """导出为可序列化字典（不含任何密钥）。"""
        return asdict(self)


def load_config(
    config_path: str | Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> AppConfig:
    """加载并校验配置。

    :param config_path: 显式配置文件路径；为 ``None`` 时读取
        ``CAMPUS_LOST_FOUND_CONFIG_FILE`` 或默认的 ``config.json``。
    :param env: 环境变量映射；测试时可注入，传入空字典可禁用 ``.env`` 加载。
    :raises ConfigError: 文件缺失（显式指定时）、JSON 格式错误或字段校验失败。
    """
    env_map = _resolve_env(env)
    path, explicit = _resolve_config_path(config_path, env_map)

    raw = copy.deepcopy(DEFAULT_CONFIG)
    if path.exists():
        raw = _deep_merge(raw, _read_json(path))
    elif explicit:
        raise ConfigError(f"配置文件不存在：{path}")

    raw = apply_env_overrides(raw, env_map)
    validate_config(raw)
    return _build_config(raw)


def get_env_api_key(
    api_key_env: str,
    *,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """按环境变量名称读取密钥；未配置时返回 ``None``。"""
    name = api_key_env.strip()
    if not name:
        return None
    env_map = _resolve_env(env)
    value = env_map.get(name, "").strip()
    return value or None


def get_llm_api_key(config: AppConfig, *, env: Mapping[str, str] | None = None) -> str | None:
    """从环境变量读取 LLM API Key；未配置时返回 ``None``。

    禁止把返回值写入明文配置文件或日志。
    """
    return get_env_api_key(config.llm.api_key_env, env=env)


def apply_env_overrides(raw: Mapping[str, Any], env: Mapping[str, str]) -> dict[str, Any]:
    """应用环境变量覆盖，返回新的配置字典。"""
    data = copy.deepcopy(dict(raw))
    for section in ("paths", "ai", "matching", "ui", "llm", "logging"):
        data.setdefault(section, {})
        if not isinstance(data[section], dict):
            raise ConfigError(f"配置项 {section} 必须是对象")

    data_dir = _env_text(env, "DATA_DIR")
    if data_dir:
        data["paths"]["data_dir"] = data_dir
        for key, relative in _DERIVED_DATA_PATHS.items():
            data["paths"][key] = str(Path(data_dir) / relative)

    for env_name, key in (
        ("DATABASE_FILE", "database_file"),
        ("IMAGES_DIR", "images_dir"),
        ("FEATURES_DIR", "features_dir"),
        ("MODELS_DIR", "models_dir"),
        ("LOGS_DIR", "logs_dir"),
        ("EXPORTS_DIR", "exports_dir"),
    ):
        value = _env_text(env, env_name)
        if value:
            data["paths"][key] = value

    model_dir = _env_text(env, "MODEL_DIR")
    if model_dir:
        data["ai"]["model_dir"] = model_dir

    device = _env_text(env, "DEVICE")
    if device:
        data["ai"]["device"] = device

    batch_size = _env_int(env, "BATCH_SIZE")
    if batch_size is not None:
        data["ai"]["batch_size"] = batch_size

    max_image_size = _env_float(env, "MAX_IMAGE_SIZE_MB")
    if max_image_size is not None:
        data["ai"]["max_image_size_mb"] = max_image_size

    framework = _env_text(env, "UI_FRAMEWORK")
    if framework:
        data["ui"]["framework"] = framework

    log_level = _env_text(env, "LOG_LEVEL")
    if log_level:
        data["logging"]["level"] = log_level

    llm_enabled = _env_bool(env, "LLM_ENABLED")
    if llm_enabled is not None:
        data["llm"]["enabled"] = llm_enabled

    for env_name, key in (
        ("LLM_BASE_URL", "base_url"),
        ("LLM_MODEL", "model"),
        ("LLM_PROVIDER", "provider"),
        ("LLM_API_KEY_ENV", "api_key_env"),
    ):
        value = _env_text(env, env_name)
        if value:
            data["llm"][key] = value

    timeout = _env_float(env, "LLM_TIMEOUT_SECONDS")
    if timeout is not None:
        data["llm"]["timeout_seconds"] = timeout

    retries = _env_int(env, "LLM_MAX_RETRIES")
    if retries is not None:
        data["llm"]["max_retries"] = retries

    temperature = _env_float(env, "LLM_TEMPERATURE")
    if temperature is not None:
        data["llm"]["temperature"] = temperature

    return data


def validate_config(raw: Mapping[str, Any]) -> None:
    """校验配置结构；任一字段不合法时抛出 :class:`ConfigError`。"""
    app = _section(raw, "app", "app")
    _text(app, "name", "app.name")
    _text(app, "version", "app.version")
    environment = _text(app, "environment", "app.environment")
    if environment not in SUPPORTED_ENVIRONMENTS:
        raise ConfigError(
            f"配置项 app.environment 必须是 {SUPPORTED_ENVIRONMENTS} 之一，当前为：{environment!r}"
        )

    paths = _section(raw, "paths", "paths")
    for key in (
        "data_dir",
        "database_file",
        "images_dir",
        "features_dir",
        "models_dir",
        "logs_dir",
        "exports_dir",
    ):
        _text(paths, key, f"paths.{key}")

    ai = _section(raw, "ai", "ai")
    _text(ai, "model_name", "ai.model_name")
    _text(ai, "model_dir", "ai.model_dir")
    device = _text(ai, "device", "ai.device")
    if device not in SUPPORTED_DEVICES:
        raise ConfigError(f"配置项 ai.device 必须是 {SUPPORTED_DEVICES} 之一，当前为：{device!r}")
    _integer(ai, "batch_size", "ai.batch_size", minimum=1, maximum=256)
    _boolean(ai, "feature_cache_enabled", "ai.feature_cache_enabled")
    _number(ai, "max_image_size_mb", "ai.max_image_size_mb", minimum=0, exclusive_min=True)
    formats = _string_list(ai, "allowed_image_formats", "ai.allowed_image_formats")
    if not formats:
        raise ConfigError("配置项 ai.allowed_image_formats 不能为空")
    for value in formats:
        normalized = value.lower().lstrip(".")
        if not normalized.isalnum() or not 2 <= len(normalized) <= 5:
            raise ConfigError(f"配置项 ai.allowed_image_formats 含非法格式：{value!r}")

    matching = _section(raw, "matching", "matching")
    weights = _section(matching, "weights", "matching.weights")
    weight_values: dict[str, float] = {}
    for key in ("image_similarity", "category", "time", "location"):
        weight_values[key] = _number(
            weights,
            key,
            f"matching.weights.{key}",
            minimum=0,
            maximum=1,
        )
    if sum(weight_values.values()) <= 0:
        raise ConfigError("matching.weights 的权重总和必须大于 0")
    _integer(matching, "candidate_limit", "matching.candidate_limit", minimum=1, maximum=100)
    _number(
        matching,
        "low_confidence_threshold",
        "matching.low_confidence_threshold",
        minimum=0,
        maximum=1,
    )
    _number(
        matching,
        "time_window_hours",
        "matching.time_window_hours",
        minimum=0,
        exclusive_min=True,
    )
    _number(matching, "location_radius_km", "matching.location_radius_km", minimum=0)

    ui = _section(raw, "ui", "ui")
    framework = _text(ui, "framework", "ui.framework")
    if framework not in SUPPORTED_UI_FRAMEWORKS:
        raise ConfigError(
            f"配置项 ui.framework 必须是 {SUPPORTED_UI_FRAMEWORKS} 之一，当前为：{framework!r}"
        )

    llm = _section(raw, "llm", "llm")
    validate_llm_config(llm)

    logging_cfg = _section(raw, "logging", "logging")
    level = _text(logging_cfg, "level", "logging.level").upper()
    if level not in SUPPORTED_LOG_LEVELS:
        raise ConfigError(
            f"配置项 logging.level 必须是 {SUPPORTED_LOG_LEVELS} 之一，当前为：{level!r}"
        )
    file_name = _text(logging_cfg, "file_name", "logging.file_name")
    if Path(file_name).name != file_name or not file_name.endswith(".log"):
        raise ConfigError("配置项 logging.file_name 必须是不含路径的 .log 文件名")
    _integer(logging_cfg, "max_bytes", "logging.max_bytes", minimum=1024)
    _integer(logging_cfg, "backup_count", "logging.backup_count", minimum=0, maximum=100)


def validate_llm_config(llm: Mapping[str, Any]) -> None:
    enabled = _boolean(llm, "enabled", "llm.enabled")
    _text(llm, "provider", "llm.provider")
    base_url = _optional_text(llm, "base_url", "llm.base_url")
    model = _optional_text(llm, "model", "llm.model")
    _text(llm, "api_key_env", "llm.api_key_env")
    _number(llm, "timeout_seconds", "llm.timeout_seconds", minimum=1, maximum=300)
    _integer(llm, "max_retries", "llm.max_retries", minimum=0, maximum=10)
    _number(llm, "temperature", "llm.temperature", minimum=0, maximum=2)
    if enabled and (not base_url or not model):
        raise ConfigError("启用 LLM 时必须同时配置 llm.base_url 与 llm.model")


class ConfigManager:
    """配置读写接口。

    读取时合并内置默认值、配置文件与环境变量；保存时只写回配置文件本身，
    绝不写入环境变量中的密钥。
    """

    def __init__(
        self,
        config_path: str | Path | None = None,
        *,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._config_path = Path(config_path) if config_path is not None else None
        self._env = env

    @property
    def config_path(self) -> Path:
        path, _ = _resolve_config_path(self._config_path, _resolve_env(self._env))
        return path

    def load(self) -> AppConfig:
        """加载配置（应用环境变量覆盖）。"""
        return load_config(self._config_path, env=self._env)

    def reload(self) -> AppConfig:
        """重新加载配置，语义与 :meth:`load` 相同。"""
        return self.load()

    def read_raw(self) -> dict[str, Any]:
        """读取未应用环境变量覆盖的原始配置（已合并默认值）。"""
        path, explicit = _resolve_config_path(self._config_path, _resolve_env(self._env))
        raw = copy.deepcopy(DEFAULT_CONFIG)
        if path.exists():
            raw = _deep_merge(raw, _read_json(path))
        elif explicit:
            raise ConfigError(f"配置文件不存在：{path}")
        return raw

    def save(self, raw: Mapping[str, Any] | None = None) -> Path:
        """校验后原子写入配置文件，返回实际写入路径。"""
        path, _ = _resolve_config_path(self._config_path, _resolve_env(self._env))
        data = copy.deepcopy(dict(raw)) if raw is not None else self.read_raw()
        validate_config(data)
        _atomic_write_json(path, data)
        return path


def _build_config(raw: Mapping[str, Any]) -> AppConfig:
    app = raw["app"]
    paths = raw["paths"]
    ai = raw["ai"]
    matching = raw["matching"]
    weights = matching["weights"]
    ui = raw["ui"]
    llm = raw["llm"]
    logging_cfg = raw["logging"]

    return AppConfig(
        meta=AppMeta(
            name=str(app["name"]).strip(),
            version=str(app["version"]).strip(),
            environment=str(app["environment"]).strip(),
        ),
        paths=PathsConfig(
            data_dir=str(paths["data_dir"]).strip(),
            database_file=str(paths["database_file"]).strip(),
            images_dir=str(paths["images_dir"]).strip(),
            features_dir=str(paths["features_dir"]).strip(),
            models_dir=str(paths["models_dir"]).strip(),
            logs_dir=str(paths["logs_dir"]).strip(),
            exports_dir=str(paths["exports_dir"]).strip(),
        ),
        ai=AIConfig(
            model_name=str(ai["model_name"]).strip(),
            model_dir=str(ai["model_dir"]).strip(),
            device=str(ai["device"]).strip().lower(),
            batch_size=int(ai["batch_size"]),
            feature_cache_enabled=bool(ai["feature_cache_enabled"]),
            max_image_size_mb=float(ai["max_image_size_mb"]),
            allowed_image_formats=tuple(
                str(value).strip().lower().lstrip(".") for value in ai["allowed_image_formats"]
            ),
        ),
        matching=MatchingConfig(
            weights=MatchingWeights(
                image_similarity=float(weights["image_similarity"]),
                category=float(weights["category"]),
                time=float(weights["time"]),
                location=float(weights["location"]),
            ),
            candidate_limit=int(matching["candidate_limit"]),
            low_confidence_threshold=float(matching["low_confidence_threshold"]),
            time_window_hours=float(matching["time_window_hours"]),
            location_radius_km=float(matching["location_radius_km"]),
        ),
        ui=UIConfig(framework=str(ui["framework"]).strip().lower()),
        llm=LLMConfig(
            enabled=bool(llm["enabled"]),
            provider=str(llm["provider"]).strip(),
            base_url=str(llm["base_url"]).strip(),
            model=str(llm["model"]).strip(),
            api_key_env=str(llm["api_key_env"]).strip(),
            timeout_seconds=float(llm["timeout_seconds"]),
            max_retries=int(llm["max_retries"]),
            temperature=float(llm["temperature"]),
        ),
        logging=LoggingConfig(
            level=str(logging_cfg["level"]).strip().upper(),
            file_name=str(logging_cfg["file_name"]).strip(),
            max_bytes=int(logging_cfg["max_bytes"]),
            backup_count=int(logging_cfg["backup_count"]),
        ),
    )


def _resolve_env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    if env is not None:
        return env
    _load_dotenv()
    return os.environ


def _load_dotenv() -> None:
    """尽力加载 ``.env``；未安装 python-dotenv 时静默跳过。"""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    try:
        load_dotenv(PROJECT_ROOT / ".env", override=False)
    except OSError:  # pragma: no cover - 依赖文件系统状态
        return


def _resolve_config_path(
    config_path: str | Path | None,
    env: Mapping[str, str],
) -> tuple[Path, bool]:
    if config_path is not None:
        return resolve_path(config_path, base=PROJECT_ROOT), True
    env_value = env.get(f"{ENV_PREFIX}CONFIG_FILE", "").strip()
    if env_value:
        return resolve_path(env_value, base=PROJECT_ROOT), True
    return DEFAULT_CONFIG_PATH, False


def _read_json(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"无法读取配置文件：{path}", details={"error": str(exc)}) from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"配置文件 JSON 格式错误：{path}（第 {exc.lineno} 行，第 {exc.colno} 列）"
        ) from exc
    if not isinstance(data, dict):
        raise ConfigError("配置文件根节点必须是 JSON 对象")
    return data


def _deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(dict(base))
    for key, value in override.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, Mapping):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    except OSError as exc:  # pragma: no cover - 依赖文件系统状态
        raise ConfigError(f"无法写入配置文件：{path}", details={"error": str(exc)}) from exc


def _env_text(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(f"{ENV_PREFIX}{name}")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _env_bool(env: Mapping[str, str], name: str) -> bool | None:
    value = _env_text(env, name)
    if value is None:
        return None
    return _parse_bool(value, f"{ENV_PREFIX}{name}")


def _env_int(env: Mapping[str, str], name: str) -> int | None:
    value = _env_text(env, name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigError(f"环境变量 {ENV_PREFIX}{name} 必须是整数，当前为：{value!r}") from exc


def _env_float(env: Mapping[str, str], name: str) -> float | None:
    value = _env_text(env, name)
    if value is None:
        return None
    try:
        return float(value)
    except ValueError as exc:
        raise ConfigError(f"环境变量 {ENV_PREFIX}{name} 必须是数字，当前为：{value!r}") from exc


def _parse_bool(value: str, source: str) -> bool:
    lowered = value.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{source} 必须是布尔值（true/false），当前为：{value!r}")


def _section(container: Mapping[str, Any], key: str, path: str) -> Mapping[str, Any]:
    value = container.get(key)
    if not isinstance(value, Mapping):
        raise ConfigError(f"配置项 {path} 必须是对象")
    return value


def _text(container: Mapping[str, Any], key: str, path: str) -> str:
    value = container.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"配置项 {path} 必须是非空字符串")
    return value.strip()


def _optional_text(container: Mapping[str, Any], key: str, path: str) -> str:
    value = container.get(key)
    if not isinstance(value, str):
        raise ConfigError(f"配置项 {path} 必须是字符串")
    return value.strip()


def _boolean(container: Mapping[str, Any], key: str, path: str) -> bool:
    value = container.get(key)
    if not isinstance(value, bool):
        raise ConfigError(f"配置项 {path} 必须是布尔值")
    return value


def _number(
    container: Mapping[str, Any],
    key: str,
    path: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    exclusive_min: bool = False,
) -> float:
    value = container.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"配置项 {path} 必须是数字")
    number = float(value)
    if minimum is not None:
        if exclusive_min and number <= minimum:
            raise ConfigError(f"配置项 {path} 必须大于 {minimum}")
        if not exclusive_min and number < minimum:
            raise ConfigError(f"配置项 {path} 不能小于 {minimum}")
    if maximum is not None and number > maximum:
        raise ConfigError(f"配置项 {path} 不能大于 {maximum}")
    return number


def _integer(
    container: Mapping[str, Any],
    key: str,
    path: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    value = container.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"配置项 {path} 必须是整数")
    if minimum is not None and value < minimum:
        raise ConfigError(f"配置项 {path} 不能小于 {minimum}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"配置项 {path} 不能大于 {maximum}")
    return value


def _string_list(container: Mapping[str, Any], key: str, path: str) -> list[str]:
    value = container.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"配置项 {path} 必须是字符串数组")
    return value


__all__ = [
    "DEFAULT_CONFIG",
    "DEFAULT_CONFIG_PATH",
    "AppConfig",
    "AppMeta",
    "AIConfig",
    "ConfigManager",
    "LLMConfig",
    "LoggingConfig",
    "MatchingConfig",
    "MatchingWeights",
    "PathsConfig",
    "SUPPORTED_DEVICES",
    "SUPPORTED_ENVIRONMENTS",
    "SUPPORTED_LOG_LEVELS",
    "SUPPORTED_UI_FRAMEWORKS",
    "UIConfig",
    "apply_env_overrides",
    "get_env_api_key",
    "get_llm_api_key",
    "load_config",
    "validate_config",
]
