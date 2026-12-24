"""认领申请业务服务。

认领状态机（与 ``docs/DATABASE_DESIGN.md`` 保持一致）：

.. code-block:: text

    pending_review ──同意──> approved ──确认交还──> completed
          │                    │
          └──拒绝──> rejected  └──取消──> cancelled

并发与事务约定：

- 所有会改变状态的认领操作都在 :meth:`Database.transaction` 中执行；
- 事务使用 ``BEGIN IMMEDIATE``，多个写事务串行化，“查询状态 → 判断 → 写入”
  这一整段不会被另一个写事务插入；
- 同一招领记录只允许一条 ``approved``；通过某条申请时，其他 ``pending_review``
  申请自动转为 ``rejected``，并同步恢复对应寻物记录状态；
- ``approved`` 只表示同意认领，**不是结案**；只有 ``completed`` 表示实际交还。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.exceptions import (
    ClaimStateError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.models.claim import Claim, ClaimStatus
from app.models.found_item import FoundItem, FoundItemStatus
from app.models.lost_item import LostItem, LostItemStatus
from app.models.user import User
from app.services.permission_service import Action, PermissionService
from app.services.support import ensure_actor_id, record_operation
from app.utils.time_utils import utc_now

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database
    from app.storage.repositories.claim_repository import ClaimRepository
    from app.storage.repositories.found_repository import FoundItemRepository
    from app.storage.repositories.log_repository import LogRepository
    from app.storage.repositories.lost_repository import LostItemRepository

_AUTO_REJECT_NOTE = "其他认领申请已通过，系统自动拒绝"


class ClaimService:
    """认领申请提交、审核与交还结案。"""

    def __init__(
        self,
        claims: ClaimRepository,
        lost_items: LostItemRepository,
        found_items: FoundItemRepository,
        *,
        permissions: PermissionService,
        database: Database,
        logs: LogRepository | None = None,
    ) -> None:
        self._claims = claims
        self._lost_items = lost_items
        self._found_items = found_items
        self._permissions = permissions
        self._database = database
        self._logs = logs

    def submit(
        self,
        actor: User,
        *,
        lost_item_id: int,
        found_item_id: int,
        message: str = "",
    ) -> Claim:
        """失主提交认领申请，初始状态为 ``pending_review``。"""
        self._permissions.require(actor, Action.SUBMIT_CLAIM)
        claimant_id = ensure_actor_id(actor)

        with self._database.transaction():
            lost_item = self._get_lost_item(lost_item_id)
            found_item = self._get_found_item(found_item_id)

            if lost_item.owner_id != claimant_id:
                raise PermissionDeniedError("只能为自己发布的寻物记录提交认领申请")
            if lost_item.status not in (LostItemStatus.OPEN, LostItemStatus.MATCHED):
                raise ClaimStateError(
                    f"寻物记录当前状态为 {lost_item.status.value}，不能提交认领"
                )
            if found_item.status != FoundItemStatus.AVAILABLE:
                raise ClaimStateError(
                    f"招领记录当前状态为 {found_item.status.value}，不能认领"
                )

            duplicate = self._claims.find_active(
                lost_item_id=lost_item_id,
                found_item_id=found_item_id,
                claimant_id=claimant_id,
            )
            if duplicate is not None:
                raise ConflictError(
                    "你已对该招领记录提交过认领申请，请等待处理",
                    details={"claim_id": duplicate.id},
                )

            claim = self._claims.add(
                Claim(
                    lost_item_id=lost_item_id,
                    found_item_id=found_item_id,
                    claimant_id=claimant_id,
                    message=message,
                )
            )
            self._lost_items.update_status(lost_item_id, LostItemStatus.CLAIM_PENDING)
            record_operation(
                self._logs,
                action="claim.submit",
                actor_id=claimant_id,
                target_type="claim",
                target_id=claim.id,
                detail={"lost_item_id": lost_item_id, "found_item_id": found_item_id},
            )
        return claim

    def review(
        self,
        actor: User,
        claim_id: int,
        *,
        approved: bool,
        note: str | None = None,
    ) -> Claim:
        """拾得者或管理员审核认领申请。

        同意后招领记录变为 ``reserved``；同一招领记录的其他待审核申请自动拒绝。
        拒绝后寻物记录按剩余申请情况恢复为 ``matched`` 或保持 ``claim_pending``。
        """
        self._permissions.require(actor, Action.REVIEW_CLAIM)
        reviewer_id = ensure_actor_id(actor)

        with self._database.transaction():
            claim = self._get_claim(claim_id)
            found_item = self._get_found_item(claim.found_item_id)
            self._permissions.require_owner_or_admin(
                actor,
                found_item.finder_id,
                action=Action.REVIEW_CLAIM,
            )

            if claim.status != ClaimStatus.PENDING_REVIEW:
                raise ClaimStateError(
                    f"只有待审核的申请可以审核，当前状态：{claim.status.value}"
                )
            if approved and found_item.status != FoundItemStatus.AVAILABLE:
                raise ClaimStateError(
                    f"招领记录当前状态为 {found_item.status.value}，无法再次通过认领"
                )

            other_active = self._claims.list_active_for_found(
                claim.found_item_id,
                exclude_claim_id=claim.id,
            )
            if approved and any(item.status == ClaimStatus.APPROVED for item in other_active):
                raise ClaimStateError("该招领记录已有通过的认领申请")

            reviewed_at = utc_now()
            claim.status = ClaimStatus.APPROVED if approved else ClaimStatus.REJECTED
            claim.review_note = note
            claim.reviewed_by = reviewer_id
            claim.reviewed_at = reviewed_at
            claim.touch()
            self._claims.update(claim)

            if approved:
                self._found_items.update_status(found_item.id, FoundItemStatus.RESERVED)
                rejected_ids: list[int] = []
                for other in other_active:
                    if other.status != ClaimStatus.PENDING_REVIEW:
                        continue
                    other.status = ClaimStatus.REJECTED
                    other.review_note = _AUTO_REJECT_NOTE
                    other.reviewed_by = reviewer_id
                    other.reviewed_at = reviewed_at
                    other.touch()
                    self._claims.update(other)
                    self._sync_lost_status(
                        other.lost_item_id,
                        exclude_claim_id=other.id,
                    )
                    rejected_ids.append(int(other.id))
                self._sync_lost_status(claim.lost_item_id)
                if rejected_ids:
                    record_operation(
                        self._logs,
                        action="claim.auto_reject",
                        actor_id=reviewer_id,
                        target_type="claim",
                        target_id=claim.id,
                        detail={
                            "approved_claim_id": claim.id,
                            "rejected_claim_ids": rejected_ids,
                        },
                    )
            else:
                self._sync_lost_status(claim.lost_item_id, exclude_claim_id=claim.id)

            record_operation(
                self._logs,
                action="claim.review",
                actor_id=reviewer_id,
                target_type="claim",
                target_id=claim.id,
                detail={"approved": approved, "note": note or ""},
            )
        return claim

    def complete_handover(self, actor: User, claim_id: int) -> Claim:
        """确认物品已实际交还，正式结案（``completed``）。"""
        self._permissions.require(actor, Action.COMPLETE_HANDOVER)
        actor_id = ensure_actor_id(actor)

        with self._database.transaction():
            claim = self._get_claim(claim_id)
            found_item = self._get_found_item(claim.found_item_id)
            self._permissions.require_owner_or_admin(
                actor,
                found_item.finder_id,
                action=Action.COMPLETE_HANDOVER,
            )

            if claim.status != ClaimStatus.APPROVED:
                raise ClaimStateError(
                    f"只有已同意待交还的申请可以确认交还，当前状态：{claim.status.value}"
                )
            if found_item.status != FoundItemStatus.RESERVED:
                raise ClaimStateError("招领记录未处于保留状态，无法确认交还")

            claim.status = ClaimStatus.COMPLETED
            claim.completed_at = utc_now()
            claim.touch()
            self._claims.update(claim)
            self._found_items.update_status(found_item.id, FoundItemStatus.RETURNED)
            self._lost_items.update_status(claim.lost_item_id, LostItemStatus.CLOSED)

            record_operation(
                self._logs,
                action="claim.complete",
                actor_id=actor_id,
                target_type="claim",
                target_id=claim.id,
                detail={
                    "found_item_id": found_item.id,
                    "lost_item_id": claim.lost_item_id,
                },
            )
        return claim

    def cancel(self, actor: User, claim_id: int) -> Claim:
        """申请人取消尚未结案的认领申请。"""
        self._permissions.require(actor, Action.CANCEL_OWN_CLAIM)
        actor_id = ensure_actor_id(actor)

        with self._database.transaction():
            claim = self._get_claim(claim_id)
            self._permissions.require_owner_or_admin(
                actor,
                claim.claimant_id,
                action=Action.CANCEL_OWN_CLAIM,
            )
            if claim.status not in (ClaimStatus.PENDING_REVIEW, ClaimStatus.APPROVED):
                raise ClaimStateError(f"当前状态不能取消：{claim.status.value}")

            was_approved = claim.status == ClaimStatus.APPROVED
            claim.status = ClaimStatus.CANCELLED
            claim.touch()
            self._claims.update(claim)

            if was_approved:
                found_item = self._get_found_item(claim.found_item_id)
                if found_item.status == FoundItemStatus.RESERVED:
                    self._found_items.update_status(
                        found_item.id,
                        FoundItemStatus.AVAILABLE,
                    )
            self._sync_lost_status(claim.lost_item_id, exclude_claim_id=claim.id)

            record_operation(
                self._logs,
                action="claim.cancel",
                actor_id=actor_id,
                target_type="claim",
                target_id=claim.id,
                detail={"was_approved": was_approved},
            )
        return claim

    def list_mine(self, actor: User, *, limit: int = 50) -> list[Claim]:
        """列出本人提交的认领申请。"""
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        claimant_id = ensure_actor_id(actor)
        return self._claims.list_for_claimant(claimant_id, limit=limit)

    def list_received(self, actor: User, *, limit: int = 50) -> list[Claim]:
        """列出本人作为拾得者收到的认领申请。"""
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        finder_id = ensure_actor_id(actor)
        return self._claims.list_for_finder(finder_id, limit=limit)

    def _sync_lost_status(
        self,
        lost_item_id: int,
        *,
        exclude_claim_id: int | None = None,
    ) -> None:
        """按该寻物记录剩余的活跃申请，同步 ``claim_pending`` / ``matched``。"""
        item = self._lost_items.get_by_id(lost_item_id)
        if item is None or item.status in (LostItemStatus.CLOSED, LostItemStatus.CANCELLED):
            return
        active = self._claims.list_active_for_lost(
            lost_item_id,
            exclude_claim_id=exclude_claim_id,
        )
        target = LostItemStatus.CLAIM_PENDING if active else LostItemStatus.MATCHED
        if item.status != target:
            self._lost_items.update_status(lost_item_id, target)

    def _get_claim(self, claim_id: int) -> Claim:
        claim = self._claims.get_by_id(claim_id)
        if claim is None:
            raise NotFoundError(f"认领申请不存在：{claim_id}")
        return claim

    def _get_lost_item(self, lost_item_id: int) -> LostItem:
        item = self._lost_items.get_by_id(lost_item_id)
        if item is None:
            raise NotFoundError(f"寻物记录不存在：{lost_item_id}")
        return item

    def _get_found_item(self, found_item_id: int) -> FoundItem:
        item = self._found_items.get_by_id(found_item_id)
        if item is None:
            raise NotFoundError(f"招领记录不存在：{found_item_id}")
        return item


__all__ = ["ClaimService"]
