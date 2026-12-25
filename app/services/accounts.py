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

DEMO_PASSWORD = "Campus2026"
DEMO_ADMIN = "admin"
DEMO_USER = "student"
DEMO_FINDER = "finder"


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

    def seed_demo(self) -> None:
        """仅在 --demo 创建的临时新库中调用。"""
        self.auth.setup_admin(
            username=DEMO_ADMIN, display_name="值班管理员", password=DEMO_PASSWORD
        )
        self.auth.register(username=DEMO_USER, display_name="林同学", password=DEMO_PASSWORD)
        self.auth.register(username=DEMO_FINDER, display_name="拾得者小林", password=DEMO_PASSWORD)
