"""认领申请业务服务骨架。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.claim import Claim
from app.models.user import User

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.services.permission_service import PermissionService
    from app.storage.repositories.claim_repository import ClaimRepository
    from app.storage.repositories.found_repository import FoundItemRepository
    from app.storage.repositories.log_repository import LogRepository
    from app.storage.repositories.lost_repository import LostItemRepository


class ClaimService:
    """认领申请提交、审核与交还结案。

    状态机见 :class:`app.models.claim.ClaimStatus`：
    ``APPROVED`` 仅表示同意认领，``COMPLETED`` 才表示实际交还完成。
    """

    def __init__(
        self,
        claims: ClaimRepository,
        lost_items: LostItemRepository,
        found_items: FoundItemRepository,
        *,
        permissions: PermissionService,
        logs: LogRepository | None = None,
    ) -> None:
        self._claims = claims
        self._lost_items = lost_items
        self._found_items = found_items
        self._permissions = permissions
        self._logs = logs

    def submit(
        self,
        actor: User,
        *,
        lost_item_id: int,
        found_item_id: int,
        message: str = "",
    ) -> Claim:
        """失主提交认领申请。

        TODO(成员4)：校验记录存在与状态、禁止重复申请、初始状态为
        ``pending_review``、写入操作日志。
        """
        raise NotImplementedError("TODO(成员4)：实现认领申请提交")

    def review(
        self,
        actor: User,
        claim_id: int,
        *,
        approved: bool,
        note: str | None = None,
    ) -> Claim:
        """拾得者或管理员审核认领申请。

        TODO(成员4)：
        1. 权限：拾得者本人或管理员；
        2. 仅 ``pending_review`` 可审核；
        3. 同意后状态为 ``approved``，招领记录变为 ``reserved``，但不是结案。
        """
        raise NotImplementedError("TODO(成员4)：实现认领审核")

    def complete_handover(self, actor: User, claim_id: int) -> Claim:
        """确认物品已实际交还，正式结案（``completed``）。

        TODO(成员4)：仅 ``approved`` 状态可完成；同步更新招领/寻物记录状态。
        """
        raise NotImplementedError("TODO(成员4)：实现交还结案")

    def cancel(self, actor: User, claim_id: int) -> Claim:
        """申请人取消认领申请（仅未结案状态）。"""
        raise NotImplementedError("TODO(成员4)：实现认领取消")

    def list_mine(self, actor: User, *, limit: int = 50) -> list[Claim]:
        """列出本人提交的认领申请。"""
        raise NotImplementedError("TODO(成员4)：实现我的认领列表")

    def list_received(self, actor: User, *, limit: int = 50) -> list[Claim]:
        """列出本人需要处理的认领申请。"""
        raise NotImplementedError("TODO(成员4)：实现收到的认领列表")


__all__ = ["ClaimService"]
