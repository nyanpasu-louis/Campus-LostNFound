"""认领申请仓储。

仓储不判断状态流转是否合法，只负责读写 ``claims`` 表；状态机由
:class:`app.services.claim_service.ClaimService` 统一控制。
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from app.core.exceptions import NotFoundError, ValidationError
from app.models.claim import AppealStatus, Claim, ClaimStatus
from app.storage.repositories._mapping import (
    datetime_to_text,
    required_datetime,
    text_to_datetime,
)

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database

_COLUMNS = (
    "id, lost_item_id, found_item_id, claimant_id, status, message, review_note, "
    "reviewed_by, reviewed_at, completed_at, appeal_status, appeal_message, appeal_note, "
    "appeal_reviewed_by, appealed_at, appeal_reviewed_at, created_at, updated_at"
)
_INSERT_SQL = """
    INSERT INTO claims (
        lost_item_id, found_item_id, claimant_id, status, message, review_note,
        reviewed_by, reviewed_at, completed_at, appeal_status, appeal_message, appeal_note,
        appeal_reviewed_by, appealed_at, appeal_reviewed_at, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
_UPDATE_SQL = """
    UPDATE claims
    SET status = ?, message = ?, review_note = ?, reviewed_by = ?,
        reviewed_at = ?, completed_at = ?, appeal_status = ?, appeal_message = ?,
        appeal_note = ?, appeal_reviewed_by = ?, appealed_at = ?, appeal_reviewed_at = ?,
        updated_at = ?
    WHERE id = ?
"""
_ACTIVE_STATUSES = (ClaimStatus.PENDING_REVIEW.value, ClaimStatus.APPROVED.value)


def _row_to_claim(row: sqlite3.Row) -> Claim:
    """把 ``sqlite3.Row`` 映射为认领申请。"""
    return Claim(
        id=int(row["id"]),
        lost_item_id=int(row["lost_item_id"]),
        found_item_id=int(row["found_item_id"]),
        claimant_id=int(row["claimant_id"]),
        status=row["status"],
        message=row["message"] or "",
        review_note=row["review_note"],
        reviewed_by=int(row["reviewed_by"]) if row["reviewed_by"] is not None else None,
        reviewed_at=text_to_datetime(row["reviewed_at"]),
        completed_at=text_to_datetime(row["completed_at"]),
        appeal_status=row["appeal_status"] or AppealStatus.NONE.value,
        appeal_message=row["appeal_message"],
        appeal_note=row["appeal_note"],
        appeal_reviewed_by=(
            int(row["appeal_reviewed_by"])
            if row["appeal_reviewed_by"] is not None
            else None
        ),
        appealed_at=text_to_datetime(row["appealed_at"]),
        appeal_reviewed_at=text_to_datetime(row["appeal_reviewed_at"]),
        created_at=required_datetime(row["created_at"], field="claims.created_at"),
        updated_at=required_datetime(row["updated_at"], field="claims.updated_at"),
    )


class ClaimRepository:
    """认领申请表的读写实现。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, claim: Claim) -> Claim:
        """新增认领申请并回填主键。"""
        if claim.id is not None:
            raise ValidationError("新增认领申请时 id 必须为空")
        new_id = self._database.execute_insert(
            _INSERT_SQL,
            (
                claim.lost_item_id,
                claim.found_item_id,
                claim.claimant_id,
                claim.status.value,
                claim.message,
                claim.review_note,
                claim.reviewed_by,
                datetime_to_text(claim.reviewed_at),
                datetime_to_text(claim.completed_at),
                claim.appeal_status.value,
                claim.appeal_message,
                claim.appeal_note,
                claim.appeal_reviewed_by,
                datetime_to_text(claim.appealed_at),
                datetime_to_text(claim.appeal_reviewed_at),
                datetime_to_text(claim.created_at),
                datetime_to_text(claim.updated_at),
            ),
        )
        claim.id = new_id
        return claim

    def get_by_id(self, claim_id: int) -> Claim | None:
        """按主键查询；不存在返回 ``None``。"""
        row = self._database.query_one(
            f"SELECT {_COLUMNS} FROM claims WHERE id = ?",
            (claim_id,),
        )
        return None if row is None else _row_to_claim(row)

    def list_for_claimant(self, claimant_id: int, *, limit: int = 50) -> list[Claim]:
        """列出某个失主提交的认领申请。"""
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM claims WHERE claimant_id = ? "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (claimant_id, max(1, min(int(limit), 500))),
        )
        return [_row_to_claim(row) for row in rows]

    def list_for_finder(self, finder_id: int, *, limit: int = 50) -> list[Claim]:
        """列出某个拾得者收到的认领申请。"""
        rows = self._database.query_all(
            f"SELECT {', '.join('c.' + column.strip() for column in _COLUMNS.split(','))} "
            "FROM claims AS c "
            "JOIN found_items AS f ON f.id = c.found_item_id "
            "WHERE f.finder_id = ? ORDER BY c.created_at DESC, c.id DESC LIMIT ?",
            (finder_id, max(1, min(int(limit), 500))),
        )
        return [_row_to_claim(row) for row in rows]

    def list_by_status(self, status: ClaimStatus, *, limit: int = 100) -> list[Claim]:
        """按状态列出认领申请（管理员审核使用）。"""
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM claims WHERE status = ? "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (status.value, max(1, min(int(limit), 500))),
        )
        return [_row_to_claim(row) for row in rows]

    def list_all(self, *, limit: int = 100) -> list[Claim]:
        """列出最近的全部认领申请（管理员视图使用）。"""
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM claims ORDER BY created_at DESC, id DESC LIMIT ?",
            (max(1, min(int(limit), 500)),),
        )
        return [_row_to_claim(row) for row in rows]

    def list_pending_appeals(self, *, limit: int = 100) -> list[Claim]:
        """列出等待管理员复核的申诉。"""
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM claims WHERE appeal_status = ? "
            "ORDER BY appealed_at ASC, id ASC LIMIT ?",
            (AppealStatus.PENDING.value, max(1, min(int(limit), 500))),
        )
        return [_row_to_claim(row) for row in rows]

    def find_active(
        self,
        *,
        lost_item_id: int,
        found_item_id: int,
        claimant_id: int,
    ) -> Claim | None:
        """查找同一失主对同一招领记录尚未结案的申请（防重复提交）。"""
        row = self._database.query_one(
            f"SELECT {_COLUMNS} FROM claims "
            "WHERE lost_item_id = ? AND found_item_id = ? AND claimant_id = ? "
            "AND (status IN (?, ?) OR appeal_status = ?) ORDER BY id DESC LIMIT 1",
            (
                lost_item_id,
                found_item_id,
                claimant_id,
                *_ACTIVE_STATUSES,
                AppealStatus.PENDING.value,
            ),
        )
        return None if row is None else _row_to_claim(row)

    def list_active_for_found(
        self,
        found_item_id: int,
        *,
        exclude_claim_id: int | None = None,
    ) -> list[Claim]:
        """列出某条招领记录下所有待审核/已通过的申请。"""
        return self._list_active("found_item_id", found_item_id, exclude_claim_id)

    def list_active_for_lost(
        self,
        lost_item_id: int,
        *,
        exclude_claim_id: int | None = None,
    ) -> list[Claim]:
        """列出某条寻物记录下所有待审核/已通过的申请。"""
        return self._list_active("lost_item_id", lost_item_id, exclude_claim_id)

    def _list_active(
        self,
        column: str,
        value: int,
        exclude_claim_id: int | None,
    ) -> list[Claim]:
        # column 只允许本模块传入的固定列名，不接收外部用户输入。
        sql = (
            f"SELECT {_COLUMNS} FROM claims "
            f"WHERE {column} = ? AND (status IN (?, ?) OR appeal_status = ?)"
        )
        parameters: list[object] = [value, *_ACTIVE_STATUSES, AppealStatus.PENDING.value]
        if exclude_claim_id is not None:
            sql += " AND id <> ?"
            parameters.append(exclude_claim_id)
        sql += " ORDER BY id"
        rows = self._database.query_all(sql, parameters)
        return [_row_to_claim(row) for row in rows]

    def update(self, claim: Claim) -> Claim:
        """更新认领申请状态与审核字段。"""
        if claim.id is None:
            raise ValidationError("更新认领申请前必须先持久化")
        affected = self._database.execute(
            _UPDATE_SQL,
            (
                claim.status.value,
                claim.message,
                claim.review_note,
                claim.reviewed_by,
                datetime_to_text(claim.reviewed_at),
                datetime_to_text(claim.completed_at),
                claim.appeal_status.value,
                claim.appeal_message,
                claim.appeal_note,
                claim.appeal_reviewed_by,
                datetime_to_text(claim.appealed_at),
                datetime_to_text(claim.appeal_reviewed_at),
                datetime_to_text(claim.updated_at),
                claim.id,
            ),
        )
        if affected == 0:
            raise NotFoundError(f"认领申请不存在：{claim.id}")
        return claim


__all__ = ["ClaimRepository"]
