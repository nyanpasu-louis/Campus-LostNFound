"""图片文件管理。

图片文件存放在配置指定的 ``images_dir`` 中，数据库只保存相对路径。
所有路径操作都通过 ``pathlib`` 完成，并阻止 ``..`` 越权访问。
"""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from app.core.exceptions import FileStorageError
from app.core.paths import is_within
from app.utils.image_utils import DEFAULT_ALLOWED_EXTENSIONS, normalize_extension
from app.utils.time_utils import utc_now


class ImageStorage:
    """本地图片存储服务。"""

    def __init__(
        self,
        images_dir: str | Path,
        *,
        allowed_formats: Sequence[str] | None = None,
        max_size_mb: float = 10.0,
    ) -> None:
        self._images_dir = Path(images_dir)
        self._allowed_formats = tuple(
            normalize_extension(item)
            for item in (allowed_formats or DEFAULT_ALLOWED_EXTENSIONS)
        )
        self._max_size_bytes = int(max_size_mb * 1024 * 1024)

    @property
    def images_dir(self) -> Path:
        return self._images_dir

    @property
    def allowed_formats(self) -> tuple[str, ...]:
        return self._allowed_formats

    def ensure_layout(self) -> None:
        """创建图片根目录。"""
        try:
            self._images_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise FileStorageError(f"无法创建图片目录：{self._images_dir}") from exc

    def validate_source(self, source: str | Path) -> Path:
        """校验待保存图片的存在性、格式与大小，返回绝对路径。"""
        path = Path(source).expanduser()
        if not path.exists() or not path.is_file():
            raise FileStorageError(f"图片文件不存在：{path}")
        extension = normalize_extension(path.suffix)
        if extension not in self._allowed_formats:
            allowed = ", ".join(self._allowed_formats)
            raise FileStorageError(
                f"不支持的图片格式：{extension or '(无扩展名)'}；允许：{allowed}"
            )
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise FileStorageError(f"无法读取图片信息：{path}") from exc
        if size <= 0:
            raise FileStorageError(f"图片文件为空：{path}")
        if size > self._max_size_bytes:
            limit_mb = self._max_size_bytes / (1024 * 1024)
            raise FileStorageError(f"图片超过大小限制（{limit_mb:.1f} MB）：{path}")
        return path.resolve()

    def next_relative_path(
        self,
        *,
        owner_id: int,
        suffix: str,
        now: datetime | None = None,
    ) -> Path:
        """生成 ``YYYY/MM/u{owner}_{时间戳}_{随机}.扩展名`` 形式的相对路径。"""
        if owner_id <= 0:
            raise FileStorageError("owner_id 必须为正整数")
        extension = normalize_extension(suffix)
        if extension not in self._allowed_formats:
            raise FileStorageError(f"不支持的图片格式：{suffix!r}")
        moment = now or utc_now()
        stamp = moment.strftime("%Y%m%dT%H%M%S")
        token = uuid4().hex[:8]
        return (
            Path(moment.strftime("%Y"))
            / moment.strftime("%m")
            / f"u{owner_id}_{stamp}_{token}.{extension}"
        )

    def absolute_path(self, relative_path: str | Path) -> Path:
        """把数据库中的相对路径转换为绝对路径，并阻止目录穿越。"""
        base = self._images_dir.expanduser().resolve()
        candidate = (base / relative_path).resolve()
        if candidate == base or not is_within(candidate, base):
            raise FileStorageError("非法的图片路径")
        return candidate

    def save_image(self, source: str | Path, *, owner_id: int) -> Path:
        """校验并保存图片，返回数据库使用的相对路径。

        流程：存在性/格式/大小校验 → 生成 ``YYYY/MM/u{owner}_...`` 相对路径 →
        复制文件。调用方负责把返回的相对路径写入业务记录。
        """
        resolved_source = self.validate_source(source)
        relative_path = self.next_relative_path(owner_id=owner_id, suffix=resolved_source.suffix)
        target = self.absolute_path(relative_path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(resolved_source, target)
        except OSError as exc:
            raise FileStorageError(f"保存图片失败：{target}") from exc
        return relative_path

    def delete_image(self, relative_path: str | Path) -> None:
        """删除图片文件；文件不存在时视为已删除。

        注意：调用方必须先确认没有业务记录引用该图片，并在服务层写入操作日志。
        """
        target = self.absolute_path(relative_path)
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise FileStorageError(f"删除图片失败：{target}") from exc


__all__ = ["ImageStorage"]
