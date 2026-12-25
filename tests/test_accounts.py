"""持久化、凭据、会话与管理员权限回归测试。"""

from dataclasses import replace
from datetime import timedelta

import pytest
from app.core.exceptions import (
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from app.models.user import UserRole
from app.services.accounts import DEMO_PASSWORD, Accounts
from app.services.auth_service import AuthService, SessionPolicy
from app.storage.repositories.user_repository import UserRepository

CREDENTIALS = {"username": "user_01", "password": " test 2026 "}
ADMIN = {"username": "desk_admin", "password": "administrator01"}


def test_demo_seeds_claimant_finder_and_admin_accounts(tmp_path):
    accounts = Accounts.open(tmp_path / "demo.db")
    accounts.seed_demo()

    logged_in = {
        username: accounts.auth.login(username=username, password=DEMO_PASSWORD)
        for username in ("student", "finder", "admin")
    }

    assert logged_in["student"].is_admin() is False
    assert logged_in["finder"].is_admin() is False
    assert logged_in["admin"].is_admin() is True


def test_register_login_password_and_restart(database):
    repo = UserRepository(database)
    auth = AuthService(repo)
    assert auth.needs_setup()
    with pytest.raises(PermissionDeniedError):
        auth.register(**CREDENTIALS, display_name="甲", role=UserRole.ADMIN)
    for key, bad in [
        ("username", "bad-name"),
        ("username", "xy"),
        ("username", "a" * 33),
        ("password", "       "),
        ("password", "x" * 129),
        ("password", " " * 8),
        ("display_name", "  "),
        ("display_name", "a" * 65),
    ]:
        with pytest.raises(ValidationError):
            auth.register(**{**CREDENTIALS, "display_name": "甲", key: bad})
    user = auth.register(**CREDENTIALS, display_name="  林   同学 ")
    other = auth.register(username="other", password=CREDENTIALS["password"], display_name="乙")
    assert user.role == UserRole.USER and user.display_name == "林 同学"
    assert CREDENTIALS["password"] not in user.password_hash
    assert other.password_hash != user.password_hash
    assert user.password_hash not in repr(user)
    with pytest.raises(ConflictError):
        auth.register(**CREDENTIALS, display_name="重复")
    with pytest.raises(AuthenticationError):
        auth.authenticate(username=user.username, password=CREDENTIALS["password"].strip())
    assert auth.login(**CREDENTIALS) == user
    assert auth.current_user() == user
    with pytest.raises(AuthenticationError):
        auth.change_password(user, current_password="not valid", new_password="good password")
    with pytest.raises(ValidationError):
        auth.change_password(
            user, current_password=CREDENTIALS["password"], new_password=CREDENTIALS["password"]
        )
    new = "另一组密码 2026"
    auth.change_password(user, current_password=CREDENTIALS["password"], new_password=new)
    with pytest.raises(AuthenticationError):
        auth.current_user()
    restarted = Accounts.open(database.path).auth
    with pytest.raises(AuthenticationError):
        restarted.login(**CREDENTIALS)
    assert restarted.login(username=user.username, password=new).id == user.id
    with pytest.raises(ConflictError):
        repo.update(user)
    restarted.logout()
    with pytest.raises(AuthenticationError):
        restarted.current_user()


def test_first_admin_role_changes_and_account_revocation(database):
    accounts = Accounts.open(database.path)
    auth, admin = accounts.auth, accounts.admin
    manager = auth.setup_admin(**ADMIN, display_name="管理员")
    assert not auth.needs_setup()
    with pytest.raises(ConflictError):
        auth.setup_admin(**CREDENTIALS, display_name="第二位")
    student = auth.register(**CREDENTIALS, display_name="学生")
    auth.login(**CREDENTIALS)
    for actor in (student, replace(student, role=UserRole.ADMIN)):
        with pytest.raises(PermissionDeniedError):
            admin.list_users(actor)
        with pytest.raises(PermissionDeniedError):
            admin.set_user_active(actor, manager.id, active=False)
        with pytest.raises(PermissionDeniedError):
            admin.set_user_role(actor, manager.id, role=UserRole.USER)
    with pytest.raises(PermissionDeniedError):
        admin.set_user_active(manager, manager.id, active=False)
    with pytest.raises(PermissionDeniedError):
        admin.set_user_role(manager, manager.id, role=UserRole.USER)
    assert admin.list_users(manager, keyword="学生") == [student]
    assert admin.list_users(manager, keyword="_01") == [student]
    admin.set_user_active(manager, student.id, active=False)
    with pytest.raises(AuthenticationError):
        auth.current_user()
    with pytest.raises(AuthenticationError, match="停用"):
        auth.login(**CREDENTIALS)
    admin.set_user_active(manager, student.id, active=True)
    auth.login(**CREDENTIALS)
    admin.set_user_role(manager, student.id, role=UserRole.ADMIN)
    with pytest.raises(AuthenticationError):
        auth.current_user()
    promoted = auth.login(**CREDENTIALS)
    assert promoted.is_admin()
    assert len(admin.list_users(promoted)) == 2
    admin.set_user_role(manager, student.id, role=UserRole.USER)
    with pytest.raises(PermissionDeniedError):
        admin.list_users(promoted)
    assert not auth.login(**CREDENTIALS).is_admin()


def test_session_expiry(database):
    auth = AuthService(
        UserRepository(database), session_policy=SessionPolicy(ttl=timedelta(seconds=0))
    )
    auth.register(**CREDENTIALS, display_name="临时")
    auth.login(**CREDENTIALS)
    with pytest.raises(AuthenticationError):
        auth.current_user()
