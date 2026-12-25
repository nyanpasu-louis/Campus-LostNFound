"""失主认领、拾得者处理和管理员申诉复核界面。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.exceptions import AppError
from app.models.claim import AppealStatus, Claim, ClaimStatus
from app.models.user import User
from app.ui.common.backdrop import FluentDialog
from app.ui.common.widgets import ActionDialog, label, restyle
from app.ui.theme import LG, MD, SM, XL, FluentTheme

if TYPE_CHECKING:
    from app.ui.validation_matching import ValidationMatchingRuntime


_CLAIM_STATUS = {
    ClaimStatus.PENDING_REVIEW: "等待拾得者处理",
    ClaimStatus.APPROVED: "已同意，等待交还",
    ClaimStatus.REJECTED: "未通过",
    ClaimStatus.COMPLETED: "已交还并归档",
    ClaimStatus.CANCELLED: "已取消",
}
_APPEAL_STATUS = {
    AppealStatus.NONE: "未申请复核",
    AppealStatus.PENDING: "等待管理员复核",
    AppealStatus.APPROVED: "管理员复核通过",
    AppealStatus.REJECTED: "管理员复核未通过",
}


def _when(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value is not None else "—"


class ClaimCenterDialog(FluentDialog):
    """查看本人申请、处理收到的申请，以及处理管理员申诉。"""

    def __init__(
        self,
        runtime: ValidationMatchingRuntime,
        user: User,
        theme: FluentTheme,
        parent: QWidget | None = None,
        focus_claim_id: int | None = None,
    ) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.user = user
        self.theme = theme
        self._rows: dict[str, list[Claim]] = {}
        self._pages: dict[str, dict[str, object]] = {}
        self.setWindowTitle("认领申请")
        self.resize(820, 560)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(XL, LG, XL, LG)
        outer.setSpacing(MD)
        outer.addWidget(label("认领申请", "heading"))
        outer.addWidget(
            label("普通认领由拾得者处理。被拒绝的申请可以提交管理员复核。", "secondary", wrap=True)
        )
        self.tabs = QTabWidget()
        if user.is_admin():
            self.tabs.addTab(self._build_page("all"), "全部申请")
        self.tabs.addTab(self._build_page("mine"), "我提交的")
        self.tabs.addTab(self._build_page("received"), "我收到的")
        if user.is_admin():
            self.tabs.addTab(self._build_page("appeals"), "管理员申诉")
        outer.addWidget(self.tabs, 1)
        self.message = label("", "secondary", wrap=True)
        outer.addWidget(self.message)
        footer = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        footer.rejected.connect(self.reject)
        footer.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        outer.addWidget(footer)
        self.refresh_all()
        if focus_claim_id is not None:
            self._focus_claim(focus_claim_id)

    def _build_page(self, key: str) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, MD, 0, 0)
        layout.setSpacing(MD)
        listing = QListWidget()
        listing.setAccessibleName({
            "all": "全部认领申请",
            "mine": "我提交的认领申请",
            "received": "我收到的认领申请",
            "appeals": "等待管理员复核的申诉",
        }[key])
        listing.setMinimumWidth(300)
        detail = QPlainTextEdit()
        detail.setReadOnly(True)
        detail.setAccessibleName("认领申请详情")
        detail.setMinimumWidth(300)
        detail.setFont(self.theme.numeric_font(13))
        right = QVBoxLayout()
        right.setSpacing(SM)
        right.addWidget(detail, 1)
        button_row = QHBoxLayout()
        controls: dict[str, QPushButton] = {}
        labels = {
            "all": (),
            "mine": ("取消申请", "申请管理员复核"),
            "received": ("同意认领", "拒绝认领", "确认已交还"),
            "appeals": ("复核通过", "维持拒绝"),
        }[key]
        for index, text in enumerate(labels):
            button = QPushButton(text)
            if index == 0:
                button.setProperty("role", "primary")
            button.setEnabled(False)
            button_row.addWidget(button)
            controls[str(index)] = button
        right.addLayout(button_row)
        layout.addWidget(listing, 1)
        layout.addLayout(right, 1)
        self._pages[key] = {
            "widget": page,
            "list": listing,
            "detail": detail,
            "buttons": controls,
        }
        listing.currentRowChanged.connect(
            lambda row, page_key=key: self._selection_changed(page_key, row)
        )
        if key == "mine":
            controls["0"].clicked.connect(lambda: self._cancel())
            controls["1"].clicked.connect(lambda: self._appeal())
        elif key == "received":
            controls["0"].clicked.connect(lambda: self._review(True))
            controls["1"].clicked.connect(lambda: self._review(False))
            controls["2"].clicked.connect(lambda: self._complete())
        elif key == "appeals":
            controls["0"].clicked.connect(lambda: self._resolve_appeal(True))
            controls["1"].clicked.connect(lambda: self._resolve_appeal(False))
        return page

    def refresh_all(self) -> None:
        if self.user.is_admin():
            self._refresh("all")
        self._refresh("mine")
        self._refresh("received")
        if self.user.is_admin():
            self._refresh("appeals")

    def _focus_claim(self, claim_id: int) -> None:
        keys = ("all", "mine", "received", "appeals") if self.user.is_admin() else (
            "mine",
            "received",
        )
        for key in keys:
            claim = next(
                (item for item in self._rows.get(key, []) if item.id == claim_id),
                None,
            )
            if claim is None:
                continue
            page = self._pages[key]
            widget = page["widget"]
            listing = page["list"]
            assert isinstance(widget, QWidget)
            assert isinstance(listing, QListWidget)
            self.tabs.setCurrentIndex(self.tabs.indexOf(widget))
            for row in range(listing.count()):
                if listing.item(row).data(Qt.ItemDataRole.UserRole) == claim_id:
                    listing.setCurrentRow(row)
                    return

    def _refresh(self, key: str) -> None:
        if self.user.id is None:
            return
        if key == "all":
            rows = self.runtime.claims.list_all(self.user, limit=500)
        elif key == "mine":
            rows = self.runtime.claims.list_mine(self.user)
        elif key == "received":
            rows = self.runtime.claims.list_received(self.user)
        else:
            rows = self.runtime.claims.list_pending_appeals(self.user)
        self._rows[key] = rows
        page = self._pages[key]
        listing = page["list"]
        assert isinstance(listing, QListWidget)
        listing.clear()
        for claim in rows:
            found = self.runtime.found_repository.get_by_id(claim.found_item_id)
            title = found.title if found is not None else f"拾得记录 #{claim.found_item_id}"
            claimant = self.runtime.users.get_by_id(claim.claimant_id)
            claimant_name = (
                claimant.display_name if claimant is not None else f"用户 #{claim.claimant_id}"
            )
            status = _CLAIM_STATUS[claim.status]
            if claim.appeal_status != AppealStatus.NONE:
                status += f" · {_APPEAL_STATUS[claim.appeal_status]}"
            prefix = f"{claimant_name} → " if key == "all" else ""
            row = QListWidgetItem(f"{prefix}{title}  ·  {status}")
            row.setData(Qt.ItemDataRole.UserRole, claim.id)
            listing.addItem(row)
        if rows:
            listing.setCurrentRow(0)
        else:
            self._selection_changed(key, -1)

    def _selected(self, key: str) -> Claim | None:
        page = self._pages[key]
        listing = page["list"]
        assert isinstance(listing, QListWidget)
        current = listing.currentItem()
        if current is None:
            return None
        claim_id = current.data(Qt.ItemDataRole.UserRole)
        return next((claim for claim in self._rows.get(key, []) if claim.id == claim_id), None)

    def _selection_changed(self, key: str, row: int) -> None:
        del row
        page = self._pages[key]
        detail = page["detail"]
        buttons = page["buttons"]
        assert isinstance(detail, QPlainTextEdit)
        assert isinstance(buttons, dict)
        claim = self._selected(key)
        if claim is None:
            detail.clear()
            for button in buttons.values():
                button.setEnabled(False)
            return
        lost = self.runtime.lost_repository.get_by_id(claim.lost_item_id)
        found = self.runtime.found_repository.get_by_id(claim.found_item_id)
        claimant = self.runtime.users.get_by_id(claim.claimant_id)
        finder = self.runtime.users.get_by_id(found.finder_id) if found is not None else None
        lines = [
            f"认领状态  {_CLAIM_STATUS[claim.status]}",
            f"管理员复核  {_APPEAL_STATUS[claim.appeal_status]}",
            f"失物查询  {lost.title if lost else f'#{claim.lost_item_id}'}",
            f"拾得物品  {found.title if found else f'#{claim.found_item_id}'}",
            f"失主  {claimant.display_name if claimant else f'用户 #{claim.claimant_id}'}",
            f"拾得者  {finder.display_name if finder else '—'}",
            f"提交时间  {_when(claim.created_at)}",
            f"认领说明  {claim.message or '未填写'}",
        ]
        if claim.review_note:
            lines.append(f"拾得者审核备注  {claim.review_note}")
        if claim.appeal_message:
            lines.append(f"申诉说明  {claim.appeal_message}")
        if claim.appeal_note:
            lines.append(f"管理员复核备注  {claim.appeal_note}")
        detail.setPlainText("\n".join(lines))

        if key == "mine":
            buttons["0"].setEnabled(
                claim.status in (ClaimStatus.PENDING_REVIEW, ClaimStatus.APPROVED)
            )
            buttons["1"].setEnabled(
                lost is not None and found is not None
                and claim.status == ClaimStatus.REJECTED
                and claim.appeal_status == AppealStatus.NONE
            )
        elif key == "received":
            buttons["0"].setEnabled(claim.status == ClaimStatus.PENDING_REVIEW)
            buttons["1"].setEnabled(claim.status == ClaimStatus.PENDING_REVIEW)
            buttons["2"].setEnabled(claim.status == ClaimStatus.APPROVED)
        elif key == "appeals":
            pending = claim.appeal_status == AppealStatus.PENDING
            buttons["0"].setEnabled(pending)
            buttons["1"].setEnabled(pending)

    def _input(self, title: str, prompt: str) -> str | None:
        value, accepted = QInputDialog.getMultiLineText(self, title, prompt)
        return value.strip() if accepted else None

    def _confirm(self, title: str, prompt: str, action: str) -> bool:
        dialog = ActionDialog(self, title, prompt, action=action)
        return dialog.exec() == ActionDialog.DialogCode.Accepted

    def _run(self, action) -> None:
        try:
            action()
        except AppError as exc:
            self.message.setText(str(exc))
            restyle(self.message, "role", "error")
            return
        self.message.setText("操作已保存。")
        restyle(self.message, "role", "success")
        self.refresh_all()

    def _cancel(self) -> None:
        claim = self._selected("mine")
        if claim is not None and self._confirm("取消认领", "确认取消这条认领申请吗？", "取消申请"):
            self._run(lambda: self.runtime.claims.cancel(self.user, int(claim.id)))

    def _appeal(self) -> None:
        claim = self._selected("mine")
        if claim is None:
            return
        message = self._input("申请管理员复核", "请说明你认为需要重新核对的原因。")
        if message:
            self._run(
                lambda: self.runtime.claims.request_admin_review(
                    self.user,
                    int(claim.id),
                    message=message,
                )
            )

    def _review(self, approved: bool) -> None:
        claim = self._selected("received")
        if claim is None:
            return
        note = ""
        if not approved:
            note = self._input("拒绝认领", "填写审核备注，帮助失主了解原因。")
            if note is None:
                return
        action_name = "同意认领" if approved else "拒绝认领"
        if not self._confirm(action_name, "确认处理这条认领申请吗？", action_name):
            return
        self._run(
            lambda: self.runtime.claims.review(
                self.user,
                int(claim.id),
                approved=approved,
                note=note,
            )
        )

    def _complete(self) -> None:
        claim = self._selected("received")
        if claim is None:
            return
        if self._confirm("确认交还", "请在线下完成交接后再确认。", "确认已交还"):
            self._run(lambda: self.runtime.claims.complete_handover(self.user, int(claim.id)))

    def _resolve_appeal(self, approved: bool) -> None:
        claim = self._selected("appeals")
        if claim is None:
            return
        note = self._input(
            "管理员复核",
            "填写复核结论和依据。",
        )
        if note is None:
            return
        action_name = "复核通过" if approved else "维持拒绝"
        if not self._confirm(action_name, "确认保存管理员复核结果吗？", action_name):
            return
        self._run(
            lambda: self.runtime.claims.resolve_appeal(
                self.user,
                int(claim.id),
                approved=approved,
                note=note,
            )
        )


class QueryHistoryDialog(FluentDialog):
    """列出本人的失物查询，并把已保存的候选结果交还给工作台。"""

    def __init__(
        self,
        runtime: ValidationMatchingRuntime,
        user: User,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.user = user
        self.selected_result = None
        self.edit_request = None
        self.rematch_id = None
        self.deleted_ids = set()
        self._queries = (
            runtime.lost_items.list_all(user, limit=500)
            if user.is_admin()
            else runtime.lost_items.list_own(user, limit=500)
        )
        self.setWindowTitle("查询历史")
        self.resize(760, 500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(XL, LG, XL, LG)
        layout.setSpacing(MD)
        layout.addWidget(label("查询历史", "heading"))
        layout.addWidget(label("选择一次查询，可重新查看当时保存的前五名候选。", "secondary"))
        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setAccessibleName("失物查询历史列表")
        self.list.setMinimumWidth(330)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setAccessibleName("历史查询详情")
        self.open_button = QPushButton("查看匹配结果")
        self.open_button.setProperty("role", "primary")
        self.open_button.setEnabled(False)
        right = QVBoxLayout()
        right.addWidget(self.details, 1)
        actions = QHBoxLayout()
        self.edit_button = QPushButton("修改")
        self.delete_button = QPushButton("删除")
        self.rematch_button = QPushButton("重新匹配")
        for button in (self.edit_button, self.delete_button, self.rematch_button, self.open_button):
            actions.addWidget(button)
            button.setEnabled(False)
        self.edit_button.clicked.connect(self._edit)
        self.delete_button.clicked.connect(self._delete)
        self.rematch_button.clicked.connect(self._rematch)
        right.addLayout(actions)
        body.addWidget(self.list, 1)
        body.addLayout(right, 1)
        layout.addLayout(body, 1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        close.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        layout.addWidget(close)
        for query in self._queries:
            date = _when(query.created_at)
            title = query.title or "图片失物查询"
            owner = runtime.users.get_by_id(query.owner_id) if user.is_admin() else None
            owner_name = owner.display_name if owner is not None else ""
            prefix = f"{owner_name}  ·  " if owner_name else ""
            row = QListWidgetItem(f"{date}  ·  {prefix}{title}")
            row.setData(Qt.ItemDataRole.UserRole, query.id)
            self.list.addItem(row)
        self.list.currentRowChanged.connect(self._selection_changed)
        self.open_button.clicked.connect(self._open_result)
        if self._queries:
            self.list.setCurrentRow(0)
        else:
            self.details.setPlainText("还没有保存的失物查询。")

    def _edit(self):
        self.edit_request = self._queries[self.list.currentRow()]
        self.accept()

    def _rematch(self):
        self.rematch_id = self._queries[self.list.currentRow()].id
        self.accept()

    def _delete(self):
        row = self.list.currentRow()
        query = self._queries[row]
        confirm = ActionDialog(
            self, "删除寻物记录", "将移出查询历史并清除对应匹配结果。", action="删除"
        )
        if not confirm.exec():
            return
        try:
            self.runtime.lost_items.delete(self.runtime.actor, query.id)
        except AppError as exc:
            self.details.setPlainText(str(exc))
            return
        self.deleted_ids.add(query.id)
        self._queries.pop(row)
        self.list.takeItem(row)
        self._selection_changed(self.list.currentRow())

    def _selection_changed(self, row: int) -> None:
        for button in (self.edit_button, self.delete_button, self.rematch_button):
            button.setEnabled(False)
        if not 0 <= row < len(self._queries):
            self.details.clear()
            self.open_button.setEnabled(False)
            return
        query = self._queries[row]
        allowed = query.owner_id == self.user.id or self.user.is_admin()
        editable = allowed and query.status.value in ("open", "matched")
        self.edit_button.setEnabled(editable)
        self.rematch_button.setEnabled(editable)
        self.delete_button.setEnabled(allowed and query.status.value != "claim_pending")
        results = self.runtime.matching_repository.list_for_lost_item(int(query.id), limit=1)
        owner = self.runtime.users.get_by_id(query.owner_id) if self.user.is_admin() else None
        owner_line = f"查询用户  {owner.display_name}\n" if owner is not None else ""
        self.details.setPlainText(
            f"{owner_line}物品描述  {query.description or '仅上传照片'}\n"
            f"遗失时间  {_when(query.lost_at)}\n"
            f"遗失地点  {query.location or '—'}\n"
            f"匹配结果  {len(results[0].candidates) if results else 0} 条候选"
        )
        self.open_button.setEnabled(bool(results))

    def _open_result(self) -> None:
        row = self.list.currentRow()
        if not 0 <= row < len(self._queries):
            return
        results = self.runtime.matching_repository.list_for_lost_item(
            int(self._queries[row].id),
            limit=1,
        )
        if not results:
            return
        self.selected_result = results[0]
        self.accept()


__all__ = ["ClaimCenterDialog", "QueryHistoryDialog"]
