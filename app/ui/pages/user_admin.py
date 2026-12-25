"""管理员账号列表与授权操作。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.core.exceptions import AppError
from app.models.user import User, UserRole
from app.services.accounts import Accounts
from app.ui.common.icons import icon
from app.ui.common.widgets import ActionDialog, label, restyle
from app.ui.pages.accounts import TaskDialog, role_name
from app.ui.theme import MD, XL


class UserAdminDialog(TaskDialog):
    PAGE_SIZE = 20

    def __init__(self, accounts: Accounts, user: User, parent=None):
        super().__init__(parent)
        self.accounts = accounts
        self.user = user
        self.rows = []
        self.offset = 0
        self.keyword = ""
        self.setWindowTitle("校园寻物通 · 账号权限管理")
        self.resize(720, 508)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(XL, XL, XL, XL)
        layout.setSpacing(MD)
        head = QHBoxLayout()
        head.addWidget(label("账号权限管理", "heading"))
        head.addStretch()
        self.role_filter = QComboBox()
        self.role_filter.setAccessibleName("按角色筛选")
        self.role_filter.addItem("全部角色", None)
        self.role_filter.addItem("管理员", UserRole.ADMIN.value)
        self.role_filter.addItem("普通用户", UserRole.USER.value)
        self.role_filter.currentIndexChanged.connect(self._search)
        head.addWidget(self.role_filter)
        self.search = QLineEdit()
        self.search.setAccessibleName("搜索用户名或昵称")
        self.search.setPlaceholderText("用户名或昵称")
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(self._search)
        head.addWidget(self.search)
        query = QPushButton(icon("search"), "查询")
        query.clicked.connect(self._search)
        head.addWidget(query)
        layout.addLayout(head)
        self.access = label("", "secondary", wrap=True)
        layout.addWidget(self.access)
        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName("账号权限管理列表")
        self.table.setHorizontalHeaderLabels(["用户名", "昵称", "角色", "状态"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setMouseTracking(True)
        self.table.itemSelectionChanged.connect(self._selection)
        layout.addWidget(self.table)
        layout.addWidget(self.progress)
        layout.addWidget(self.message)
        footer = QHBoxLayout()
        self.prev = QPushButton(icon("left"), "上一页")
        self.prev.clicked.connect(lambda: self.refresh(self.offset - self.PAGE_SIZE))
        self.next = QPushButton(icon("right"), "下一页")
        self.next.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.next.clicked.connect(lambda: self.refresh(self.offset + self.PAGE_SIZE))
        self.page = label("", "secondary")
        footer.addWidget(self.prev)
        footer.addWidget(self.page)
        footer.addWidget(self.next)
        footer.addStretch()
        self.change_role = QPushButton(icon("shield"), "更改角色")
        self.change_role.clicked.connect(lambda: self._change(role=True))
        self.toggle = QPushButton("停用账号")
        self.toggle.clicked.connect(lambda: self._change(role=False))
        footer.addWidget(self.change_role)
        footer.addWidget(self.toggle)
        layout.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self._search()

    def _search(self):
        self.keyword = self.search.text().strip()
        self.refresh(0)

    def show_error(self, error: AppError) -> None:
        self._populate([], 0, None, "")
        super().show_error(error)

    def refresh(self, offset: int, *, select_id=None, message=""):
        keyword = self.keyword
        selected_role = self.role_filter.currentData()
        role = UserRole(selected_role) if selected_role else None
        auth, admin = self.accounts.auth, self.accounts.admin
        self.start_task(
            "正在读取账号…",
            lambda: admin.list_users(
                auth.current_user(), keyword=keyword, role=role,
                limit=self.PAGE_SIZE + 1, offset=offset,
            ),
            lambda rows: self._populate(rows, offset, select_id, message),
        )

    def _populate(self, rows, offset, select_id, message):
        self.offset = offset
        self.table.setRowCount(0)
        self.rows = rows[: self.PAGE_SIZE]
        self.table.setRowCount(len(self.rows))
        selected = None
        for index, user in enumerate(self.rows):
            own = user.id == self.user.id
            if user.id == select_id or (selected is None and not own):
                selected = index
            columns = (
                user.username + ("（我）" if own else ""),
                user.display_name,
                role_name(user),
                "正常" if user.is_active else "已停用",
            )
            for col, value in enumerate(columns):
                cell = QTableWidgetItem(value)
                self.table.setItem(index, col, cell)
        self.page.setText(f"第 {offset // self.PAGE_SIZE + 1} 页")
        self.prev.setEnabled(offset > 0)
        self.next.setEnabled(len(rows) > self.PAGE_SIZE)
        if self.rows:
            self.table.selectRow(selected or 0)
        self._selection()
        if message:
            self.notify(message, "success")
        elif not self.rows:
            self.notify("未找到相关账号。")
        else:
            self.notify("不能修改自己的角色或启用状态。")

    def _target(self):
        selected = self.table.selectionModel().selectedRows()
        return self.rows[selected[0].row()] if selected else None

    def _selection(self):
        target = self._target()
        allowed = target is not None and target.id != self.user.id
        if not target:
            self.access.setText("选择账号查看权限。")
        elif not target.is_active:
            self.access.setText("该账号已停用，恢复后可以使用原有角色的权限。")
        elif target.is_admin():
            self.access.setText("管理员可配置云端 API、管理账号与记录、处理申诉及备份恢复。")
        else:
            self.access.setText("普通用户可发布、查询、管理本人的记录及处理相关认领。")
        self.toggle.setEnabled(allowed)
        self.change_role.setEnabled(allowed)
        if target:
            self.toggle.setText("停用账号" if target.is_active else "恢复账号")
            restyle(self.toggle, "role", "danger" if target.is_active else "primary")
            self.change_role.setText("设为普通用户" if target.is_admin() else "设为管理员")

    def _change(self, *, role: bool):
        target = self._target()
        if not target or self.task or target.id == self.user.id:
            return
        action = self.change_role.text() if role else self.toggle.text()
        if role:
            text = f"确认将 {target.username} {action}？更改后，该用户需要重新登录。"
        elif target.is_active:
            text = f"停用后，{target.username} 将无法登录。已发布的拾得记录会保留。"
        else:
            text = f"恢复后，{target.username} 可以使用原密码重新登录。"
        dialog = ActionDialog(self, action, text, action=action)
        if dialog.exec() != ActionDialog.DialogCode.Accepted:
            return
        auth, admin = self.accounts.auth, self.accounts.admin

        def update():
            actor = auth.current_user()
            if role:
                new_role = UserRole.USER if target.is_admin() else UserRole.ADMIN
                return admin.set_user_role(actor, target.id, role=new_role)
            return admin.set_user_active(actor, target.id, active=not target.is_active)

        self.start_task(
            "正在保存更改…",
            update,
            lambda user: self.refresh(
                self.offset, select_id=user.id, message=f"已更新 {user.username} 的账号信息。"
            ),
        )
