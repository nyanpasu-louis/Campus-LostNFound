"""用真实 Qt 控件、线程和临时 SQLite 库演示账号流程。"""

import time

import pytest
from app.core.config import load_config
from app.core.exceptions import AuthenticationError, ValidationError
from app.services.accounts import DEMO_PASSWORD, Accounts


@pytest.fixture
def desktop_factory(tmp_path, config_file, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from app.ui.pyside_app import Desktop, PaperTheme

    app = widgets.QApplication.instance() or widgets.QApplication([])
    config = load_config(
        config_file,
        env={
            "CAMPUS_LOST_FOUND_DATA_DIR": str(tmp_path),
            "CAMPUS_LOST_FOUND_MODEL_DIR": str(tmp_path / "models"),
        },
    )
    theme = PaperTheme(app)
    theme.apply()
    opened = []

    def create(demo):
        desktop = Desktop(config, theme, demo=demo)
        desktop.login.show()
        opened.append(desktop)
        wait_for_task(desktop.login)
        return desktop

    yield create
    for desktop in opened:
        wait_for_task(desktop.login)
        desktop.login.close()
        if desktop.window:
            desktop.window.close()
    app.processEvents()


def wait_for_task(dialog):
    from PySide6.QtWidgets import QApplication

    deadline = time.monotonic() + 15
    while dialog.task and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    assert dialog.task is None
    assert dialog.isEnabled() and not dialog.progress.isVisible()


def fill(dialog, **values):
    for name, value in values.items():
        dialog.fields[name].setText(value)


def submit(dialog):
    dialog.submit.click()
    assert dialog.task and dialog.progress.isVisible()
    assert not dialog.submit.isEnabled()
    wait_for_task(dialog)


def test_desktop_setup_register_and_password(desktop_factory, monkeypatch):
    from app.ui.pages.accounts import AccountDialog
    from PySide6.QtWidgets import QLineEdit

    desktop = desktop_factory(False)
    login = desktop.login
    assert login.mode == "setup" and not login.switch.isVisible()
    assert login.fields["password"].echoMode() == QLineEdit.EchoMode.Password
    fill(login, username="owner", password="owner1234", confirm="owner1234", display_name="站长")
    submit(login)
    assert login.mode == "login" and not login.fields["password"].text()
    login.switch.click()
    assert login.mode == "register"
    login.submit.click()
    assert login.fields["username"].property("invalid")
    fill(login, username="normal", display_name="同学", password="student01", confirm="other")
    login.submit.click()
    assert "不一致" in login.message.text()
    fill(login, confirm="student01")
    submit(login)
    submit_after_registration = login.fields["username"].text()
    assert submit_after_registration == "normal"
    fill(login, password="student01")
    submit(login)
    assert desktop.window.admin_button is None

    def change(dialog):
        dialog.show()
        fill(dialog, current_password="student01", password="new pass1", confirm="new pass1")
        submit(dialog)
        return dialog.result()

    monkeypatch.setattr(AccountDialog, "exec", change)
    desktop.window.password_action.trigger()
    assert desktop.window is None and login.isVisible()
    assert "已修改" in login.message.text()
    fill(login, username="normal", password="student01")
    submit(login)
    assert "错误" in login.message.text() and desktop.window is None
    fill(login, password="new pass1")
    submit(login)
    assert desktop.window.user.username == "normal"
    desktop.window.logout_action.trigger()
    reopened = desktop_factory(False)
    assert reopened.login.mode == "login"
    assert not reopened.accounts.auth.authenticate(
        username="normal", password="new pass1"
    ).is_admin()


def test_demo_permissions_and_publishing(desktop_factory, monkeypatch, project_root, tmp_path):
    from app.ui.common.widgets import ActionDialog
    from app.ui.pages.user_admin import UserAdminDialog
    from app.utils.time_utils import utc_now
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton

    desktop = desktop_factory(True)
    login = desktop.login
    finder_button = next(
        button for button in login.findChildren(QPushButton) if "finder" in button.text()
    )
    finder_button.click()
    assert login.fields["username"].text() == "finder"
    assert login.fields["password"].text() == DEMO_PASSWORD

    def sign_in(name):
        next(b for b in login.findChildren(QPushButton) if name in b.text()).click()
        assert login.fields["password"].text() == DEMO_PASSWORD
        QTest.keyClick(login.fields["password"], Qt.Key.Key_Return)
        wait_for_task(login)

    sign_in("student")
    window = desktop.window
    assert window.admin_button is None
    assert window.backup_button is None
    assert window.runtime.actor.id == window.user.id
    record = dict(
        title="雨伞",
        description="黑色折叠伞",
        image_path=project_root / "tests" / "fixtures" / "matching" / "umbrella.jpg",
        found_at=utc_now(),
        location="教学楼",
    )
    runtime = window.runtime
    with pytest.raises(ValidationError):
        runtime.publish_found_item(**{**record, "title": "长" * 101})
    assert len(runtime.store.list_records()) == len(runtime.manifest["items"])
    item = runtime.publish_found_item(**record)
    assert item.finder_id == window.user.id
    window.description.setPlainText("仅本次查询")
    window.logout_action.trigger()
    with pytest.raises(AuthenticationError):
        runtime.publish_found_item(**record)
    sign_in("admin")
    window = desktop.window
    assert window.admin_button.isVisible() and not window.description.toPlainText()
    assert window.backup_button.isVisible()
    assert window.runtime.found_items[-1].finder_id == item.finder_id
    backup_path = tmp_path / "admin-backup.db"
    backup_messages = []
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(backup_path), "SQLite 数据库 (*.db)"),
    )
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *args: backup_messages.append(args),
    )
    window.backup_button.click()
    assert backup_path.is_file()
    assert backup_messages and backup_messages[0][1] == "数据库已备份"
    run_dialog = ActionDialog.exec

    def confirm(dialog):
        QTimer.singleShot(0, dialog.confirm.click)
        return run_dialog(dialog)

    monkeypatch.setattr(ActionDialog, "exec", confirm)

    def manage(dialog):
        dialog.show()
        wait_for_task(dialog)
        assert dialog.table.rowCount() == 3
        dialog.table.selectRow(0)
        assert not dialog.toggle.isEnabled()
        dialog.search.setText("student")
        QTest.keyClick(dialog.search, Qt.Key.Key_Return)
        wait_for_task(dialog)
        assert dialog.table.rowCount() == 1 and dialog.toggle.isEnabled()
        dialog.toggle.click()
        wait_for_task(dialog)
        assert dialog.table.item(0, 3).text() == "已停用"
        dialog.close()

    monkeypatch.setattr(UserAdminDialog, "exec", manage)
    window.admin_button.click()
    window.logout_action.trigger()
    sign_in("student")
    assert desktop.window is None and "已停用" in login.message.text()
    sign_in("admin")
    panel = UserAdminDialog(desktop.accounts, desktop.window.user)
    panel.show()
    wait_for_task(panel)
    panel.toggle.click()
    wait_for_task(panel)
    panel.change_role.click()
    wait_for_task(panel)
    assert panel.table.item(1, 2).text() == "管理员"
    panel.close()
    desktop.window.logout_action.trigger()
    sign_in("student")
    assert desktop.window.admin_button.isVisible()


def test_claim_submission_feedback_and_admin_global_views(desktop_factory, monkeypatch):
    from app.models.matching import MatchCandidate, MatchQuery, MatchResult, ScoreBreakdown
    from app.ui.pages.claim_center import ClaimCenterDialog, QueryHistoryDialog
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox, QPushButton

    desktop = desktop_factory(True)
    login = desktop.login

    def sign_in(name):
        next(button for button in login.findChildren(QPushButton) if name in button.text()).click()
        assert login.fields["password"].text() == DEMO_PASSWORD
        QTest.keyClick(login.fields["password"], Qt.Key.Key_Return)
        wait_for_task(login)

    sign_in("student")
    window = desktop.window
    student = window.user
    finder = window.accounts.auth.authenticate(username="finder", password=DEMO_PASSWORD)
    found = window.runtime.found_items[0]
    lost = window.runtime.lost_items.publish(
        student,
        title="丢失黑色鼠标",
        raw_description="黑色无线鼠标，底部贴了白色标签",
        location="图书馆一层",
    )
    window.runtime.lost_items.publish(
        finder,
        title="丢失蓝色水杯",
        raw_description="蓝色塑料水杯",
        location="教学楼",
    )

    window._show_result(
        MatchResult(
            query=MatchQuery(lost_item_id=lost.id, raw_text=lost.raw_description),
            candidates=(
                MatchCandidate(
                    found_item_id=int(found.id),
                    final_score=0.9,
                    breakdown=ScoreBreakdown(final_score=0.9),
                    explanation=("测试候选",),
                ),
            ),
        )
    )
    window.results.setCurrentRow(0)
    window._show_candidate(0)
    assert window.claim_button.isVisible() and window.claim_button.isEnabled()

    monkeypatch.setattr(
        QInputDialog,
        "getMultiLineText",
        lambda *args, **kwargs: ("鼠标侧面有划痕", True),
    )
    confirmations = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda parent, title, message: confirmations.append((title, message)),
    )
    window.claim_button.click()
    claims = window.runtime.claims.list_mine(student)
    assert len(claims) == 1
    assert "认领申请已提交" in confirmations[0][0]
    assert f"#{claims[0].id}" in confirmations[0][1]
    assert window.claim_button.text() == "已提交认领申请"
    assert not window.claim_button.isEnabled()

    window.logout_action.trigger()
    sign_in("finder")
    finder_window = desktop.window
    assert finder_window.notifications_button.text() == "消息 · 1"
    from app.ui.pages.notifications import NotificationCenterDialog

    inbox = NotificationCenterDialog(
        finder_window.runtime,
        finder_window.user,
        finder_window.theme,
        finder_window,
    )
    assert inbox.list.count() == 1
    assert "收到新的认领申请" in inbox.list.item(0).text()
    assert inbox.open_claim_button.isEnabled()
    inbox.open_claim_button.click()
    assert inbox.result() == QDialog.DialogCode.Accepted
    assert inbox.selected_claim_id == claims[0].id
    assert finder_window.runtime.notifications.count_unread(finder_window.user) == 0
    focused_claims = ClaimCenterDialog(
        finder_window.runtime,
        finder_window.user,
        finder_window.theme,
        finder_window,
        focus_claim_id=inbox.selected_claim_id,
    )
    assert focused_claims.tabs.tabText(focused_claims.tabs.currentIndex()) == "我收到的"
    assert focused_claims._selected("received").id == claims[0].id
    focused_claims.close()

    routed_claims = []
    monkeypatch.setattr(
        NotificationCenterDialog,
        "exec",
        lambda dialog: (
            setattr(dialog, "selected_claim_id", claims[0].id)
            or QDialog.DialogCode.Accepted
        ),
    )

    def open_focused_claim(dialog):
        routed_claims.append(
            (dialog.tabs.tabText(dialog.tabs.currentIndex()), dialog._selected("received").id)
        )
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ClaimCenterDialog, "exec", open_focused_claim)
    finder_window._open_notifications()
    assert routed_claims == [("我收到的", claims[0].id)]
    finder_window._refresh_notification_count()
    assert finder_window.notifications_button.text() == "消息"
    from app.models.notification import Notification

    assert finder_window.user.id is not None
    finder_window.runtime.notification_repository.add(
        Notification(
            recipient_id=finder_window.user.id,
            title="新的状态提醒",
            message="消息计数可以自动更新。",
        )
    )
    finder_window.notification_timer.setInterval(10)
    QTest.qWait(30)
    assert finder_window.notifications_button.text() == "消息 · 1"
    inbox.close()

    finder_window.logout_action.trigger()
    sign_in("admin")
    admin_window = desktop.window
    admin = admin_window.user
    claim_center = ClaimCenterDialog(
        admin_window.runtime, admin, admin_window.theme, admin_window
    )
    all_claims = claim_center._pages["all"]["list"]
    assert all_claims.count() == 1
    assert "林同学" in all_claims.item(0).text()
    assert claim_center.tabs.tabText(0) == "全部申请"

    history = QueryHistoryDialog(admin_window.runtime, admin, admin_window)
    assert len(history._queries) == 2
    assert history.list.count() == 2
    assert any("林同学" in history.list.item(row).text() for row in range(history.list.count()))
    assert any("拾得者小林" in history.list.item(row).text() for row in range(history.list.count()))
    claim_center.close()
    history.close()


def test_modern_controls_and_responsive_archive(desktop_factory):
    from app.ui.common.widgets import ActionDialog
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QCalendarWidget, QLineEdit

    desktop = desktop_factory(True)
    login = desktop.login
    login._fill("admin")
    field = login.fields["password"]
    field.reveal.trigger()
    assert field.echoMode() == QLineEdit.EchoMode.Normal
    login.fields["username"].setFocus()
    QApplication.processEvents()
    assert field.echoMode() == QLineEdit.EchoMode.Password
    submit(login)
    window = desktop.window
    menu_font = window.account_button.menu().font()
    assert menu_font.families() == window.account_button.font().families()
    assert menu_font.pixelSize() == window.account_button.font().pixelSize()
    window.resize(780, 590)
    window.match_button.click()
    assert window.query_hint.property("role") == "error"
    window._load_sample()
    assert window.query_hint.property("role") == "secondary"
    calendar = window.date.calendarWidget()
    assert calendar.verticalHeaderFormat() == QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
    assert calendar.locale().name() == "zh_CN"
    window.archive_action.trigger()
    QApplication.processEvents()
    assert window.archive_dock.isVisible() and not window.query_page.isVisible()
    window.resize(1200, 800)
    QApplication.processEvents()
    assert window.archive_dock.isVisible() and window.query_page.isVisible()
    window.resize(780, 590)
    QApplication.processEvents()
    window.archive_action.trigger()
    assert window.query_page.isVisible() and "保温壶" in window.description.toPlainText()
    dialog = ActionDialog(window, "停用账号", "确认停用？", action="停用账号")
    dialog.show()
    QApplication.processEvents()
    assert dialog.cancel.isDefault() and dialog.cancel.hasFocus()
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    assert dialog.result() == ActionDialog.DialogCode.Rejected


def test_admin_backup_and_restore_buttons(desktop_factory, monkeypatch, tmp_path):
    from app.ui.common.widgets import ActionDialog
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    desktop = desktop_factory(True)
    login = desktop.login
    login._fill("admin")
    submit(login)
    window = desktop.window
    assert window.backup_button is not None and window.backup_button.isVisible()
    assert window.restore_button is not None and window.restore_button.isVisible()

    backup_path = tmp_path / "before-testing.db"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(backup_path), "SQLite 数据库 (*.db)"),
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    window.backup_button.click()
    assert backup_path.is_file()

    desktop.accounts.auth.register(
        username="aftertest",
        display_name="测试后新账号",
        password="temporary1",
    )
    assert desktop.accounts.auth.authenticate(
        username="aftertest", password="temporary1"
    ).username == "aftertest"

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: (str(backup_path), "SQLite 数据库 (*.db)"),
    )

    def confirm(dialog):
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(ActionDialog, "exec", confirm)
    window.restore_button.click()
    assert desktop.window is None and login.isVisible()
    with pytest.raises(AuthenticationError):
        desktop.accounts.auth.authenticate(username="aftertest", password="temporary1")
    assert desktop.accounts.auth.authenticate(
        username="admin", password=DEMO_PASSWORD
    ).is_admin()


def test_demo_cli_isolated(tmp_path, config_file, monkeypatch):
    import main
    from app.ui.adapters.pyside_adapter import PySide6Adapter

    real = tmp_path / "real.db"
    monkeypatch.setenv("CAMPUS_LOST_FOUND_DATABASE_FILE", str(real))
    captured = []

    def run(adapter, *, demo):
        assert demo
        path = adapter.config.resolved_paths().database_file
        assert path != real
        Accounts.open(path).seed_demo()
        captured.append(path)
        return 0

    monkeypatch.setattr(PySide6Adapter, "run", run)
    assert main.main(["--config", str(config_file), "--demo"]) == 0
    assert captured and not captured[0].exists() and not real.exists()
