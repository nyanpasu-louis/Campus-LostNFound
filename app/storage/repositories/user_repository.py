"""SQLite 用户仓储。"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import replace

from app.core.exceptions import ConflictError, StorageError
from app.models.user import User, UserRole
from app.storage.database import Database
from app.utils.time_utils import parse_iso, to_iso, utc_now


def _user(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        display_name=row["display_name"],
        password_hash=row["password_hash"],
        role=row["role"],
        is_active=bool(row["is_active"]),
        created_at=parse_iso(row["created_at"]),
        updated_at=parse_iso(row["updated_at"]),
    )


class UserRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def has_admin(self) -> bool:
        return (
            self._database.query_one("SELECT 1 FROM users WHERE role='admin' LIMIT 1") is not None
        )

    def add(self, user: User, *, first_admin: bool = False) -> User:
        try:
            with self._database.transaction() as db:
                if (
                    first_admin
                    and db.execute("SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone()
                ):
                    raise ConflictError("管理员已初始化，请直接登录")
                cursor = db.execute(
                    """INSERT INTO users
                       (username, password_hash, display_name, role, is_active,
                        created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        user.username,
                        user.password_hash,
                        user.display_name,
                        user.role,
                        user.is_active,
                        to_iso(user.created_at),
                        to_iso(user.updated_at),
                    ),
                )
                return replace(user, id=cursor.lastrowid)
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                raise ConflictError("用户名已被使用", details={"field": "username"}) from exc
            raise StorageError("无法保存账号") from exc
        except sqlite3.Error as exc:
            raise StorageError("无法保存账号") from exc

    def get_by_id(self, user_id: int) -> User | None:
        row = self._database.query_one("SELECT * FROM users WHERE id=?", (user_id,))
        return _user(row) if row else None

    def get_by_username(self, username: str) -> User | None:
        row = self._database.query_one("SELECT * FROM users WHERE username=?", (username,))
        return _user(row) if row else None

    def update(self, user: User, *, admin: User | None = None) -> User:
        """按读取时的版本更新，避免并发改密与授权操作相互覆盖。"""
        updated = replace(user, updated_at=utc_now())
        sql = """UPDATE users SET display_name=?, password_hash=?, role=?, is_active=?, updated_at=?
                 WHERE id=? AND updated_at=?"""
        params = [
            updated.display_name,
            updated.password_hash,
            updated.role,
            updated.is_active,
            to_iso(updated.updated_at),
            user.id,
            to_iso(user.updated_at),
        ]
        if admin is not None:
            # 同一条语句内确认操作者仍有权限且不会修改本人。
            sql += """ AND id<>? AND EXISTS (
                       SELECT 1 FROM users WHERE id=? AND role='admin'
                       AND is_active=1 AND updated_at=?)"""
            params.extend([admin.id, admin.id, to_iso(admin.updated_at)])
        if self._database.execute(sql, params) != 1:
            raise ConflictError("账号信息已变更，请刷新或重新登录")
        return updated

    def list_all(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        keyword: str | None = None,
        role: UserRole | None = None,
        exclude_usernames: Sequence[str] = (),
    ) -> list[User]:
        term = (keyword or "").strip()
        sql = (
            "SELECT * FROM users WHERE "
            "(instr(lower(username), lower(?)) OR instr(lower(display_name), lower(?)))"
        )
        parameters: list[object] = [term, term]
        if role is not None:
            sql += " AND role=?"
            parameters.append(role)
        if exclude_usernames:
            placeholders = ", ".join("?" for _ in exclude_usernames)
            sql += f" AND username NOT IN ({placeholders})"
            parameters.extend(exclude_usernames)
        sql += " ORDER BY id LIMIT ? OFFSET ?"
        parameters.extend((limit, offset))
        rows = self._database.query_all(sql, parameters)
        return [_user(row) for row in rows]


__all__ = ["UserRepository"]
