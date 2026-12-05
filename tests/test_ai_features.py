"""本地 AI 图像处理、特征缓存及提取器测试。"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from app.ai.feature_cache import FeatureCache, build_cache_key
from app.ai.feature_extractor import ImageFeatureExtractor, TextFeatureExtractor
from app.ai.image_processor import ImageProcessor
from app.core.exceptions import FeatureExtractionError
from PIL import Image


class FakeModelManager:
    """不加载真实模型的特征提取替身。"""

    def __init__(self) -> None:
        self.is_loaded = False
        self.model_revision = "test-checkpoint-v1"
        self.embedding_dimension = 3
        self.image_encode_calls = 0
        self.text_encode_calls = 0

    def load(self) -> None:
        self.is_loaded = True

    def encode_images(self, images: Sequence[Image.Image]) -> list[tuple[float, ...]]:
        self.image_encode_calls += 1
        vectors = []
        for image in images:
            red, _green, blue = image.getpixel((0, 0))
            vectors.append((1.0, 0.0, 0.0) if red > blue else (0.0, 1.0, 0.0))
        return vectors

    def encode_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        self.text_encode_calls += 1
        return [(0.0, 0.0, 1.0) for _text in texts]


def _write_image(path: Path, color: tuple[int, int, int]) -> Path:
    Image.new("RGB", (20, 12), color).save(path)
    return path


def test_cache_round_trip_and_model_revision_isolation(tmp_path: Path) -> None:
    cache = FeatureCache(tmp_path / "features", model_name="RN50")
    first_key = build_cache_key(
        content_hash="image-digest",
        model_name="RN50",
        model_revision="weights-a",
    )
    second_key = build_cache_key(
        content_hash="image-digest",
        model_name="RN50",
        model_revision="weights-b",
    )

    assert first_key != second_key
    path = cache.put(first_key, (1.0, 0.0, 0.0))
    assert cache.get(first_key) == (1.0, 0.0, 0.0)
    cache.invalidate(first_key)
    assert not path.exists()
    assert cache.get(first_key) is None


def test_cache_discards_corrupt_entry(tmp_path: Path) -> None:
    cache = FeatureCache(tmp_path / "features", model_name="RN50")
    key = "a" * 64
    path = cache.cache_path(key)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a numpy feature")

    assert cache.get(key) is None
    assert not path.exists()


def test_image_processor_corrects_exif_and_transparency(tmp_path: Path) -> None:
    oriented_path = tmp_path / "oriented.jpg"
    oriented = Image.new("RGB", (20, 12), "red")
    exif = Image.Exif()
    exif[274] = 6
    oriented.save(oriented_path, exif=exif)

    transparent_path = tmp_path / "transparent.png"
    Image.new("RGBA", (8, 8), (255, 0, 0, 0)).save(transparent_path)

    processor = ImageProcessor()
    oriented_result = processor.load(oriented_path)
    transparent_result = processor.load(transparent_path)

    assert (oriented_result.width, oriented_result.height) == (12, 20)
    assert oriented_result.mode == "RGB"
    assert transparent_result.image.getpixel((0, 0)) == (255, 255, 255)
    assert processor.prepare_for_model(transparent_result).size == (224, 224)


def test_image_extractor_batches_preserves_order_and_uses_cache(tmp_path: Path) -> None:
    red_path = _write_image(tmp_path / "red.png", (255, 0, 0))
    blue_path = _write_image(tmp_path / "blue.png", (0, 0, 255))
    manager = FakeModelManager()
    extractor = ImageFeatureExtractor(
        manager,
        ImageProcessor(),
        FeatureCache(tmp_path / "features", model_name="RN50"),
    )

    first = extractor.extract_images([red_path, blue_path])
    second = extractor.extract_images([red_path, blue_path])

    assert first == [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
    assert second == first
    assert manager.is_loaded
    assert manager.image_encode_calls == 1
    assert extractor.dimension == 3


def test_text_extractor_rejects_blank_text(tmp_path: Path) -> None:
    extractor = TextFeatureExtractor(FakeModelManager())

    with pytest.raises(FeatureExtractionError, match="不能为空"):
        extractor.extract_texts(["  "])

    assert extractor.extract_texts(["蓝色保温杯"]) == [(0.0, 0.0, 1.0)]


def test_text_extractor_caches_unique_texts_in_memory() -> None:
    manager = FakeModelManager()
    extractor = TextFeatureExtractor(manager)

    first = extractor.extract_texts(["蓝色保温杯", "黑色鼠标", "蓝色保温杯"])
    second = extractor.extract_texts(["黑色鼠标"])

    assert first == [(0.0, 0.0, 1.0)] * 3
    assert second == [(0.0, 0.0, 1.0)]
    assert manager.text_encode_calls == 1
