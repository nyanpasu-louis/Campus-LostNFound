"""管理员业务服务。

所有方法必须先执行管理员权限校验，不能依赖 UI 隐藏入口。数据库备份/恢复的
底层实现位于 :mod:`app.storage.backup`，本层负责权限、路径与操作日志。
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.config import AppConfig, LLMConfig
from app.core.exceptions import (
    NotFoundError,
    PermissionDeniedError,
    StorageError,
    ValidationError,
)
from app.integrations.llm_client import LLMRequest
from app.models.operation_log import OperationLog
from app.models.user import User, UserRole
from app.services.permission_service import Action, PermissionService
from app.services.support import record_operation
from app.storage.backup import create_backup, default_backup_name, restore_backup
from app.storage.llm_settings import prepare_llm, read_desktop_llm, write_desktop_llm
from app.storage.validation_archive import ARCHIVE_USERNAME, VALIDATION_USERNAME

_SYSTEM_ACCOUNT_USERNAMES = (ARCHIVE_USERNAME, VALIDATION_USERNAME)

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database
    from app.storage.repositories.log_repository import LogRepository
    from app.storage.repositories.user_repository import UserRepository


class AdminService:
    """用户管理、审计、备份与导出。"""

    def __init__(
        self,
        users: UserRepository,
        logs: LogRepository,
        database: Database,
        *,
        permissions: PermissionService,
    ) -> None:
        self._users = users
        self._logs = logs
        self._database = database
        self._permissions = permissions

    def _require_current(self, actor: User, action: Action) -> User:
        """要求操作者当前仍具备指定权限，且账号版本未发生变化。"""
        self._permissions.require(actor, action)
        current = self._users.get_by_id(actor.id) if actor.id else None
        self._permissions.require(current, action)
        if current is None or current.updated_at != actor.updated_at:
            raise PermissionDeniedError("账号状态已变更，请重新登录")
        return current

    def _require_manager(self, actor: User) -> User:
        return self._require_current(actor, Action.MANAGE_USERS)

    def list_users(
        self,
        actor: User,
        *,
        keyword: str | None = None,
        role: UserRole | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[User]:
        self._require_manager(actor)
        if not 1 <= limit <= 100 or offset < 0:
            raise ValidationError("无效的分页参数")
        return self._users.list_all(
            keyword=keyword,
            role=role,
            limit=limit,
            offset=offset,
            exclude_usernames=_SYSTEM_ACCOUNT_USERNAMES,
        )

    def _target(self, actor: User, user_id: int) -> User:
        if actor.id == user_id:
            raise PermissionDeniedError("不能修改自己的角色或启用状态")
        target = self._users.get_by_id(user_id)
        if target is None:
            raise NotFoundError("账号不存在")
        if target.username in _SYSTEM_ACCOUNT_USERNAMES:
            raise PermissionDeniedError("不能修改系统内部账号")
        return target

    def set_user_active(self, actor: User, user_id: int, *, active: bool) -> User:
        manager = self._require_manager(actor)
        target = self._target(manager, user_id)
        if not isinstance(active, bool):
            raise ValidationError("无效的账号状态")
        updated = self._users.update(replace(target, is_active=active), admin=manager)
        record_operation(
            self._logs,
            action="admin.set_user_active",
            actor_id=manager.id,
            target_type="user",
            target_id=target.id,
            detail={"active": active, "username": target.username},
        )
        return updated

    def set_user_role(self, actor: User, user_id: int, *, role: UserRole) -> User:
        manager = self._require_manager(actor)
        target = self._target(manager, user_id)
        if not isinstance(role, UserRole):
            raise ValidationError("无效的账号角色")
        updated = self._users.update(replace(target, role=role), admin=manager)
        record_operation(
            self._logs,
            action="admin.set_user_role",
            actor_id=manager.id,
            target_type="user",
            target_id=target.id,
            detail={"role": role.value, "username": target.username},
        )
        return updated

    def llm_settings(self, actor: User, config: AppConfig) -> tuple[LLMConfig, bool, bool]:
        self._require_current(actor, Action.CONFIGURE_LLM)
        profile = read_desktop_llm(config)
        return profile.settings, bool(profile.key), profile.unreadable

    def save_llm_settings(
        self, actor: User, config: AppConfig, settings: LLMConfig, key: str, *, clear: bool = False
    ) -> None:
        manager = self._require_current(actor, Action.CONFIGURE_LLM)
        profile = prepare_llm(config, settings, key, clear=clear)
        write_desktop_llm(config, profile)
        record_operation(
            self._logs,
            action="admin.configure_llm",
            actor_id=manager.id,
            target_type="llm",
            detail={"enabled": settings.enabled},
        )

    def test_llm_connection(
        self, actor: User, config: AppConfig, settings: LLMConfig, key: str
    ) -> None:
        self._require_current(actor, Action.CONFIGURE_LLM)
        probe = replace(
            settings, enabled=True, max_retries=0, timeout_seconds=min(15, settings.timeout_seconds)
        )
        profile = prepare_llm(config, probe, key, clear=False)
        profile.client().complete(LLMRequest(prompt="请只回复 OK", max_tokens=16))

    def list_operation_logs(self, actor: User, *, limit: int = 100) -> list[OperationLog]:
        """查看最近的操作日志。"""
        self._require_current(actor, Action.VIEW_OPERATION_LOGS)
        return self._logs.list_recent(limit=limit)

    def backup_database(self, actor: User, destination: Path) -> Path:
        """备份数据库并返回实际备份文件路径。

        ``destination`` 可以是目录（自动生成带时间戳的文件名）或 ``.db`` 文件。
        """
        manager = self._require_current(actor, Action.BACKUP_DATABASE)
        target = self._resolve_backup_destination(destination)
        backup_path = create_backup(self._database, target)
        record_operation(
            self._logs,
            action="admin.backup_database",
            actor_id=manager.id,
            target_type="database",
            detail={"destination": str(backup_path)},
        )
        return backup_path

    def restore_database(self, actor: User, source: Path) -> None:
        """从备份恢复数据库。

        恢复前会由存储层自动备份当前数据库；恢复后再次做完整性校验。
        """
        manager = self._require_current(actor, Action.RESTORE_DATABASE)
        auto_backup = restore_backup(
            self._database,
            source,
            auto_backup_dir=self._database.path.parent / "backups",
        )
        # 恢复后的数据库可能不包含当前管理员（例如来自另一份数据），
        # 此时把日志的 actor_id 置空，避免外键失败导致恢复流程报错。
        restored_manager = self._users.get_by_id(manager.id) if manager.id else None
        record_operation(
            self._logs,
            action="admin.restore_database",
            actor_id=manager.id if restored_manager is not None else None,
            target_type="database",
            detail={
                "source": str(source),
                "auto_backup": None if auto_backup is None else str(auto_backup),
            },
        )

    def _resolve_backup_destination(self, destination: Path) -> Path:
        """把“目录或文件”统一转换为最终备份文件路径。"""
        path = Path(destination).expanduser()
        if path.exists() and path.is_dir():
            return path / default_backup_name()
        try:
            if path.suffix.lower() != ".db":
                path.mkdir(parents=True, exist_ok=True)
                return path / default_backup_name()
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"无法创建备份目录：{path.parent}") from exc
        return path


__all__ = ["AdminService"]
