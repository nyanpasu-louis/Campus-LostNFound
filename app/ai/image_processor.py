"""图片预处理。

负责格式校验、EXIF 方向纠正、尺寸缩放、张量转换等。当前阶段只保留接口。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.exceptions import FeatureExtractionError
from app.utils.image_utils import human_readable_size, is_supported_image, normalize_extension

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from PIL.Image import Image as PILImage


@dataclass(frozen=True, slots=True)
class ProcessedImage:
    """预处理后的图片元信息。"""

    source_path: Path
    width: int
    height: int
    mode: str


class ImageProcessor:
    """图片校验与预处理接口骨架。"""

    def __init__(
        self,
        *,
        allowed_formats: Sequence[str] = ("jpg", "jpeg", "png", "webp"),
        max_size_mb: float = 10.0,
    ) -> None:
        self._allowed_formats = tuple(normalize_extension(item) for item in allowed_formats)
        self._max_size_bytes = int(max_size_mb * 1024 * 1024)

    def validate(self, source: str | Path) -> Path:
        """校验图片存在性、扩展名与大小，返回绝对路径。"""
        path = Path(source).expanduser()
        if not path.is_file():
            raise FeatureExtractionError(f"图片不存在：{path}")
        if not is_supported_image(path, self._allowed_formats):
            raise FeatureExtractionError(f"不支持的图片格式：{path.suffix or '(无扩展名)'}")
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise FeatureExtractionError(f"无法读取图片信息：{path}") from exc
        if size > self._max_size_bytes:
            raise FeatureExtractionError(
                f"图片过大（{human_readable_size(size)}），上限为 "
                f"{human_readable_size(self._max_size_bytes)}"
            )
        return path.resolve()

    def load(self, source: str | Path) -> ProcessedImage:
        """加载图片并读取元信息。

        TODO(成员1)：使用 Pillow 延迟导入，处理损坏文件、EXIF 方向与透明通道。
        """
        self.validate(source)
        raise NotImplementedError("TODO(成员1)：实现图片加载与元信息读取")

    def prepare_for_model(
        self,
        image: ProcessedImage,
        *,
        image_size: tuple[int, int] = (224, 224),
    ) -> PILImage:
        """转换为模型输入尺寸的图片对象。

        TODO(成员1)：保持与所选 Chinese-CLIP 版本的预处理参数一致。
        """
        raise NotImplementedError("TODO(成员1)：实现模型输入预处理")


__all__ = ["ImageProcessor", "ProcessedImage"]
