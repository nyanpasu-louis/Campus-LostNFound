"""用户认证服务骨架。

当前阶段不实现完整登录注册，只固定接口和错误类型。密码必须使用带盐哈希，
禁止明文存储或记录。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Protocol

from app.models.user import User, UserRole, UserSession
from app.utils.time_utils import utc_now

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.repositories.user_repository import UserRepository


class PasswordHasher(Protocol):
    """密码哈希协议；实现方可选 ``hashlib.scrypt`` 或 argon2。"""

    def hash(self, password: str) -> str: ...

    def verify(self, password: str, password_hash: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class SessionPolicy:
    """会话有效期策略。"""

    ttl: timedelta = timedelta(hours=12)


class AuthService:
    """登录、注册与密码管理服务。"""

    def __init__(
        self,
        users: UserRepository,
        *,
        hasher: PasswordHasher | None = None,
        session_policy: SessionPolicy | None = None,
    ) -> None:
        self._users = users
        self._hasher = hasher
        self._session_policy = session_policy or SessionPolicy()

    def register(
        self,
        *,
        username: str,
        password: str,
        display_name: str,
        role: UserRole = UserRole.USER,
    ) -> User:
        """注册普通用户。

        TODO(成员3/成员4)：
        1. 使用 core.validators 校验输入；
        2. 检查用户名唯一性（``ConflictError``）；
        3. 仅允许管理员创建 ``ADMIN`` 角色，普通注册入口固定为 ``USER``。
        """
        raise NotImplementedError("TODO(成员3/成员4)：实现用户注册")

    def authenticate(self, *, username: str, password: str) -> User:
        """校验用户名与密码，失败时统一抛出 ``AuthenticationError``。"""
        raise NotImplementedError("TODO(成员3)：实现登录校验")

    def change_password(
        self,
        user: User,
        *,
        current_password: str,
        new_password: str,
    ) -> None:
        """修改密码。TODO(成员3)：校验旧密码并重新哈希。"""
        raise NotImplementedError("TODO(成员3)：实现密码修改")

    def create_session(self, user: User) -> UserSession:
        """创建会话。

        TODO(成员3)：根据 ``SessionPolicy`` 计算过期时间；真实会话持久化后续实现。
        """
        if user.id is None:
            raise ValueError("用户必须先持久化后才能创建会话")
        return UserSession(
            user_id=user.id,
            role=user.role,
            issued_at=utc_now(),
            expires_at=utc_now() + self._session_policy.ttl,
        )


__all__ = ["AuthService", "PasswordHasher", "SessionPolicy"]
