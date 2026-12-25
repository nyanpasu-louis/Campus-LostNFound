"""寻物信息业务服务。

职责：

- 发布、查询、关闭寻物记录；
- 校验图片路径（防目录穿越）与输入字段；
- 通过 :class:`PermissionService` 做权限判断；
- 关键动作写入操作日志。

``LostItem`` 模型本身负责字段级不变量（标题长度、时间时区等），本层只做
业务流程与状态流转。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.exceptions import (
    ClaimStateError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.models.description import StructuredDescription
from app.models.lost_item import LostItem, LostItemStatus
from app.models.user import User
from app.services.permission_service import Action, PermissionService
from app.services.support import ensure_actor_id, record_operation

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.file_storage import ImageStorage
    from app.storage.repositories.log_repository import LogRepository
    from app.storage.repositories.lost_repository import LostItemRepository


class LostItemService:
    """寻物信息发布、查询与关闭。"""

    def __init__(
        self,
        repository: LostItemRepository,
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
        structured_description: StructuredDescription | None = None,
        category: str | None = None,
        location: str | None = None,
        lost_at: datetime | None = None,
        image_paths: Sequence[str] = (),
    ) -> LostItem:
        """发布寻物信息，状态初始为 ``open``。"""
        self._permissions.require(actor, Action.PUBLISH_LOST_ITEM)
        owner_id = ensure_actor_id(actor)

        item = LostItem(
            owner_id=owner_id,
            title=title,
            raw_description=raw_description,
            structured_description=structured_description,
            category=category,
            location=location,
            lost_at=lost_at,
            image_paths=self._normalize_image_paths(image_paths),
        )
        saved = self._repository.add(item)
        record_operation(
            self._logs,
            action="lost_item.publish",
            actor_id=owner_id,
            target_type="lost_item",
            target_id=saved.id,
            detail={"title": saved.title},
        )
        return saved

    def get(self, actor: User, item_id: int) -> LostItem:
        """读取单条寻物信息（所有启用用户可见）。"""
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        item = self._repository.get_by_id(item_id)
        if item is None:
            raise NotFoundError(f"寻物记录不存在：{item_id}")
        return item

    def list_own(
        self,
        actor: User,
        *,
        status: LostItemStatus | None = None,
        limit: int = 50,
    ) -> list[LostItem]:
        """列出本人发布的寻物信息。"""
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        owner_id = ensure_actor_id(actor)
        return self._repository.list_by_owner(owner_id, status=status, limit=limit)

    def list_all(self, actor: User, *, limit: int = 100) -> list[LostItem]:
        """管理员查看全体用户的失主查询记录。"""
        self._permissions.require_admin(actor)
        return self._repository.list_all(limit=limit)

    def list_public(
        self,
        *,
        keyword: str | None = None,
        status: LostItemStatus | None = None,
        limit: int = 50,
    ) -> list[LostItem]:
        """信息广场查询；默认只展示 ``open`` 状态的记录。"""
        return self._repository.search(
            keyword=keyword,
            status=status if status is not None else LostItemStatus.OPEN,
            limit=limit,
        )

    def update(
        self,
        actor: User,
        item_id: int,
        *,
        title: str,
        raw_description: str,
        location: str | None,
        category: str | None,
        lost_at: datetime | None,
        image_paths: Sequence[str] | None = None,
        structured_description: StructuredDescription | None = None,
        expected_updated_at: datetime | None = None,
    ) -> LostItem:
        item = self.get(actor, item_id)
        self._permissions.require_owner_or_admin(actor, item.owner_id)
        if expected_updated_at is not None and item.updated_at != expected_updated_at:
            raise ConflictError("记录已变化，请重新打开。")
        updated = replace(
            item,
            title=title,
            raw_description=raw_description,
            location=location,
            category=category,
            lost_at=lost_at,
            image_paths=item.image_paths
            if image_paths is None
            else self._normalize_image_paths(image_paths),
            structured_description=structured_description,
        )
        self._repository.change(updated)
        record_operation(
            self._logs,
            action="lost_item.update",
            actor_id=ensure_actor_id(actor),
            target_type="lost_item",
            target_id=item_id,
        )
        return updated

    def delete(self, actor: User, item_id: int) -> None:
        item = self.get(actor, item_id)
        self._permissions.require_owner_or_admin(actor, item.owner_id)
        self._repository.change(item, delete=True)
        record_operation(
            self._logs,
            action="lost_item.delete",
            actor_id=ensure_actor_id(actor),
            target_type="lost_item",
            target_id=item_id,
        )

    def close(self, actor: User, item_id: int) -> LostItem:
        """关闭本人发布的寻物信息。

        - 已关闭/已取消的记录不能重复关闭；
        - 存在待处理的认领申请时先处理申请，避免申请悬空。
        """
        item = self._repository.get_by_id(item_id)
        if item is None:
            raise NotFoundError(f"寻物记录不存在：{item_id}")
        self._permissions.require_owner_or_admin(actor, item.owner_id)

        if item.status in (LostItemStatus.CLOSED, LostItemStatus.CANCELLED):
            raise ConflictError(f"寻物记录已结束，当前状态：{item.status.value}")
        if item.status == LostItemStatus.CLAIM_PENDING:
            raise ClaimStateError("存在待处理的认领申请，请先完成或取消申请")

        previous_status = item.status
        closed = self._repository.update_status_if(
            item_id,
            LostItemStatus.CLOSED,
            expected=(LostItemStatus.OPEN, LostItemStatus.MATCHED),
        )
        if not closed:
            # 并发场景：读取后状态被认领事务改成 claim_pending / closed。
            latest = self._repository.get_by_id(item_id)
            if latest is None:
                raise NotFoundError(f"寻物记录不存在：{item_id}")
            if latest.status in (LostItemStatus.CLOSED, LostItemStatus.CANCELLED):
                raise ConflictError(f"寻物记录已结束，当前状态：{latest.status.value}")
            if latest.status == LostItemStatus.CLAIM_PENDING:
                raise ClaimStateError("存在待处理的认领申请，请先完成或取消申请")
            raise ConflictError(f"寻物记录状态已变化：{latest.status.value}")

        item.status = LostItemStatus.CLOSED
        item.touch()
        record_operation(
            self._logs,
            action="lost_item.close",
            actor_id=ensure_actor_id(actor),
            target_type="lost_item",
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
            normalized.append(Path(path).as_posix())
        return tuple(normalized)


__all__ = ["LostItemService"]
