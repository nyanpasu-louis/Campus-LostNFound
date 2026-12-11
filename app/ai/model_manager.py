"""Chinese-CLIP（RN50）本地模型管理。

本模块只负责模型生命周期与推理入口，不负责图片下载、数据库读写或业务排序。
模型权重缺失时必须抛出 :class:`ModelNotAvailableError`，由上层决定是否降级。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from app.ai.feature_cache import compute_file_digest
from app.core.exceptions import FeatureExtractionError, ModelNotAvailableError
from app.core.paths import iter_model_weight_files, resolve_path

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from PIL.Image import Image as PILImage

    from app.core.config import AIConfig
    from app.core.paths import ProjectPaths


class ModelBackend(Protocol):
    """模型后端协议。

    成员1 可实现具体的 Chinese-CLIP 后端；其他模块只依赖该协议，便于测试替换。
    """

    @property
    def is_loaded(self) -> bool: ...

    def load(self, checkpoint_path: Path, *, device: str) -> None: ...

    def unload(self) -> None: ...

    def encode_images(
        self,
        images: Sequence[PILImage],
        *,
        batch_size: int,
    ) -> list[tuple[float, ...]]: ...

    def encode_texts(
        self,
        texts: Sequence[str],
        *,
        batch_size: int,
    ) -> list[tuple[float, ...]]: ...


class _ChineseClipBackend:
    """对官方 Chinese-CLIP API 的轻量适配。"""

    def __init__(self) -> None:
        self._torch = None
        self._clip = None
        self._model = None
        self._preprocess = None
        self._device: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._preprocess is not None

    @property
    def dimension(self) -> int | None:
        if not self.is_loaded:
            return None
        projection = getattr(self._model, "text_projection", None)
        if projection is None:
            return None
        return int(projection.shape[-1])

    def load(self, checkpoint_path: Path, *, device: str) -> None:
        try:
            import cn_clip.clip as clip
            import torch

            model, preprocess = clip.load_from_name(
                str(checkpoint_path),
                device=device,
                vision_model_name="RN50",
                text_model_name="RBT3-chinese",
                input_resolution=224,
            )
            model.eval()
            if device == "cpu":
                model.float()
        except ImportError as exc:  # pragma: no cover - 依赖安装状态
            raise ModelNotAvailableError(
                "Chinese-CLIP 运行依赖缺失，请安装与 PyTorch 匹配的 torchvision 和 cn-clip"
            ) from exc
        except Exception as exc:
            raise ModelNotAvailableError(
                f"Chinese-CLIP RN50 加载失败：{exc}",
                details={"checkpoint": str(checkpoint_path), "device": device},
            ) from exc

        self._torch = torch
        self._clip = clip
        self._model = model
        self._preprocess = preprocess
        self._device = device

    def unload(self) -> None:
        torch = self._torch
        device = self._device
        self._model = None
        self._preprocess = None
        self._device = None
        if torch is not None and device == "cuda" and torch.cuda.is_available():
            torch.cuda.empty_cache()

    def encode_images(
        self,
        images: Sequence[PILImage],
        *,
        batch_size: int,
    ) -> list[tuple[float, ...]]:
        if not images:
            return []
        torch, model, preprocess, device = self._ensure_loaded()
        if batch_size < 1:
            raise ValueError("batch_size 必须大于 0")

        vectors: list[tuple[float, ...]] = []
        for start in range(0, len(images), batch_size):
            image_batch = torch.stack(
                [preprocess(image) for image in images[start : start + batch_size]]
            ).to(device)
            try:
                with torch.inference_mode():
                    features = model.encode_image(image_batch).float()
                    features = torch.nn.functional.normalize(features, p=2, dim=-1)
            except Exception as exc:
                raise FeatureExtractionError(f"Chinese-CLIP 图片特征提取失败：{exc}") from exc
            vectors.extend(tuple(float(value) for value in row) for row in features.cpu().tolist())
        return vectors

    def encode_texts(
        self,
        texts: Sequence[str],
        *,
        batch_size: int,
    ) -> list[tuple[float, ...]]:
        if not texts:
            return []
        torch, model, clip, device = self._ensure_loaded(include_clip=True)
        if batch_size < 1:
            raise ValueError("batch_size 必须大于 0")

        vectors: list[tuple[float, ...]] = []
        for start in range(0, len(texts), batch_size):
            text_batch = texts[start : start + batch_size]
            tokens = clip.tokenize(list(text_batch)).to(device)
            try:
                with torch.inference_mode():
                    features = model.encode_text(tokens).float()
                    features = torch.nn.functional.normalize(features, p=2, dim=-1)
            except Exception as exc:
                raise FeatureExtractionError(f"Chinese-CLIP 中文特征提取失败：{exc}") from exc
            vectors.extend(tuple(float(value) for value in row) for row in features.cpu().tolist())
        return vectors

    def _ensure_loaded(
        self,
        *,
        include_clip: bool = False,
    ) -> tuple[Any, Any, Any, str | None]:
        if not self.is_loaded or self._torch is None or self._model is None:
            raise ModelNotAvailableError("Chinese-CLIP 尚未加载")
        if include_clip and self._clip is None:
            raise ModelNotAvailableError("Chinese-CLIP tokenizer 尚未加载")
        if include_clip:
            return self._torch, self._model, self._clip, self._device
        return self._torch, self._model, self._preprocess, self._device


class ChineseClipModelManager:
    """管理本地 Chinese-CLIP RN50 生命周期和图文向量编码。"""

    def __init__(self, config: AIConfig, paths: ProjectPaths) -> None:
        self._config = config
        self._paths = paths
        self._backend: ModelBackend | None = None
        self._model_revision: str | None = None
        self._device: str | None = None

    @property
    def model_name(self) -> str:
        return self._config.model_name

    @property
    def is_loaded(self) -> bool:
        return self._backend is not None and self._backend.is_loaded

    @property
    def model_dir(self) -> Path:
        return resolve_path(self._config.model_dir, base=self._paths.project_root)

    @property
    def model_revision(self) -> str | None:
        """当前权重的 SHA-256；可用于避免读取旧版本的特征缓存。"""
        return self._model_revision

    @property
    def embedding_dimension(self) -> int | None:
        backend = self._backend
        return getattr(backend, "dimension", None) if backend is not None else None

    @property
    def device(self) -> str | None:
        return self._device

    def is_available_on_disk(self) -> bool:
        """检查本地是否已放置模型权重（不加载、不联网）。"""
        try:
            _find_checkpoint(self.model_dir, self.model_name)
        except ModelNotAvailableError:
            return False
        return True

    def load(self) -> None:
        """从配置目录加载权重；重复调用不会重复初始化模型。"""
        if self.is_loaded:
            return
        if self.model_name != "RN50":
            raise ModelNotAvailableError(
                f"当前实现只支持 Chinese-CLIP RN50，配置值为：{self.model_name}"
            )
        checkpoint_path = _find_checkpoint(self.model_dir, self.model_name)
        model_revision = compute_file_digest(checkpoint_path)
        device = _resolve_device(self._config.device)
        backend = self._backend or _ChineseClipBackend()
        backend.load(checkpoint_path, device=device)
        self._backend = backend
        self._model_revision = model_revision
        self._device = device

    def unload(self) -> None:
        """释放模型引用并清理 CUDA 缓存。"""
        if self._backend is not None:
            self._backend.unload()
        self._model_revision = None
        self._device = None

    def encode_images(self, images: Sequence[PILImage]) -> list[tuple[float, ...]]:
        """把预处理后的图片编码为 L2 归一化特征向量。"""
        if not images:
            return []
        backend = self._ensure_loaded()
        return backend.encode_images(images, batch_size=self._config.batch_size)

    def encode_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        """把中文文本编码为 L2 归一化特征向量。"""
        if not texts:
            return []
        backend = self._ensure_loaded()
        return backend.encode_texts(texts, batch_size=self._config.batch_size)

    def _ensure_loaded(self) -> ModelBackend:
        if not self.is_loaded:
            raise ModelNotAvailableError(
                "本地模型尚未加载，请先调用 load() 或检查模型权重是否已下载"
            )
        assert self._backend is not None  # noqa: S101 - 仅供类型收窄
        return self._backend


def _find_checkpoint(model_dir: Path, model_name: str) -> Path:
    checkpoints = tuple(
        path for path in iter_model_weight_files(model_dir) if path.suffix.lower() == ".pt"
    )
    preferred_name = "clip_cn_rn50.pt" if model_name == "RN50" else None
    preferred = next((path for path in checkpoints if path.name == preferred_name), None)
    if preferred is not None:
        return preferred
    if len(checkpoints) == 1:
        return checkpoints[0]
    if not checkpoints:
        raise ModelNotAvailableError(
            f"模型目录中没有 .pt 权重：{model_dir}",
            details={"model_dir": str(model_dir), "model_name": model_name},
        )
    raise ModelNotAvailableError(
        f"模型目录中有多个 .pt 权重且无法确定 RN50 文件：{model_dir}",
        details={"checkpoints": [str(path) for path in checkpoints]},
    )


def _resolve_device(requested: str) -> str:
    try:
        import torch
    except ImportError as exc:  # pragma: no cover - 依赖安装状态
        raise ModelNotAvailableError("未安装 PyTorch，无法加载本地模型") from exc

    if requested == "auto":
        if torch.cuda.is_available():
            return "cuda"
        mps = getattr(getattr(torch.backends, "mps", None), "is_available", None)
        if callable(mps) and mps():
            return "mps"
        return "cpu"
    if requested == "cuda" and not torch.cuda.is_available():
        raise ModelNotAvailableError("配置指定 CUDA，但当前没有可用 CUDA 设备")
    if requested == "mps":
        mps = getattr(getattr(torch.backends, "mps", None), "is_available", None)
        if not callable(mps) or not mps():
            raise ModelNotAvailableError("配置指定 MPS，但当前没有可用 MPS 设备")
    return requested


__all__ = ["ChineseClipModelManager", "ModelBackend"]
