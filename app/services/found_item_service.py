"""招领信息业务服务。

与 :mod:`app.services.lost_item_service` 对称，额外维护招领记录的状态：

``available`` → ``reserved`` → ``returned``，以及人工关闭 ``closed``。
状态流转由本服务与 :class:`app.services.claim_service.ClaimService` 协同完成。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.exceptions import ClaimStateError, ConflictError, NotFoundError, ValidationError
from app.models.found_item import FoundItem, FoundItemStatus
from app.models.user import User
from app.services.permission_service import Action, PermissionService
from app.services.support import ensure_actor_id, record_operation

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.file_storage import ImageStorage
    from app.storage.repositories.found_repository import FoundItemRepository
    from app.storage.repositories.log_repository import LogRepository


class FoundItemService:
    """招领信息发布、查询与状态维护。"""

    def __init__(
        self,
        repository: FoundItemRepository,
        image_storage: ImageStorage,
        *,
        permissions: PermissionService | None = None,
        logs: LogRepository | None = None,
    ) -> None:
        self._repository = repository
        self._image_storage = image_storage
        self._permissions = permissions or PermissionService()
        self._logs = logs

    def publish(
        self,
        actor: User,
        *,
        title: str,
        raw_description: str,
        category: str | None = None,
        location: str | None = None,
        found_at: datetime | None = None,
        image_paths: Sequence[str] = (),
        display_id: str | None = None,
    ) -> FoundItem:
        """发布招领信息，状态初始为 ``available``。"""
        self._permissions.require(actor, Action.PUBLISH_FOUND_ITEM)
        finder_id = ensure_actor_id(actor)

        item = FoundItem(
            finder_id=finder_id,
            title=title,
            raw_description=raw_description,
            category=category,
            location=location,
            found_at=found_at,
            image_paths=self._normalize_image_paths(image_paths),
            display_id=display_id,
        )
        saved = self._repository.add(item)
        record_operation(
            self._logs,
            action="found_item.publish",
            actor_id=finder_id,
            target_type="found_item",
            target_id=saved.id,
            detail={"title": saved.title},
        )
        return saved

    def get(self, actor: User, item_id: int) -> FoundItem:
        """读取单条招领信息（所有启用用户可见）。"""
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        item = self._repository.get_by_id(item_id)
        if item is None:
            raise NotFoundError(f"招领记录不存在：{item_id}")
        return item

    def list_own(
        self,
        actor: User,
        *,
        status: FoundItemStatus | None = None,
        limit: int = 50,
    ) -> list[FoundItem]:
        """列出本人发布的招领信息。"""
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        finder_id = ensure_actor_id(actor)
        return self._repository.list_by_finder(finder_id, status=status, limit=limit)

    def list_public(
        self,
        *,
        keyword: str | None = None,
        status: FoundItemStatus | None = None,
        limit: int = 50,
    ) -> list[FoundItem]:
        """信息广场查询；默认只展示 ``available`` 状态的记录。"""
        return self._repository.search(
            keyword=keyword,
            status=status if status is not None else FoundItemStatus.AVAILABLE,
            limit=limit,
        )

    def close(self, actor: User, item_id: int) -> FoundItem:
        """关闭本人发布的招领信息（例如物主已私下认领）。"""
        item = self._repository.get_by_id(item_id)
        if item is None:
            raise NotFoundError(f"招领记录不存在：{item_id}")
        self._permissions.require_owner_or_admin(actor, item.finder_id)

        if item.status in (FoundItemStatus.RETURNED, FoundItemStatus.CLOSED):
            raise ConflictError(f"招领记录已结束，当前状态：{item.status.value}")
        if item.status == FoundItemStatus.RESERVED:
            raise ClaimStateError("已有认领申请通过审核，待交还确认后才能关闭")

        previous_status = item.status
        closed = self._repository.close_if_available(item_id)
        if not closed:
            # 并发场景：读取后出现待审核申请，或记录被审核事务改成 reserved。
            latest = self._repository.get_by_id(item_id)
            if latest is None:
                raise NotFoundError(f"招领记录不存在：{item_id}")
            if latest.status == FoundItemStatus.RESERVED:
                raise ClaimStateError("已有认领申请通过审核，待交还确认后才能关闭")
            if latest.status in (FoundItemStatus.RETURNED, FoundItemStatus.CLOSED):
                raise ConflictError(f"招领记录已结束，当前状态：{latest.status.value}")
            if latest.status == FoundItemStatus.AVAILABLE:
                raise ClaimStateError("存在待处理的认领申请，请先审核或等待申请人取消")
            raise ConflictError(f"招领记录状态已变化：{latest.status.value}")

        item.status = FoundItemStatus.CLOSED
        item.touch()
        record_operation(
            self._logs,
            action="found_item.close",
            actor_id=ensure_actor_id(actor),
            target_type="found_item",
            target_id=item_id,
            detail={"previous_status": previous_status.value},
        )
        return item

    def _normalize_image_paths(self, paths: Sequence[str]) -> tuple[str, ...]:
        """校验图片相对路径；文件必须位于 ``images_dir`` 内。"""
        normalized: list[str] = []
        for raw_path in paths:
            if not isinstance(raw_path, str) or not raw_path.strip():
                raise ValidationError("图片路径必须是非空字符串")
            path = raw_path.strip()
            self._image_storage.absolute_path(path)
            # 统一使用 POSIX 风格相对路径入库，避免 Windows / Linux 分隔符差异。
            normalized.append(Path(path).as_posix())
        return tuple(normalized)


__all__ = ["FoundItemService"]
