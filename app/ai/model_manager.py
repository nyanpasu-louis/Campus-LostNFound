"""Chinese-CLIP（RN50）本地模型管理。

本模块只负责模型生命周期与推理入口，不负责图片下载、数据库读写或业务排序。
模型权重缺失时必须抛出 :class:`ModelNotAvailableError`，由上层决定是否降级。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from app.core.exceptions import ModelNotAvailableError
from app.core.paths import iter_model_weight_files, resolve_path

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import AIConfig
    from app.core.paths import ProjectPaths


class ModelBackend(Protocol):
    """模型后端协议。

    成员1 可实现具体的 Chinese-CLIP 后端；其他模块只依赖该协议，便于测试替换。
    """

    @property
    def is_loaded(self) -> bool: ...

    def load(self, model_dir: Path, *, device: str) -> None: ...

    def unload(self) -> None: ...

    def encode_images(
        self,
        image_paths: Sequence[Path],
        *,
        batch_size: int,
    ) -> list[tuple[float, ...]]: ...

    def encode_texts(
        self,
        texts: Sequence[str],
        *,
        batch_size: int,
    ) -> list[tuple[float, ...]]: ...


class ChineseClipModelManager:
    """Chinese-CLIP 模型管理器骨架。"""

    def __init__(self, config: AIConfig, paths: ProjectPaths) -> None:
        self._config = config
        self._paths = paths
        self._backend: ModelBackend | None = None

    @property
    def model_name(self) -> str:
        return self._config.model_name

    @property
    def is_loaded(self) -> bool:
        return self._backend is not None and self._backend.is_loaded

    @property
    def model_dir(self) -> Path:
        return resolve_path(self._config.model_dir, base=self._paths.project_root)

    def is_available_on_disk(self) -> bool:
        """检查本地是否已放置模型权重（不加载、不联网）。"""
        return bool(iter_model_weight_files(self.model_dir))

    def load(self) -> None:
        """加载模型。

        TODO(成员1)：按 ``ai.device`` 选择 cpu / cuda / mps，处理加载失败的
        清晰错误信息，并保证重复调用幂等。
        """
        raise NotImplementedError("TODO(成员1)：实现 Chinese-CLIP 模型加载")

    def unload(self) -> None:
        """释放模型占用的内存/显存。TODO(成员1)。"""
        raise NotImplementedError("TODO(成员1)：实现模型卸载")

    def encode_images(self, image_paths: Sequence[Path]) -> list[tuple[float, ...]]:
        """把图片编码为特征向量。"""
        self._ensure_loaded()
        raise NotImplementedError("TODO(成员1)：实现图片特征编码")

    def encode_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        """把中文文本编码为特征向量。"""
        self._ensure_loaded()
        raise NotImplementedError("TODO(成员1)：实现中文文本特征编码")

    def _ensure_loaded(self) -> ModelBackend:
        if not self.is_loaded:
            raise ModelNotAvailableError(
                "本地模型尚未加载，请先调用 load() 或检查模型权重是否已下载"
            )
        assert self._backend is not None  # noqa: S101 - 仅供类型收窄
        return self._backend


__all__ = ["ChineseClipModelManager", "ModelBackend"]
