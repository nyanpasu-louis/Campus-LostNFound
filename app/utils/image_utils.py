"""图片相关工具。

本模块的纯函数（扩展名、大小、MIME）不依赖 Pillow；只有缩略图等操作才在
函数内部延迟导入 Pillow，保证项目基础包在未安装可选依赖时仍可导入。
"""

from __future__ import annotations

import mimetypes
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.exceptions import FileStorageError

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from PIL.Image import Image as PILImage

DEFAULT_ALLOWED_EXTENSIONS: tuple[str, ...] = ("jpg", "jpeg", "png", "webp", "bmp")


def normalize_extension(value: str) -> str:
    """把扩展名归一化为小写、不带点。
    """
    text = value.strip().lower()
    return text[1:] if text.startswith(".") else text


def is_supported_image(
    filename: str | Path,
    allowed_extensions: Sequence[str] | None = None,
) -> bool:
    """根据扩展名判断是否为允许的图片文件。"""
    allowed = {
        normalize_extension(item)
        for item in (allowed_extensions or DEFAULT_ALLOWED_EXTENSIONS)
    }
    return normalize_extension(Path(filename).suffix) in allowed


def guess_mime_type(path: str | Path) -> str | None:
    """根据文件名推断 MIME 类型。"""
    mime_type, _ = mimetypes.guess_type(str(path))
    return mime_type


def human_readable_size(num_bytes: int) -> str:
    """把字节数转换为易读字符串。"""
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"


def load_image_thumbnail(
    path: str | Path,
    *,
    max_size: tuple[int, int] = (512, 512),
) -> PILImage:
    """加载图片并生成缩略图（延迟导入 Pillow）。

    TODO(成员1)：实现 EXIF 方向纠正、透明通道处理与异常图片的健壮回退。
    """
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - 依赖安装状态
        raise FileStorageError("未安装 Pillow，无法处理图片") from exc

    source = Path(path)
    try:
        with Image.open(source) as image:
            image.load()
            thumbnail = image.copy()
            thumbnail.thumbnail(max_size)
            return thumbnail
    except (OSError, ValueError) as exc:
        raise FileStorageError(f"无法读取图片：{source}") from exc


__all__ = [
    "DEFAULT_ALLOWED_EXTENSIONS",
    "guess_mime_type",
    "human_readable_size",
    "is_supported_image",
    "load_image_thumbnail",
    "normalize_extension",
]
