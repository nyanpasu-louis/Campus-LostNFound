"""用户数据仓储。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.user import User

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database


class UserRepository:
    """用户表的读写接口骨架。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, user: User) -> User:
        """新增用户并返回带数据库主键的实例。

        TODO(成员4)：处理用户名唯一约束冲突（转换为 :class:`ConflictError`）。
        """
        raise NotImplementedError("TODO(成员4)：实现用户写入")

    def get_by_id(self, user_id: int) -> User | None:
        """按主键查询用户。"""
        raise NotImplementedError("TODO(成员4)：实现用户查询")

    def get_by_username(self, username: str) -> User | None:
        """按用户名查询用户（登录与唯一性校验使用）。"""
        raise NotImplementedError("TODO(成员4)：实现用户名查询")

    def update(self, user: User) -> User:
        """更新用户昵称、角色、状态或密码哈希。"""
        raise NotImplementedError("TODO(成员4)：实现用户更新")

    def list_all(self, *, limit: int = 100, offset: int = 0) -> list[User]:
        """分页列出用户（管理员功能）。"""
        raise NotImplementedError("TODO(成员4)：实现用户列表查询")


__all__ = ["UserRepository"]
