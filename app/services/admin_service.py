"""管理员业务服务骨架。

所有方法必须先执行管理员权限校验，不能依赖 UI 隐藏入口。
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.models.operation_log import OperationLog
from app.models.user import User

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.services.permission_service import PermissionService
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

    def list_users(
        self,
        actor: User,
        *,
        keyword: str | None = None,
        limit: int = 50,
    ) -> list[User]:
        """搜索用户。TODO(成员4)：`permissions.require_admin(actor)`。"""
        raise NotImplementedError("TODO(成员4)：实现用户管理列表")

    def set_user_active(self, actor: User, user_id: int, *, active: bool) -> User:
        """启用或停用账户。TODO(成员4)：禁止停用最后一个管理员。"""
        raise NotImplementedError("TODO(成员4)：实现账户状态管理")

    def list_operation_logs(self, actor: User, *, limit: int = 100) -> list[OperationLog]:
        """查看操作日志。"""
        raise NotImplementedError("TODO(成员4)：实现操作日志查看")

    def backup_database(self, actor: User, destination: Path) -> Path:
        """备份数据库到指定目录。

        TODO(成员4)：使用 SQLite 在线备份 API，校验目标目录，记录操作日志。
        """
        raise NotImplementedError("TODO(成员4)：实现数据库备份")

    def restore_database(self, actor: User, source: Path) -> None:
        """从备份恢复数据库。

        TODO(成员4)：恢复前自动备份当前数据，并校验备份文件完整性。
        """
        raise NotImplementedError("TODO(成员4)：实现数据库恢复")

    def export_records(
        self,
        actor: User,
        *,
        destination: Path,
        redact_personal_data: bool = True,
    ) -> dict[str, Any]:
        """导出业务记录。

        TODO(成员5)：默认脱敏导出；导出文件写入 ``exports_dir``，不得包含密码哈希。
        """
        raise NotImplementedError("TODO(成员5)：实现记录导出")


__all__ = ["AdminService"]
