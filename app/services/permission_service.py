"""权限验证服务。

权限判断必须在 Python 业务层完成，不能只依赖 UI 隐藏按钮。

本阶段实现“角色 → 操作”的静态映射，作为团队共同遵守的权限契约；
涉及“只能操作自己的记录”的场景，由 :meth:`PermissionService.require_owner_or_admin`
在业务层二次校验。
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.models.user import User, UserRole


class Action(StrEnum):
    """可授权的业务操作。"""

    VIEW_OWN_RECORDS = "view_own_records"
    PUBLISH_LOST_ITEM = "publish_lost_item"
    PUBLISH_FOUND_ITEM = "publish_found_item"
    TRIGGER_MATCHING = "trigger_matching"
    SUBMIT_CLAIM = "submit_claim"
    CANCEL_OWN_CLAIM = "cancel_own_claim"
    REVIEW_CLAIM = "review_claim"
    COMPLETE_HANDOVER = "complete_handover"
    VIEW_ADMIN_DASHBOARD = "view_admin_dashboard"
    MANAGE_USERS = "manage_users"
    CONFIGURE_LLM = "configure_llm"
    VIEW_OPERATION_LOGS = "view_operation_logs"
    EXPORT_DATA = "export_data"
    BACKUP_DATABASE = "backup_database"
    RESTORE_DATABASE = "restore_database"


_USER_ACTIONS: frozenset[Action] = frozenset(
    {
        Action.VIEW_OWN_RECORDS,
        Action.PUBLISH_LOST_ITEM,
        Action.PUBLISH_FOUND_ITEM,
        Action.TRIGGER_MATCHING,
        Action.SUBMIT_CLAIM,
        Action.CANCEL_OWN_CLAIM,
        Action.REVIEW_CLAIM,  # 仅限自己发布的招领记录，需配合所有权校验
        Action.COMPLETE_HANDOVER,  # 仅限自己发布的招领记录
    }
)

ROLE_PERMISSIONS: Mapping[UserRole, frozenset[Action]] = MappingProxyType(
    {
        UserRole.USER: _USER_ACTIONS,
        UserRole.ADMIN: frozenset(Action),
    }
)


class PermissionService:
    """统一的权限判断入口。"""

    def permissions_for(self, role: UserRole) -> frozenset[Action]:
        return ROLE_PERMISSIONS.get(role, frozenset())

    def can(self, user: User | None, action: Action) -> bool:
        """判断用户是否具备操作权限（不抛异常）。"""
        if user is None or not user.is_active:
            return False
        return action in self.permissions_for(user.role)

    def require(self, user: User | None, action: Action) -> None:
        """要求用户具备操作权限。

        :raises AuthenticationError: 未登录。
        :raises PermissionDeniedError: 账户停用或角色无权。
        """
        if user is None:
            raise AuthenticationError("该操作需要登录")
        if not user.is_active:
            raise PermissionDeniedError("账户已被停用")
        if action not in self.permissions_for(user.role):
            raise PermissionDeniedError(f"当前角色无权执行操作：{action.value}")

    def require_admin(self, user: User | None) -> None:
        """要求管理员身份。"""
        if user is None:
            raise AuthenticationError("该操作需要登录")
        if not user.is_active:
            raise PermissionDeniedError("账户已被停用")
        if not user.is_admin():
            raise PermissionDeniedError("该操作仅限管理员")

    def require_owner_or_admin(
        self,
        user: User | None,
        owner_id: int,
        *,
        action: Action | None = None,
    ) -> None:
        """要求用户是记录所有者或管理员。

        业务服务在审核认领、完成交还、删除记录等操作前必须调用本方法。
        """
        self._ensure_active(user)
        assert user is not None  # noqa: S101 - 仅供类型收窄
        if action is not None:
            self.require(user, action)
        if user.is_admin():
            return
        if user.id is not None and user.id == owner_id:
            return
        raise PermissionDeniedError("只能操作自己发布的记录")

    @staticmethod
    def _ensure_active(user: User | None) -> None:
        if user is None:
            raise AuthenticationError("该操作需要登录")
        if not user.is_active:
            raise PermissionDeniedError("账户已被停用")


__all__ = ["Action", "PermissionService", "ROLE_PERMISSIONS"]
