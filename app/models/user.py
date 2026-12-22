"""用户与角色模型。

权限身份只有两种：普通用户（``user``）与管理员（``admin``）。
“失主”和“拾得者”是普通用户在不同业务记录中的角色，不是独立权限身份。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from app.core.exceptions import ValidationError
from app.core.validators import (
    normalize_whitespace,
    validate_display_name,
    validate_username,
)
from app.utils.time_utils import ensure_utc, utc_now


class UserRole(StrEnum):
    """权限身份。"""

    USER = "user"
    ADMIN = "admin"


@dataclass(slots=True)
class User:
    """系统用户。"""

    username: str
    password_hash: str = field(repr=False)
    display_name: str
    role: UserRole = UserRole.USER
    is_active: bool = True
    id: int | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.username = validate_username(self.username)
        self.display_name = validate_display_name(self.display_name)
        if not isinstance(self.password_hash, str) or not self.password_hash.strip():
            raise ValidationError("密码哈希不能为空")
        if isinstance(self.role, str) and not isinstance(self.role, UserRole):
            self.role = UserRole(self.role)
        self.created_at = ensure_utc(self.created_at)
        self.updated_at = ensure_utc(self.updated_at)

    def is_admin(self) -> bool:
        return self.role is UserRole.ADMIN

    def touch(self) -> None:
        """更新修改时间。"""
        self.updated_at = utc_now()

    def masked_name(self) -> str:
        """用于日志或展示的脱敏名称。"""
        name = normalize_whitespace(self.display_name)
        if len(name) <= 1:
            return "*"
        return f"{name[0]}{'*' * (len(name) - 1)}"


@dataclass(frozen=True, slots=True)
class UserSession:
    """记录登录时的账号版本，改密或修改权限后旧会话失效。"""

    user_id: int
    role: UserRole
    issued_at: datetime = field(default_factory=utc_now)
    expires_at: datetime | None = None
    account_version: datetime | None = None

    def __post_init__(self) -> None:
        if self.user_id <= 0:
            raise ValidationError("会话 user_id 必须为正整数")
        if isinstance(self.role, str) and not isinstance(self.role, UserRole):
            object.__setattr__(self, "role", UserRole(self.role))
        object.__setattr__(self, "issued_at", ensure_utc(self.issued_at))
        if self.expires_at is not None:
            object.__setattr__(self, "expires_at", ensure_utc(self.expires_at))

    def is_expired(self, *, now: datetime | None = None) -> bool:
        if self.expires_at is None:
            return False
        return self.expires_at <= ensure_utc(now or utc_now())


__all__ = ["User", "UserRole", "UserSession"]
