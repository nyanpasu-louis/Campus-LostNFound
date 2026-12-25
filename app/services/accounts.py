"""桌面账号服务装配。"""

from dataclasses import dataclass
from pathlib import Path

from app.services.admin_service import AdminService
from app.services.auth_service import AuthService
from app.services.permission_service import PermissionService
from app.storage.database import Database
from app.storage.db_initializer import initialize_database
from app.storage.repositories.log_repository import LogRepository
from app.storage.repositories.user_repository import UserRepository

INITIAL_ADMIN_USERNAME = "admin"
INITIAL_ADMIN_PASSWORD = "Campus2026"


@dataclass(frozen=True)
class Accounts:
    auth: AuthService
    admin: AdminService

    @classmethod
    def open(cls, path: Path) -> "Accounts":
        database = Database(path)
        initialize_database(database)
        users = UserRepository(database)
        return cls(
            AuthService(users),
            AdminService(users, LogRepository(database), database, permissions=PermissionService()),
        )

    def ensure_initial_admin(self) -> None:
        """仅在尚无管理员时初始化，后续启动保留现有账号及其密码。"""
        if self.auth.needs_setup():
            self.auth.setup_admin(
                username=INITIAL_ADMIN_USERNAME,
                display_name="系统管理员",
                password=INITIAL_ADMIN_PASSWORD,
            )
