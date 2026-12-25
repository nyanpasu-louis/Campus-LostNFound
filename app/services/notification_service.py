"""当前用户站内通知的权限校验与查询服务。"""

from __future__ import annotations

from app.models.notification import Notification
from app.models.user import User
from app.services.permission_service import Action, PermissionService
from app.services.support import ensure_actor_id
from app.storage.repositories.notification_repository import NotificationRepository


class NotificationService:
    """只允许用户查看和更新发给自己的通知。"""

    def __init__(
        self,
        notifications: NotificationRepository,
        *,
        permissions: PermissionService,
    ) -> None:
        self._notifications = notifications
        self._permissions = permissions

    def list_for_user(
        self,
        actor: User,
        *,
        unread_only: bool = False,
        limit: int = 100,
    ) -> list[Notification]:
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        return self._notifications.list_for_user(
            ensure_actor_id(actor), unread_only=unread_only, limit=limit
        )

    def count_unread(self, actor: User) -> int:
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        return self._notifications.count_unread(ensure_actor_id(actor))

    def mark_read(self, actor: User, notification_id: int) -> bool:
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        return self._notifications.mark_read(ensure_actor_id(actor), notification_id)

    def mark_all_read(self, actor: User) -> int:
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        return self._notifications.mark_all_read(ensure_actor_id(actor))


__all__ = ["NotificationService"]
