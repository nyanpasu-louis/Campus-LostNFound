"""图文特征提取。

特征提取器只依赖模型管理器和（可选的）特征缓存，不直接读写业务数据库。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from app.core.exceptions import FeatureExtractionError, StorageError
from app.core.logger import get_logger

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.ai.feature_cache import FeatureCache
    from app.ai.image_processor import ImageProcessor
    from app.ai.model_manager import ChineseClipModelManager

logger = get_logger(__name__)


class FeatureExtractor(Protocol):
    """特征提取器协议，便于测试时替换为轻量实现。"""

    @property
    def dimension(self) -> int | None:
        """特征维度；未知时返回 ``None``。"""
        ...

    def extract_images(self, image_paths: Sequence[Path]) -> list[tuple[float, ...]]: ...

    def extract_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]: ...


class ImageFeatureExtractor:
    """调用 Chinese-CLIP 提取图片向量，并复用本地特征缓存。"""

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
        return self._model_manager.embedding_dimension

    def extract(self, image_paths: Sequence[Path]) -> list[tuple[float, ...]]:
        """批量提取图片向量，使用内容与权重版本缓存并保持输入顺序。"""
        if not image_paths:
            return []

        validated_paths = [self._image_processor.validate(path) for path in image_paths]
        if not self._model_manager.is_loaded:
            self._model_manager.load()

        dimension = self.dimension
        results: list[tuple[float, ...] | None] = [None] * len(validated_paths)
        cache_keys: list[str | None] = [None] * len(validated_paths)
        missing_indexes: list[int] = []

        for index, path in enumerate(validated_paths):
            if self._cache is not None:
                cache_key = self._cache.key_for_image(
                    path,
                    model_revision=self._model_manager.model_revision or "",
                )
                cache_keys[index] = cache_key
                try:
                    cached = self._cache.get(cache_key)
                except StorageError as exc:
                    logger.warning("图片特征缓存读取失败，改为重新提取：%s", exc)
                    cached = None
                if cached is not None and _valid_vector(cached, dimension):
                    results[index] = cached
                    continue
                if cached is not None:
                    logger.warning("图片特征缓存维度或数值异常，将重新提取：%s", path)
                    try:
                        self._cache.invalidate(cache_key)
                    except StorageError as exc:
                        logger.warning("无法删除异常特征缓存：%s", exc)
            missing_indexes.append(index)

        if missing_indexes:
            processed_images = [
                self._image_processor.load(validated_paths[index]) for index in missing_indexes
            ]
            model_images = [
                self._image_processor.prepare_for_model(image) for image in processed_images
            ]
            extracted = self._model_manager.encode_images(model_images)
            if len(extracted) != len(missing_indexes):
                raise FeatureExtractionError("模型返回的图片向量数量与输入数量不一致")
            for index, vector in zip(missing_indexes, extracted, strict=True):
                if not _valid_vector(vector, dimension):
                    raise FeatureExtractionError(
                        f"模型返回了无效图片向量：{validated_paths[index]}"
                    )
                results[index] = vector
                cache_key = cache_keys[index]
                if self._cache is not None and cache_key is not None:
                    try:
                        self._cache.put(cache_key, vector)
                    except StorageError as exc:
                        logger.warning("图片特征缓存写入失败，结果仍可使用：%s", exc)

        if any(vector is None for vector in results):
            raise FeatureExtractionError("图片特征提取未能生成全部结果")
        return [vector for vector in results if vector is not None]

    def extract_images(self, image_paths: Sequence[Path]) -> list[tuple[float, ...]]:
        return self.extract(image_paths)


class TextFeatureExtractor:
    """调用 Chinese-CLIP 提取中文描述向量。"""

    def __init__(self, model_manager: ChineseClipModelManager) -> None:
        self._model_manager = model_manager
        self._cache: dict[tuple[str, str], tuple[float, ...]] = {}

    @property
    def dimension(self) -> int | None:
        return self._model_manager.embedding_dimension

    def extract(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        """批量提取中文文本特征；空白文本会被拒绝。"""
        if not texts:
            return []
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise FeatureExtractionError("检索文本不能为空")
        if not self._model_manager.is_loaded and not self._cache:
            self._model_manager.load()
        revision = self._model_manager.model_revision or "unknown"
        unique_texts = list(dict.fromkeys(texts))
        missing = [text for text in unique_texts if (revision, text) not in self._cache]
        if missing:
            if not self._model_manager.is_loaded:
                self._model_manager.load()
                revision = self._model_manager.model_revision or "unknown"
                missing = [text for text in unique_texts if (revision, text) not in self._cache]
            vectors = self._model_manager.encode_texts(missing)
            if len(vectors) != len(missing):
                raise FeatureExtractionError("模型返回的文字向量数量与输入数量不一致")
            dimension = self.dimension
            if any(not _valid_vector(vector, dimension) for vector in vectors):
                raise FeatureExtractionError("模型返回了无效文字向量")
            self._cache.update(
                ((revision, text), vector) for text, vector in zip(missing, vectors, strict=True)
            )
        return [self._cache[(revision, text)] for text in texts]

    def extract_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        return self.extract(texts)


__all__ = ["FeatureExtractor", "ImageFeatureExtractor", "TextFeatureExtractor"]


def _valid_vector(vector: Sequence[float], dimension: int | None) -> bool:
    if not vector or (dimension is not None and len(vector) != dimension):
        return False
    if not all(math.isfinite(value) for value in vector):
        return False
    norm = math.sqrt(sum(value * value for value in vector))
    return math.isclose(norm, 1.0, rel_tol=1e-3, abs_tol=1e-3)
