"""认领申请仓储。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.claim import Claim, ClaimStatus

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database


class ClaimRepository:
    """认领申请表的读写接口骨架。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, claim: Claim) -> Claim:
        """新增认领申请。"""
        raise NotImplementedError("TODO(成员4)：实现认领申请写入")

    def get_by_id(self, claim_id: int) -> Claim | None:
        """按主键查询认领申请。"""
        raise NotImplementedError("TODO(成员4)：实现认领申请查询")

    def list_for_claimant(self, claimant_id: int, *, limit: int = 50) -> list[Claim]:
        """列出失主提交的认领申请。"""
        raise NotImplementedError("TODO(成员4)：实现按申请人查询")

    def list_for_finder(self, finder_id: int, *, limit: int = 50) -> list[Claim]:
        """列出拾得者收到的认领申请。"""
        raise NotImplementedError("TODO(成员4)：实现按拾得者查询")

    def list_by_status(self, status: ClaimStatus, *, limit: int = 100) -> list[Claim]:
        """按状态列出认领申请（管理员审核使用）。"""
        raise NotImplementedError("TODO(成员4)：实现按状态查询")

    def update(self, claim: Claim) -> Claim:
        """更新认领申请。"""
        raise NotImplementedError("TODO(成员4)：实现认领申请更新")


__all__ = ["ClaimRepository"]
