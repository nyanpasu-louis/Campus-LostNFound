"""特征缓存。

缓存键由“图片内容哈希 + 模型名称”组成，避免图片被替换后仍命中旧特征。
缓存文件保存在配置指定的 ``features_dir`` 中，不写入源码目录。
"""

from __future__ import annotations

import hashlib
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


def build_cache_key(*, content_hash: str, model_name: str) -> str:
    """由内容哈希与模型名称生成稳定缓存键。"""
    if not content_hash.strip() or not model_name.strip():
        raise ValueError("生成缓存键需要 content_hash 与 model_name")
    payload = f"{model_name.strip()}::{content_hash.strip()}".encode()
    return hashlib.sha256(payload).hexdigest()


class FeatureCache:
    """特征缓存接口骨架。"""

    def __init__(self, features_dir: str | Path, *, model_name: str) -> None:
        self._features_dir = Path(features_dir)
        self._model_name = model_name

    @property
    def features_dir(self) -> Path:
        return self._features_dir

    def ensure_layout(self) -> None:
        try:
            self._features_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"无法创建特征缓存目录：{self._features_dir}") from exc

    def key_for_image(self, image_path: str | Path) -> str:
        """根据图片内容计算缓存键。"""
        return build_cache_key(
            content_hash=compute_file_digest(image_path),
            model_name=self._model_name,
        )

    def cache_path(self, cache_key: str) -> Path:
        """返回缓存文件路径（按前两位分桶，避免单目录文件过多）。"""
        if not cache_key or not cache_key.isalnum():
            raise ValueError("非法的缓存键")
        return self._features_dir / cache_key[:2] / f"{cache_key}.feature"

    def get(self, cache_key: str) -> tuple[float, ...] | None:
        """读取缓存特征。

        TODO(成员1)：实现特征序列化格式（建议 numpy ``.npy``）并校验模型版本。
        """
        raise NotImplementedError("TODO(成员1)：实现特征缓存读取")

    def put(self, cache_key: str, vector: tuple[float, ...]) -> Path:
        """写入缓存特征并返回路径。"""
        raise NotImplementedError("TODO(成员1)：实现特征缓存写入")

    def invalidate(self, cache_key: str) -> None:
        """删除单个缓存条目。"""
        raise NotImplementedError("TODO(成员1)：实现缓存失效")


__all__ = ["FeatureCache", "build_cache_key", "compute_file_digest"]
