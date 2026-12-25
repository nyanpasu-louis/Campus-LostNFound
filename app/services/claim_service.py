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
from app.core.validators import validate_description, validate_optional_text
from app.models.claim import AppealStatus, Claim, ClaimStatus
from app.models.found_item import FoundItem, FoundItemStatus
from app.models.lost_item import LostItem, LostItemStatus
from app.models.notification import Notification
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
    from app.storage.repositories.notification_repository import NotificationRepository
    from app.storage.repositories.user_repository import UserRepository

_AUTO_REJECT_NOTE = "其他认领申请已通过，系统自动拒绝"


class ClaimService:
    """认领申请提交、审核与交还结案。"""

    def __init__(
        self,
        claims: ClaimRepository,
        lost_items: LostItemRepository,
        found_items: FoundItemRepository,
        *,
        users: UserRepository,
        permissions: PermissionService,
        database: Database,
        logs: LogRepository | None = None,
        notifications: NotificationRepository | None = None,
    ) -> None:
        self._claims = claims
        self._lost_items = lost_items
        self._found_items = found_items
        self._users = users
        self._permissions = permissions
        self._database = database
        self._logs = logs
        self._notifications = notifications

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
            if found_item.finder_id == claimant_id:
                raise PermissionDeniedError("不能认领自己发布的拾得记录")
            if lost_item.status not in (LostItemStatus.OPEN, LostItemStatus.MATCHED):
                raise ClaimStateError(
                    f"寻物记录当前状态为 {lost_item.status.value}，不能提交认领"
                )
            if found_item.status != FoundItemStatus.AVAILABLE:
                raise ClaimStateError(
                    f"招领记录当前状态为 {found_item.status.value}，不能认领"
                )
            finder = self._users.get_by_id(found_item.finder_id)
            if finder is None or not finder.is_active:
                raise ClaimStateError("这条拾得档案没有可处理认领的有效拾得者")

            # 在创建申请的事务内检查重复提交，避免两次请求都通过检查。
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
            self._notify(
                finder.id,
                "收到新的认领申请",
                f"{actor.display_name} 对「{found_item.title}」提交了认领申请。"
                "请查看申请说明并处理。",
                claim_id=claim.id,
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
        note = validate_optional_text(note, field="审核备注", max_length=500)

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
                # 同一件招领物品只能交给一人，拒绝其余申请时还要同步各自的寻物状态。
                for other in other_active:
                    if other.status != ClaimStatus.PENDING_REVIEW:
                        continue
                    other.status = ClaimStatus.REJECTED
                    other.review_note = _AUTO_REJECT_NOTE
                    other.reviewed_by = reviewer_id
                    other.reviewed_at = reviewed_at
                    other.touch()
                    self._claims.update(other)
                    other_claimant = self._users.get_by_id(other.claimant_id)
                    if other_claimant is not None and other_claimant.is_active:
                        self._notify(
                            other_claimant.id,
                            "认领申请状态已更新",
                            f"「{found_item.title}」已由另一条认领申请通过，你的申请已自动结束。",
                            claim_id=other.id,
                        )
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
            self._notify(
                claim.claimant_id,
                "认领申请已同意" if approved else "认领申请未通过",
                (
                    f"拾得者已同意「{found_item.title}」的认领申请，后续请与拾得者确认交还。"
                    if approved
                    else f"「{found_item.title}」的认领申请暂未通过。审核说明：{note or '未填写'}"
                ),
                claim_id=claim.id,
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
            self._notify(
                claim.claimant_id,
                "物品交还已确认",
                f"「{found_item.title}」已确认交还，相关失物记录已归档。",
                claim_id=claim.id,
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
            found_item = self._get_found_item(claim.found_item_id)
            self._notify(
                found_item.finder_id,
                "认领申请已取消",
                f"「{found_item.title}」的认领申请已由失主取消。",
                claim_id=claim.id,
            )
        return claim

    def request_admin_review(self, actor: User, claim_id: int, *, message: str) -> Claim:
        """失主对拾得者的拒绝结果提出一次管理员复核申请。"""
        self._permissions.require(actor, Action.VIEW_OWN_RECORDS)
        claimant_id = ensure_actor_id(actor)
        message = validate_description(
            message,
            field="管理员复核说明",
            max_length=1000,
        )
        with self._database.transaction():
            claim = self._get_claim(claim_id)
            if claim.claimant_id != claimant_id:
                raise PermissionDeniedError("只能对自己的认领申请提出复核")
            if claim.status != ClaimStatus.REJECTED:
                raise ClaimStateError("只有被拒绝的认领申请可以申请管理员复核")
            if claim.appeal_status != AppealStatus.NONE:
                raise ClaimStateError("该认领申请已经提交过管理员复核")

            self._get_lost_item(claim.lost_item_id)
            claim.appeal_status = AppealStatus.PENDING
            claim.appeal_message = message
            claim.appealed_at = utc_now()
            claim.touch()
            self._claims.update(claim)
            self._sync_lost_status(claim.lost_item_id)
            record_operation(
                self._logs,
                action="claim.appeal.submit",
                actor_id=claimant_id,
                target_type="claim",
                target_id=claim.id,
                detail={"found_item_id": claim.found_item_id},
            )
            found_item = self._get_found_item(claim.found_item_id)
            for administrator in self._users.list_all(limit=500):
                if administrator.is_admin() and administrator.is_active:
                    self._notify(
                        administrator.id,
                        "收到认领复核申请",
                        f"「{found_item.title}」的认领申请等待管理员复核。请打开认领申请查看说明。",
                        claim_id=claim.id,
                    )
        return claim

    def list_pending_appeals(self, actor: User, *, limit: int = 100) -> list[Claim]:
        """管理员查看等待复核的认领申诉。"""
        self._permissions.require_admin(actor)
        return self._claims.list_pending_appeals(limit=limit)

    def list_all(self, actor: User, *, limit: int = 100) -> list[Claim]:
        """管理员查看全体用户的认领申请。"""
        self._permissions.require_admin(actor)
        return self._claims.list_all(limit=limit)

    def resolve_appeal(
        self,
        actor: User,
        claim_id: int,
        *,
        approved: bool,
        note: str | None = None,
    ) -> Claim:
        """管理员裁定申诉，正常认领仍由拾得者审核。"""
        self._permissions.require_admin(actor)
        reviewer_id = ensure_actor_id(actor)
        note = validate_optional_text(note, field="管理员复核备注", max_length=500)
        with self._database.transaction():
            claim = self._get_claim(claim_id)
            if claim.status != ClaimStatus.REJECTED or claim.appeal_status != AppealStatus.PENDING:
                raise ClaimStateError("该申请当前没有等待处理的管理员复核")
            found_item = self._get_found_item(claim.found_item_id)
            if approved and found_item.status != FoundItemStatus.AVAILABLE:
                raise ClaimStateError("拾得记录已被关闭或保留，无法通过该申诉")

            reviewed_at = utc_now()
            claim.appeal_status = AppealStatus.APPROVED if approved else AppealStatus.REJECTED
            claim.appeal_note = note
            claim.appeal_reviewed_by = reviewer_id
            claim.appeal_reviewed_at = reviewed_at

            if approved:
                claim.status = ClaimStatus.APPROVED
                claim.review_note = note or "管理员复核通过"
                claim.reviewed_by = reviewer_id
                claim.reviewed_at = reviewed_at
            claim.touch()
            self._claims.update(claim)

            if approved:
                self._found_items.update_status(found_item.id, FoundItemStatus.RESERVED)
                for other in self._claims.list_active_for_found(
                    claim.found_item_id,
                    exclude_claim_id=claim.id,
                ):
                    if other.status == ClaimStatus.PENDING_REVIEW:
                        other.status = ClaimStatus.REJECTED
                        other.review_note = "其他认领申请经管理员复核通过，系统自动拒绝"
                        other.reviewed_by = reviewer_id
                        other.reviewed_at = reviewed_at
                        other.touch()
                        self._claims.update(other)
                    if other.appeal_status == AppealStatus.PENDING:
                        other.appeal_status = AppealStatus.REJECTED
                        other.appeal_note = "同一拾得记录已有认领通过"
                        other.appeal_reviewed_by = reviewer_id
                        other.appeal_reviewed_at = reviewed_at
                        other.touch()
                        self._claims.update(other)
                    if other.status == ClaimStatus.REJECTED:
                        other_claimant = self._users.get_by_id(other.claimant_id)
                        if other_claimant is not None and other_claimant.is_active:
                            self._notify(
                                other_claimant.id,
                                "认领申请状态已更新",
                                f"「{found_item.title}」的另一条认领申请经复核通过，你的申请已自动结束。",
                                claim_id=other.id,
                            )
                    self._sync_lost_status(other.lost_item_id, exclude_claim_id=other.id)
            self._sync_lost_status(claim.lost_item_id)
            record_operation(
                self._logs,
                action="claim.appeal.resolve",
                actor_id=reviewer_id,
                target_type="claim",
                target_id=claim.id,
                detail={"approved": approved, "note": note or ""},
            )
            self._notify(
                claim.claimant_id,
                "管理员复核已完成",
                (
                    f"管理员已通过「{found_item.title}」的认领复核，申请进入待交还状态。"
                    if approved
                    else (
                        f"管理员复核后维持「{found_item.title}」认领申请未通过。"
                        f"复核说明：{note or '未填写'}"
                    )
                ),
                claim_id=claim.id,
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
        # 一条寻物记录可能关联多件招领物品，单次拒绝或撤销不能直接决定其状态。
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

    def _notify(
        self,
        recipient_id: int | None,
        title: str,
        message: str,
        *,
        claim_id: int | None,
    ) -> None:
        """在当前认领事务中创建通知，保证状态变更和消息同时提交。"""
        if self._notifications is None or recipient_id is None:
            return
        recipient = self._users.get_by_id(recipient_id)
        if recipient is None or not recipient.is_active:
            return
        self._notifications.add(
            Notification(
                recipient_id=recipient_id,
                related_claim_id=claim_id,
                title=title,
                message=message,
            )
        )


__all__ = ["ClaimService"]
