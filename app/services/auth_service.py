"""本机账号注册、密码验证与桌面会话。"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Protocol

from app.core.exceptions import AuthenticationError, PermissionDeniedError, ValidationError
from app.core.validators import validate_display_name, validate_password, validate_username
from app.models.user import User, UserRole, UserSession
from app.storage.repositories.user_repository import UserRepository
from app.utils.time_utils import utc_now


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, password_hash: str) -> bool: ...


class ScryptHasher:
    _prefix = "scrypt$32768$8$3"

    @staticmethod
    def _derive(password: str, salt: bytes) -> bytes:
        return hashlib.scrypt(
            password.encode(), salt=salt, n=32768, r=8, p=3, maxmem=64 * 1024**2, dklen=32
        )

    def hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        return f"{self._prefix}${salt.hex()}${self._derive(password, salt).hex()}"

    def verify(self, password: str, password_hash: str) -> bool:
        try:
            prefix, salt, digest = password_hash.rsplit("$", 2)
            if prefix != self._prefix or len(salt) != 32 or len(digest) != 64:
                return False
            expected = bytes.fromhex(digest)
            raw_salt = bytes.fromhex(salt)
        except ValueError:
            return False
        return hmac.compare_digest(self._derive(password, raw_salt), expected)


@dataclass(frozen=True, slots=True)
class SessionPolicy:
    ttl: timedelta = timedelta(hours=12)


class AuthService:
    """每个桌面应用实例只保留一个内存会话。"""

    def __init__(
        self,
        users: UserRepository,
        *,
        hasher: PasswordHasher | None = None,
        session_policy: SessionPolicy | None = None,
    ) -> None:
        self._users = users
        self._hasher = hasher or ScryptHasher()
        self._session_policy = session_policy or SessionPolicy()
        self._session: UserSession | None = None

    def needs_setup(self) -> bool:
        return not self._users.has_admin()

    def _create(self, username: str, password: str, display_name: str, role: UserRole) -> User:
        user = User(
            username=validate_username(username),
            display_name=validate_display_name(display_name),
            password_hash=self._hasher.hash(validate_password(password)),
            role=role,
        )
        return self._users.add(user, first_admin=user.is_admin())

    def setup_admin(self, *, username: str, password: str, display_name: str) -> User:
        """仅用于本机首次初始化，仓储在写事务内再次判断。"""
        return self._create(username, password, display_name, UserRole.ADMIN)

    def register(
        self, *, username: str, password: str, display_name: str, role: UserRole = UserRole.USER
    ) -> User:
        if role != UserRole.USER:
            raise PermissionDeniedError("注册只能创建普通用户")
        return self._create(username, password, display_name, UserRole.USER)

    def authenticate(self, *, username: str, password: str) -> User:
        try:
            username = validate_username(username)
            validate_password(password)
        except ValidationError as exc:
            raise AuthenticationError("用户名或密码错误") from exc
        user = self._users.get_by_username(username)
        if user is None or not self._hasher.verify(password, user.password_hash):
            raise AuthenticationError("用户名或密码错误")
        if not user.is_active:
            raise AuthenticationError("账号已停用，请联系管理员")
        return user

    def change_password(self, user: User, *, current_password: str, new_password: str) -> None:
        stored = self._users.get_by_id(user.id) if user.id else None
        if not stored or not stored.is_active:
            raise AuthenticationError("账号不可用，请重新登录")
        try:
            validate_password(current_password)
        except ValidationError as exc:
            raise AuthenticationError(
                "当前密码错误", details={"field": "current_password"}
            ) from exc
        if not self._hasher.verify(current_password, stored.password_hash):
            raise AuthenticationError("当前密码错误", details={"field": "current_password"})
        if validate_password(new_password) == current_password:
            raise ValidationError("新密码不能与当前密码相同", details={"field": "password"})
        self._users.update(replace(stored, password_hash=self._hasher.hash(new_password)))
        if self._session and self._session.user_id == stored.id:
            self.logout()

    def create_session(self, user: User) -> UserSession:
        if user.id is None:
            raise ValueError("用户必须先持久化后才能创建会话")
        if not user.is_active:
            raise AuthenticationError("账号已停用")
        now = utc_now()
        return UserSession(
            user_id=user.id,
            role=user.role,
            issued_at=now,
            expires_at=now + self._session_policy.ttl,
            account_version=user.updated_at,
        )

    def login(self, *, username: str, password: str) -> User:
        self.logout()
        user = self.authenticate(username=username, password=password)
        self._session = self.create_session(user)
        return user

    def current_user(self) -> User:
        session = self._session
        if session is None or session.is_expired():
            raise AuthenticationError("请重新登录")
        user = self._users.get_by_id(session.user_id)
        if (
            not user
            or not user.is_active
            or user.role != session.role
            or (user.updated_at != session.account_version)
        ):
            raise AuthenticationError("账号状态已变更，请重新登录")
        return user

    def logout(self) -> None:
        self._session = None


__all__ = ["AuthService", "PasswordHasher", "ScryptHasher", "SessionPolicy"]
