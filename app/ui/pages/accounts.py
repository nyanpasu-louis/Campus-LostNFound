"""登录、首次设置、注册与改密界面。"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.exceptions import AppError, ValidationError
from app.core.logger import get_logger
from app.core.validators import validate_display_name, validate_password, validate_username
from app.models.user import User
from app.services.accounts import DEMO_ADMIN, DEMO_FINDER, DEMO_PASSWORD, DEMO_USER, Accounts
from app.ui.common.artwork import BrandMark
from app.ui.common.backdrop import FluentDialog
from app.ui.common.icons import icon
from app.ui.common.widgets import label, restyle
from app.ui.theme import MD, SM, XL, XXL


def role_name(user: User) -> str:
    return "管理员" if user.is_admin() else "普通用户"


class FeatureIcon(QLabel):
    def __init__(self, symbol):
        super().__init__()
        self.symbol = icon(symbol)
        self.setProperty("role", "featureIcon")
        self.setFixedSize(36, 36)

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            self.symbol.paint(painter, self.rect().adjusted(8, 8, -8, -8))


class PasswordField(QLineEdit):
    def __init__(self):
        super().__init__()
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.reveal = self.addAction(icon("eye"), QLineEdit.ActionPosition.TrailingPosition)
        self.reveal.setText("显示密码")
        self.reveal.setCheckable(True)
        self.reveal.toggled.connect(self._toggle)

    def _toggle(self, show: bool):
        if show:
            self.setFocus()
        self.setEchoMode(QLineEdit.EchoMode.Normal if show else QLineEdit.EchoMode.Password)
        self.reveal.setText("隐藏密码" if show else "显示密码")
        self.reveal.setIcon(icon("hide" if show else "eye"))

    def focusOutEvent(self, event):
        self.reveal.setChecked(False)
        super().focusOutEvent(event)


class _Task(QThread):
    """工作线程只执行服务调用，finished 后在主线程处理返回值。"""

    def __init__(self, parent: QWidget, work: Callable):
        super().__init__(parent)
        self.work = work
        self.value = None
        self.error = None

    def run(self) -> None:
        try:
            self.value = self.work()
        except AppError as exc:
            self.error = exc
        except Exception as exc:
            get_logger(__name__).error("账号任务失败，异常类型 %s", type(exc).__name__)
            self.error = AppError("操作失败，请检查本机数据和目录权限后重试。")
        finally:
            self.work = None


class TaskDialog(FluentDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.task = None
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("账号操作进度")
        self.progress.hide()
        self.message = label("", "secondary", wrap=True)
        self.message.setMinimumHeight(22)

    def notify(self, text: str, role: str = "secondary") -> None:
        self.message.setText(text)
        restyle(self.message, "role", role)

    def start_task(self, text: str, work: Callable, done: Callable) -> None:
        if self.task:
            return
        self.notify(text)
        self.progress.show()
        self.setEnabled(False)
        self.task = _Task(self, work)
        self._done = done
        self.task.finished.connect(self._finish)
        self.task.start()

    def _finish(self) -> None:
        task, self.task = self.task, None
        done, self._done = self._done, None
        self.setEnabled(True)
        self.progress.hide()
        self.notify("")
        task.deleteLater()
        if task.error:
            self.show_error(task.error)
        else:
            done(task.value)

    def show_error(self, error: AppError) -> None:
        self.notify(str(error), "error")

    def reject(self) -> None:
        if not self.task:
            super().reject()

    def closeEvent(self, event) -> None:
        if self.task:
            event.ignore()
        else:
            super().closeEvent(event)


class AccountDialog(TaskDialog):
    """登录窗口在切换账号时复用。改密窗口仅在工作台内打开。"""

    authenticated = Signal(object, object)

    def __init__(
        self,
        accounts: Accounts,
        *,
        demo: bool = False,
        user: User | None = None,
        load_workspace: Callable | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.accounts = accounts
        self.demo = demo
        self.user = user
        self.load_workspace = load_workspace
        self.setWindowTitle("校园寻物通 · 账号")
        root = QHBoxLayout(self)
        root.setContentsMargins(MD, MD, MD, MD)
        root.setSpacing(MD)
        if user is None:
            root.addWidget(self._aside())
        panel = QFrame()
        panel.setObjectName("loginPanel")
        panel.setMinimumWidth(390)
        root.addWidget(panel, 1)
        form = QVBoxLayout(panel)
        form.setContentsMargins(XXL, XL, XXL, XL)
        form.setSpacing(SM)
        form.addStretch()
        self.heading = label("", "title")
        self.subtitle = label("", "secondary", wrap=True)
        form.addWidget(self.heading)
        form.addWidget(self.subtitle)
        form.addSpacing(SM)
        self.fields = {}
        self.captions = {}
        for key, title, hint in (
            ("username", "用户名", "3–32 位字母、数字或下划线"),
            ("display_name", "昵称", "1–64 个字符"),
            ("current_password", "当前密码", "输入当前密码"),
            ("password", "密码", "8–128 位，不能全为空格"),
            ("confirm", "确认密码", "再次输入密码"),
        ):
            caption = label(title)
            if key in ("password", "current_password", "confirm"):
                edit = PasswordField()
            else:
                edit = QLineEdit()
            edit.setObjectName(key)
            edit.setAccessibleName(title)
            edit.setPlaceholderText(hint)
            caption.setBuddy(edit)
            self.fields[key] = edit
            self.captions[key] = caption
            form.addWidget(caption)
            form.addWidget(edit)
            edit.textChanged.connect(partial(self._edited, edit))
        form.addWidget(self.message)
        form.addWidget(self.progress)
        self.submit = QPushButton()
        self.submit.setProperty("role", "primary")
        self.submit.setDefault(True)
        self.submit.clicked.connect(self._submit)
        form.addWidget(self.submit)
        self.switch = QPushButton()
        self.switch.setProperty("role", "link")
        self.switch.setAutoDefault(False)
        self.switch.clicked.connect(self._switch)
        form.addWidget(self.switch)
        form.addStretch()
        if user:
            self.set_mode("change")
        else:
            self.set_mode("login")
            self.resize(788, 572)

    def _aside(self) -> QFrame:
        aside = QFrame()
        aside.setObjectName("accountAside")
        aside.setMinimumWidth(290)
        box = QVBoxLayout(aside)
        box.setContentsMargins(XL, XL, XL, XL)
        box.setSpacing(SM)
        center = Qt.AlignmentFlag.AlignHCenter
        box.addStretch()
        box.addWidget(BrandMark(96), 0, center)
        box.addSpacing(SM)
        box.addWidget(label("校园寻物通", "title"), 0, center)
        box.addWidget(label("Campus Lost & Found", "imprint"), 0, center)
        box.addSpacing(XXL)
        if self.demo:
            box.addWidget(label("演示模式", "badge"), 0, center)
            box.addSpacing(SM)
            box.addWidget(label("选择角色填入登录信息", "secondary"), 0, center)
            for name, username in (
                ("普通用户", DEMO_USER),
                ("拾得者", DEMO_FINDER),
                ("管理员", DEMO_ADMIN),
            ):
                symbol = "shield" if username == DEMO_ADMIN else "user"
                button = QPushButton(icon(symbol), f"  {name}   ·   {username}")
                button.setIconSize(QSize(18, 18))
                button.setProperty("role", "demo")
                button.setAutoDefault(False)
                button.clicked.connect(partial(self._fill, username))
                box.addWidget(button)
            box.addWidget(label(f"初始密码    {DEMO_PASSWORD}", "secondary"), 0, center)
        else:
            for symbol, title, detail in (
                ("search", "失物查询", "用描述或照片查找拾得记录"),
                ("plus", "拾得登记", "发布照片、拾得时间和地点"),
            ):
                row = QHBoxLayout()
                row.setSpacing(MD)
                row.addWidget(FeatureIcon(symbol))
                text = QVBoxLayout()
                text.setSpacing(2)
                text.addWidget(label(title, "section"))
                text.addWidget(label(detail, "secondary"))
                row.addLayout(text)
                box.addLayout(row)
                box.addSpacing(SM)
            footer = "账号和拾得档案保存在本机。"
        box.addStretch()
        if not self.demo:
            box.addWidget(label(footer, "secondary"), 0, center)
        return aside

    def _fill(self, username: str) -> None:
        self.set_mode("login")
        self.fields["username"].setText(username)
        self.fields["password"].setText(DEMO_PASSWORD)
        self.submit.setFocus()

    def _switch(self) -> None:
        if self.mode == "change":
            self.reject()
        else:
            self.set_mode("register" if self.mode == "login" else "login")

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        title, subtitle, submit, switch = {
            "login": ("账号登录", "登录后进入寻物工作台", "登录", "注册新账号"),
            "register": ("注册账号", "新账号的角色为普通用户", "注册", "返回登录"),
            "setup": ("创建本机管理员", "首次使用，请设置管理账号", "创建管理员", ""),
            "change": ("修改密码", "保存后请使用新密码重新登录", "保存新密码", "取消"),
        }[mode]
        self.heading.setText(title)
        self.subtitle.setText(subtitle)
        self.submit.setText(submit)
        self.switch.setText(switch)
        self.switch.setVisible(bool(switch))
        visible = {
            "username": mode != "change",
            "display_name": mode in ("setup", "register"),
            "current_password": mode == "change",
            "password": True,
            "confirm": mode != "login",
        }
        for key, field in self.fields.items():
            field.clear()
            if isinstance(field, PasswordField):
                field.reveal.setChecked(False)
            restyle(field, "invalid", False)
            field.setVisible(visible[key])
            self.captions[key].setVisible(visible[key])
        password_label = "新密码" if mode == "change" else "密码"
        self.captions["password"].setText(password_label)
        self.fields["password"].setAccessibleName(password_label)
        self.fields["password"].setPlaceholderText(
            "输入登录密码" if mode == "login" else "8–128 位，不能全为空白字符"
        )
        self.notify("")
        self.fields["current_password" if mode == "change" else "username"].setFocus()

    def _edited(self, edit: QLineEdit, _value: str) -> None:
        if edit.property("invalid"):
            restyle(edit, "invalid", False)
        if self.message.property("role") in ("error", "success"):
            self.notify("")

    def show_error(self, error: AppError) -> None:
        super().show_error(error)
        field = self.fields.get(error.details.get("field"))
        if self.mode == "login" and field is None:
            field = self.fields["password"]
        if field and not field.isHidden():
            restyle(field, "invalid", True)
            field.setFocus()
            field.selectAll()

    def _submit(self) -> None:
        if self.task:
            return
        for field in self.fields.values():
            if isinstance(field, PasswordField):
                field.reveal.setChecked(False)
        mode = self.mode
        data = {key: field.text() for key, field in self.fields.items()}
        for field in self.fields.values():
            restyle(field, "invalid", False)
        try:
            if mode != "change":
                validate_username(data["username"])
            if mode in ("register", "setup"):
                validate_display_name(data["display_name"])
            if mode == "change":
                try:
                    validate_password(data["current_password"])
                except ValidationError as exc:
                    raise ValidationError(
                        f"当前{exc}", details={"field": "current_password"}
                    ) from exc
            validate_password(data["password"])
            if mode != "login" and data["confirm"] != data["password"]:
                raise ValidationError("两次输入的密码不一致", details={"field": "confirm"})
        except ValidationError as exc:
            self.show_error(exc)
            return
        auth = self.accounts.auth
        creds = dict(username=data["username"], password=data["password"])
        if mode == "login":
            load = self.load_workspace

            def login():
                user = auth.login(**creds)
                try:
                    return user, load() if load else None
                except Exception:
                    auth.logout()
                    raise

            self.start_task("正在验证账号并加载工作台…", login, self._logged_in)
        elif mode == "change":
            self.start_task(
                "正在更新密码…",
                lambda: auth.change_password(
                    auth.current_user(),
                    current_password=data["current_password"],
                    new_password=data["password"],
                ),
                lambda _: self.accept(),
            )
        else:
            create = auth.setup_admin if mode == "setup" else auth.register
            self.start_task(
                "正在创建账号…",
                partial(create, **creds, display_name=data["display_name"]),
                self._registered,
            )

    def _registered(self, user: User) -> None:
        self.set_mode("login")
        self.fields["username"].setText(user.username)
        self.fields["password"].setFocus()
        self.notify(f"{role_name(user)}账号已创建，请登录。", "success")

    def _logged_in(self, result) -> None:
        self.fields["password"].clear()
        self.authenticated.emit(*result)
