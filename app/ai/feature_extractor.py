"""图文特征提取。

特征提取器只依赖模型管理器和（可选的）特征缓存，不直接读写业务数据库。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.ai.feature_cache import FeatureCache
    from app.ai.image_processor import ImageProcessor
    from app.ai.model_manager import ChineseClipModelManager


class FeatureExtractor(Protocol):
    """特征提取器协议，便于测试时替换为轻量实现。"""

    @property
    def dimension(self) -> int | None:
        """特征维度；未知时返回 ``None``。"""
        ...

    def extract_images(self, image_paths: Sequence[Path]) -> list[tuple[float, ...]]:
        ...

    def extract_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        ...


class ImageFeatureExtractor:
    """图片特征提取器骨架。"""

    def __init__(
        self,
        model_manager: ChineseClipModelManager,
        image_processor: ImageProcessor,
        cache: FeatureCache | None = None,
    ) -> None:
        self._model_manager = model_manager
        self._image_processor = image_processor
        self._cache = cache

    @property
    def dimension(self) -> int | None:
        return None

    def extract(self, image_paths: Sequence[Path]) -> list[tuple[float, ...]]:
        """批量提取图片特征。

        TODO(成员1)：
        1. 逐张校验并预处理；
        2. 按批调用模型；
        3. 命中缓存时直接复用，未命中时写回缓存；
        4. 保证输出顺序与输入顺序一致。
        """
        raise NotImplementedError("TODO(成员1)：实现图片特征提取")

    def extract_images(self, image_paths: Sequence[Path]) -> list[tuple[float, ...]]:
        return self.extract(image_paths)


class TextFeatureExtractor:
    """中文文本特征提取器骨架。"""

    def __init__(self, model_manager: ChineseClipModelManager) -> None:
        self._model_manager = model_manager

    @property
    def dimension(self) -> int | None:
        return None

    def extract(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        """批量提取文本特征。

        TODO(成员1)：空文本与超长文本需要明确处理策略，结果顺序与输入一致。
        """
        raise NotImplementedError("TODO(成员1)：实现文本特征提取")

    def extract_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        return self.extract(texts)


__all__ = ["FeatureExtractor", "ImageFeatureExtractor", "TextFeatureExtractor"]
