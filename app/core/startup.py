"""启动检查与资源可用性检查。

启动检查只读取环境与文件系统状态，不加载模型、不发起网络请求，保证在
无网络、无模型权重的环境下也能给出清晰的诊断信息。
"""

from __future__ import annotations

import importlib.util
import platform
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.exceptions import StartupCheckError
from app.core.paths import DEFAULT_WORKSPACE_CLIP_WEIGHTS, iter_model_weight_files

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import AppConfig
    from app.core.paths import ProjectPaths

MIN_PYTHON = (3, 11)
MAX_TESTED_PYTHON = (3, 12)
MIN_SQLITE = (3, 31)

OPTIONAL_PACKAGES: dict[str, str] = {
    "python-dotenv": "dotenv",
    "Pillow": "PIL",
    "NumPy": "numpy",
    "PyTorch": "torch",
    "cn_clip": "cn_clip",
    "Streamlit": "streamlit",
    "PySide6": "PySide6",
}

REQUIRED_FOR_MODEL = ("PyTorch", "cn_clip")

STATUS_OK = "ok"
STATUS_WARNING = "warning"
STATUS_ERROR = "error"


@dataclass(frozen=True, slots=True)
class CheckResult:
    """单项检查结果。"""

    name: str
    status: str
    detail: str = ""

    def __post_init__(self) -> None:
        if self.status not in (STATUS_OK, STATUS_WARNING, STATUS_ERROR):
            raise ValueError(f"未知的检查状态：{self.status!r}")

    @property
    def ok(self) -> bool:
        return self.status != STATUS_ERROR


class StartupChecker:
    """聚合各项启动前检查。"""

    def __init__(self, config: AppConfig, paths: ProjectPaths) -> None:
        self._config = config
        self._paths = paths

    def run(
        self,
        *,
        require_model: bool = False,
        require_llm: bool = False,
    ) -> list[CheckResult]:
        """执行全部检查并返回结果列表。"""
        return [
            self._check_python(),
            self._check_platform(),
            self._check_directories(),
            self._check_sqlite(),
            self._check_database(),
            self._check_model(require_model),
            self._check_llm(require_llm),
            self._check_optional_packages(require_model),
        ]

    @staticmethod
    def has_errors(results: Sequence[CheckResult]) -> bool:
        return any(not result.ok for result in results)

    @staticmethod
    def _check_python() -> CheckResult:
        version = sys.version_info[:2]
        current = f"{version[0]}.{version[1]}"
        if version < MIN_PYTHON:
            return CheckResult(
                "Python 版本",
                STATUS_ERROR,
                f"当前 {current}，项目要求 >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]}",
            )
        if version > MAX_TESTED_PYTHON:
            tested = f"{MAX_TESTED_PYTHON[0]}.{MAX_TESTED_PYTHON[1]}"
            return CheckResult(
                "Python 版本",
                STATUS_WARNING,
                f"当前 {current} 高于已验证上限 {tested}，依赖兼容性需自行确认",
            )
        return CheckResult("Python 版本", STATUS_OK, current)

    @staticmethod
    def _check_platform() -> CheckResult:
        return CheckResult(
            "操作系统",
            STATUS_OK,
            f"{platform.system()} {platform.release()} ({platform.machine()})",
        )

    def _check_directories(self) -> CheckResult:
        unwritable = [
            str(directory)
            for directory in self._paths.all_directories()
            if not _is_writable(directory)
        ]
        if unwritable:
            return CheckResult(
                "运行时目录",
                STATUS_ERROR,
                "以下目录不可写：" + "；".join(unwritable),
            )
        directory_count = len(self._paths.all_directories())
        return CheckResult("运行时目录", STATUS_OK, f"共 {directory_count} 个目录可写")

    @staticmethod
    def _check_sqlite() -> CheckResult:
        if sqlite3.sqlite_version_info < MIN_SQLITE:
            return CheckResult(
                "SQLite 版本",
                STATUS_ERROR,
                f"当前 {sqlite3.sqlite_version}，要求 >= {'.'.join(map(str, MIN_SQLITE))}",
            )
        return CheckResult("SQLite 版本", STATUS_OK, sqlite3.sqlite_version)

    def _check_database(self) -> CheckResult:
        database = self._paths.database_file
        if not database.exists():
            return CheckResult(
                "数据库",
                STATUS_WARNING,
                f"尚未初始化：{database}（请运行 python scripts/init_project.py）",
            )
        try:
            with sqlite3.connect(database) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
        except sqlite3.Error as exc:
            return CheckResult("数据库", STATUS_ERROR, f"无法打开数据库：{exc}")
        if "schema_meta" not in tables:
            return CheckResult(
                "数据库",
                STATUS_WARNING,
                "数据库文件存在但缺少 schema_meta，请重新运行初始化脚本",
            )
        return CheckResult("数据库", STATUS_OK, str(database))

    def _check_model(self, required: bool) -> CheckResult:
        model_dir = self._config.resolved_model_dir(self._paths.project_root)
        available = bool(iter_model_weight_files(model_dir))
        if available:
            return CheckResult("本地模型权重", STATUS_OK, str(model_dir))
        if DEFAULT_WORKSPACE_CLIP_WEIGHTS.is_file():
            return CheckResult(
                "本地模型权重",
                STATUS_OK,
                f"使用工作区权重：{DEFAULT_WORKSPACE_CLIP_WEIGHTS}",
            )
        detail = f"未找到模型权重：{model_dir}（系统将以降级模式运行）"
        return CheckResult(
            "本地模型权重",
            STATUS_ERROR if required else STATUS_WARNING,
            detail,
        )

    def _check_llm(self, required: bool) -> CheckResult:
        llm = self._config.llm
        if not llm.enabled:
            return CheckResult("云端 LLM", STATUS_OK, "未启用，按离线模式运行")
        api_key = _read_api_key(llm.api_key_env)
        if api_key is None:
            detail = f"已启用但未设置环境变量 {llm.api_key_env}，描述整理功能将不可用"
            return CheckResult(
                "云端 LLM",
                STATUS_ERROR if required else STATUS_WARNING,
                detail,
            )
        return CheckResult("云端 LLM", STATUS_OK, f"已配置 {llm.provider} / {llm.model}")

    def _check_optional_packages(self, require_model: bool) -> CheckResult:
        relevant = ["python-dotenv", "Pillow", "NumPy", "PyTorch", "cn_clip"]
        if self._config.ui.framework == "streamlit":
            relevant.append("Streamlit")
        elif self._config.ui.framework == "pyside6":
            relevant.append("PySide6")
        missing = [name for name in relevant if not _has_module(OPTIONAL_PACKAGES[name])]
        if not missing:
            return CheckResult("可选依赖", STATUS_OK, "相关可选依赖已安装")
        detail = "未安装：" + "、".join(missing)
        if require_model and any(name in missing for name in REQUIRED_FOR_MODEL):
            return CheckResult("可选依赖", STATUS_ERROR, detail)
        return CheckResult("可选依赖", STATUS_WARNING, detail)


def ensure_supported_python() -> None:
    """检查 Python 版本，不满足最低要求时抛出异常。"""
    if sys.version_info[:2] < MIN_PYTHON:
        minimum = f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]}"
        raise StartupCheckError(
            f"需要 Python >= {minimum}，当前为 {sys.version_info.major}.{sys.version_info.minor}"
        )


def _has_module(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):  # pragma: no cover - 依赖导入环境
        return False


def _is_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".clf-probe-", delete=True):
            return True
    except OSError:
        return False


def _read_api_key(env_name: str) -> str | None:
    import os

    value = os.environ.get(env_name, "").strip()
    return value or None


__all__ = [
    "CheckResult",
    "MAX_TESTED_PYTHON",
    "MIN_PYTHON",
    "MIN_SQLITE",
    "OPTIONAL_PACKAGES",
    "StartupChecker",
    "ensure_supported_python",
]
