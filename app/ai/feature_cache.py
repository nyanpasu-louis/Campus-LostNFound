"""特征缓存。

缓存键由“图片内容哈希 + 模型名称”组成，避免图片被替换后仍命中旧特征。
缓存文件保存在配置指定的 ``features_dir`` 中，不写入源码目录。
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from app.core.exceptions import StorageError

_CHUNK_SIZE = 1024 * 1024


def compute_file_digest(path: str | Path, *, chunk_size: int = _CHUNK_SIZE) -> str:
    """计算文件内容的 SHA-256 摘要。"""
    digest = hashlib.sha256()
    source = Path(path)
    try:
        with source.open("rb") as handle:
            while chunk := handle.read(chunk_size):
                digest.update(chunk)
    except OSError as exc:
        raise StorageError(f"无法读取文件以计算摘要：{source}") from exc
    return digest.hexdigest()


def build_cache_key(*, content_hash: str, model_name: str, model_revision: str = "") -> str:
    """由图片内容、模型名称及权重版本生成稳定缓存键。"""
    if not content_hash.strip() or not model_name.strip():
        raise ValueError("生成缓存键需要 content_hash 与 model_name")
    payload = (f"{model_name.strip()}::{model_revision.strip()}::{content_hash.strip()}").encode()
    return hashlib.sha256(payload).hexdigest()


class FeatureCache:
    """按图片内容与模型版本保存归一化特征向量。"""

    def __init__(
        self,
        features_dir: str | Path,
        *,
        model_name: str,
        model_revision: str = "",
    ) -> None:
        self._features_dir = Path(features_dir)
        self._model_name = model_name
        self._model_revision = model_revision

    @property
    def features_dir(self) -> Path:
        return self._features_dir

    def ensure_layout(self) -> None:
        try:
            self._features_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"无法创建特征缓存目录：{self._features_dir}") from exc

    def key_for_image(
        self,
        image_path: str | Path,
        *,
        model_revision: str | None = None,
    ) -> str:
        """根据图片内容计算缓存键。"""
        return build_cache_key(
            content_hash=compute_file_digest(image_path),
            model_name=self._model_name,
            model_revision=(self._model_revision if model_revision is None else model_revision),
        )

    def cache_path(self, cache_key: str) -> Path:
        """返回缓存文件路径（按前两位分桶，避免单目录文件过多）。"""
        if not cache_key or not cache_key.isalnum():
            raise ValueError("非法的缓存键")
        return self._features_dir / cache_key[:2] / f"{cache_key}.feature"

    def get(self, cache_key: str) -> tuple[float, ...] | None:
        """读取 `.npy` 缓存；损坏或不合法的条目作为缓存未命中处理。"""
        path = self.cache_path(cache_key)
        if not path.is_file():
            return None
        try:
            import numpy as np

            vector = np.load(path, allow_pickle=False)
            if vector.ndim != 1 or vector.size == 0 or not np.isfinite(vector).all():
                path.unlink(missing_ok=True)
                return None
            return tuple(float(value) for value in vector.tolist())
        except (OSError, ValueError) as exc:
            try:
                path.unlink(missing_ok=True)
            except OSError as unlink_exc:
                raise StorageError(f"无法清理损坏的特征缓存：{path}") from unlink_exc
            if isinstance(exc, OSError) and path.exists():
                raise StorageError(f"无法读取特征缓存：{path}") from exc
            return None
        except ImportError as exc:  # pragma: no cover - 依赖安装状态
            raise StorageError("未安装 NumPy，无法读取特征缓存") from exc

    def put(self, cache_key: str, vector: tuple[float, ...]) -> Path:
        """原子写入一条特征缓存并返回路径。"""
        path = self.cache_path(cache_key)
        try:
            import numpy as np

            values = np.asarray(vector, dtype=np.float32)
            if values.ndim != 1 or values.size == 0 or not np.isfinite(values).all():
                raise ValueError("缓存特征必须是有限的一维非空向量")
            path.parent.mkdir(parents=True, exist_ok=True)
            file_descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{path.stem}.", suffix=".tmp", dir=path.parent
            )
            os.close(file_descriptor)
            temporary_path = Path(temporary_name)
            try:
                with temporary_path.open("wb") as destination:
                    np.save(destination, values, allow_pickle=False)
                temporary_path.replace(path)
            finally:
                temporary_path.unlink(missing_ok=True)
        except ImportError as exc:  # pragma: no cover - 依赖安装状态
            raise StorageError("未安装 NumPy，无法写入特征缓存") from exc
        except OSError as exc:
            raise StorageError(f"无法写入特征缓存：{path}") from exc
        return path

    def invalidate(self, cache_key: str) -> None:
        """删除单个缓存条目。"""
        path = self.cache_path(cache_key)
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"无法删除特征缓存：{path}") from exc


__all__ = ["FeatureCache", "build_cache_key", "compute_file_digest"]
