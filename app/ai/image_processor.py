"""图片预处理。

负责格式与大小校验、EXIF 方向纠正、尺寸缩放和模型输入准备。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.exceptions import FeatureExtractionError
from app.utils.image_utils import human_readable_size, is_supported_image, normalize_extension

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from PIL.Image import Image as PILImage


@dataclass(frozen=True, slots=True)
class ProcessedImage:
    """方向校正并转成 RGB 的图片及来源元信息。"""

    source_path: Path
    width: int
    height: int
    mode: str
    image: PILImage = field(repr=False, compare=False)


class ImageProcessor:
    """校验拾得照片和失主照片，并转换为模型可处理的图像。"""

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
        """加载图片，纠正 EXIF 方向并统一为 RGB。"""
        path = self.validate(source)
        try:
            from PIL import Image, ImageOps
        except ImportError as exc:  # pragma: no cover - 依赖安装状态
            raise FeatureExtractionError("未安装 Pillow，无法处理图片") from exc

        try:
            with Image.open(path) as source_image:
                source_image.load()
                oriented = ImageOps.exif_transpose(source_image)
                has_alpha = "A" in oriented.getbands() or (
                    oriented.mode == "P" and "transparency" in oriented.info
                )
                if has_alpha:
                    rgba = oriented.convert("RGBA")
                    background = Image.new("RGBA", rgba.size, "white")
                    background.alpha_composite(rgba)
                    rgb_image = background.convert("RGB")
                else:
                    rgb_image = oriented.convert("RGB")
                rgb_image.load()
        except (Image.DecompressionBombError, OSError, ValueError) as exc:
            raise FeatureExtractionError(f"图片损坏或无法解码：{path}") from exc

        width, height = rgb_image.size
        return ProcessedImage(
            source_path=path,
            width=width,
            height=height,
            mode=rgb_image.mode,
            image=rgb_image,
        )

    def prepare_for_model(
        self,
        image: ProcessedImage,
        *,
        image_size: tuple[int, int] = (224, 224),
    ) -> PILImage:
        """把图片缩放到 RN50 输入分辨率；张量归一化交给官方 transform。"""
        try:
            from PIL import Image
        except ImportError as exc:  # pragma: no cover - 依赖安装状态
            raise FeatureExtractionError("未安装 Pillow，无法处理图片") from exc

        if len(image_size) != 2 or any(size < 1 for size in image_size):
            raise ValueError("image_size 必须是两个正整数")
        try:
            source_image = image.image.copy()
            if source_image.size != image_size:
                source_image = source_image.resize(
                    image_size,
                    resample=Image.Resampling.BICUBIC,
                )
            return source_image.convert("RGB")
        except (OSError, ValueError) as exc:
            raise FeatureExtractionError(f"图片预处理失败：{image.source_path}") from exc


__all__ = ["ImageProcessor", "ProcessedImage"]
