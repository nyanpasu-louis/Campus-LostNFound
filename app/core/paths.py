"""跨平台路径管理。

所有业务代码必须通过本模块或 ``pathlib.Path`` 处理路径，禁止硬编码 macOS 或
Windows 专属写法。相对路径统一相对项目根目录解析；配置中也可以使用绝对路径，
以便把运行数据放到用户数据目录。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from app.core.exceptions import StorageError

#: 项目根目录（包含 ``config.json`` 与 ``main.py`` 的目录）。
PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]

# Convenience path for the workspace-level Chinese-CLIP checkpoint used in the
# local validation prototype. Repositories without this sibling folder continue
# to use the configured ``data/clipcn`` model directory.
DEFAULT_WORKSPACE_CLIP_WEIGHTS: Path = PROJECT_ROOT.parent / "项目" / "clip_cn_rn50.pt"

#: 未在配置中显式指定时，各运行时目录相对 ``data_dir`` 的默认位置。
DEFAULT_DATA_SUBDIRECTORIES: Mapping[str, Path] = {
    "database_file": Path("database") / "campus_lost_found.db",
    "images_dir": Path("images"),
    "features_dir": Path("features"),
    "models_dir": Path("models"),
    "logs_dir": Path("logs"),
    "exports_dir": Path("exports"),
}

#: 模型权重文件扩展名；用于把权重与同目录下的说明文档区分开。
MODEL_WEIGHT_SUFFIXES: tuple[str, ...] = (".pt", ".pth", ".safetensors", ".bin", ".onnx", ".ckpt")


def iter_model_weight_files(directory: Path) -> tuple[Path, ...]:
    """返回目录下（递归）的模型权重文件，忽略隐藏文件与 README 等说明文档。"""
    if not directory.is_dir():
        return ()
    return tuple(
        path
        for path in directory.rglob("*")
        if path.is_file()
        and not path.name.startswith(".")
        and path.suffix.lower() in MODEL_WEIGHT_SUFFIXES
    )


def resolve_path(value: str | Path, *, base: Path | None = None) -> Path:
    """把配置值转换为绝对路径。

    - 支持 ``~`` 展开；
    - 相对路径相对 ``base``（默认项目根目录）解析；
    - 不要求路径已经存在。
    """
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = (base or PROJECT_ROOT) / candidate
    return candidate.resolve()


def is_within(child: Path, parent: Path) -> bool:
    """判断 ``child`` 是否位于 ``parent`` 目录内（包含自身）。"""
    child_resolved = child.resolve()
    parent_resolved = parent.resolve()
    return child_resolved == parent_resolved or child_resolved.is_relative_to(parent_resolved)


@dataclass(frozen=True, slots=True)
class ProjectPaths:
    """项目运行时目录集合。

    实例创建后路径不再变化；目录的实际创建由 :meth:`ensure_directories` 完成。
    """

    project_root: Path
    data_dir: Path
    database_file: Path
    images_dir: Path
    features_dir: Path
    models_dir: Path
    logs_dir: Path
    exports_dir: Path

    @classmethod
    def from_mapping(
        cls,
        paths: Mapping[str, Any],
        *,
        project_root: Path | None = None,
    ) -> ProjectPaths:
        """根据配置字典构建路径集合。

        缺失的子路径会回退到 ``data_dir`` 下的默认位置。
        """
        root = resolve_path(project_root) if project_root is not None else PROJECT_ROOT
        data_dir = resolve_path(str(paths.get("data_dir") or "data"), base=root)

        def child(key: str) -> Path:
            raw_value = paths.get(key)
            if raw_value:
                return resolve_path(str(raw_value), base=root)
            return (data_dir / DEFAULT_DATA_SUBDIRECTORIES[key]).resolve()

        return cls(
            project_root=root,
            data_dir=data_dir,
            database_file=child("database_file"),
            images_dir=child("images_dir"),
            features_dir=child("features_dir"),
            models_dir=child("models_dir"),
            logs_dir=child("logs_dir"),
            exports_dir=child("exports_dir"),
        )

    def all_directories(self) -> tuple[Path, ...]:
        """返回需要创建的目录（去重且保持顺序）。"""
        candidates = (
            self.data_dir,
            self.images_dir,
            self.features_dir,
            self.models_dir,
            self.logs_dir,
            self.exports_dir,
            self.database_file.parent,
        )
        return tuple(dict.fromkeys(candidates))

    def ensure_directories(self) -> None:
        """创建全部运行时目录；失败时抛出 :class:`StorageError`。"""
        for directory in self.all_directories():
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except OSError as exc:  # pragma: no cover - 依赖文件系统状态
                raise StorageError(
                    f"无法创建目录：{directory}",
                    details={"error": str(exc)},
                ) from exc

    def as_dict(self) -> dict[str, str]:
        """以字符串形式导出路径，便于日志或诊断输出。"""
        return {item.name: str(getattr(self, item.name)) for item in fields(self)}


__all__ = [
    "DEFAULT_DATA_SUBDIRECTORIES",
    "DEFAULT_WORKSPACE_CLIP_WEIGHTS",
    "MODEL_WEIGHT_SUFFIXES",
    "PROJECT_ROOT",
    "ProjectPaths",
    "is_within",
    "iter_model_weight_files",
    "resolve_path",
]
