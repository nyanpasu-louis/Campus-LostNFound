"""权限服务测试。"""

from __future__ import annotations

import pytest
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.models.user import User, UserRole
from app.services.permission_service import Action, PermissionService


def make_user(
    *,
    user_id: int = 1,
    role: UserRole = UserRole.USER,
    is_active: bool = True,
) -> User:
    return User(
        username=f"user{user_id}",
        password_hash="hashed",
        display_name=f"用户{user_id}",
        role=role,
        is_active=is_active,
        id=user_id,
    )


def test_regular_user_can_publish_but_not_manage_users() -> None:
    service = PermissionService()
    user = make_user()
    service.require(user, Action.PUBLISH_LOST_ITEM)
    service.require(user, Action.PUBLISH_FOUND_ITEM)
    with pytest.raises(PermissionDeniedError):
        service.require(user, Action.MANAGE_USERS)


def test_admin_can_manage_users_and_logs() -> None:
    service = PermissionService()
    admin = make_user(role=UserRole.ADMIN)
    service.require(admin, Action.MANAGE_USERS)
    service.require(admin, Action.VIEW_OPERATION_LOGS)


def test_inactive_user_is_denied() -> None:
    service = PermissionService()
    user = make_user(is_active=False)
    assert service.can(user, Action.PUBLISH_LOST_ITEM) is False
    with pytest.raises(PermissionDeniedError):
        service.require(user, Action.PUBLISH_LOST_ITEM)


def test_anonymous_is_rejected() -> None:
    service = PermissionService()
    assert service.can(None, Action.PUBLISH_LOST_ITEM) is False
    with pytest.raises(AuthenticationError):
        service.require(None, Action.PUBLISH_LOST_ITEM)


def test_owner_or_admin_rule() -> None:
    service = PermissionService()
    user = make_user(user_id=7)
    admin = make_user(user_id=99, role=UserRole.ADMIN)

    service.require_owner_or_admin(user, 7)
    service.require_owner_or_admin(admin, 7)
    with pytest.raises(PermissionDeniedError):
        service.require_owner_or_admin(user, 8)


def test_admin_has_all_actions() -> None:
    service = PermissionService()
    assert service.permissions_for(UserRole.ADMIN) == frozenset(Action)
