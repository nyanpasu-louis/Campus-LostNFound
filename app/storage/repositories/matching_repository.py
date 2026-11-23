"""匹配结果仓储。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.matching import MatchResult

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database


class MatchingResultRepository:
    """匹配运行与候选结果的持久化接口骨架。

    一次匹配任务对应 ``matching_runs`` 一行，每个候选对应
    ``matching_candidates`` 一行，便于回溯“当时为什么展示这些候选”。
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    def save_result(self, result: MatchResult) -> int:
        """保存一次匹配结果，返回匹配运行 ID。"""
        raise NotImplementedError("TODO(成员2/成员4)：实现匹配结果写入")

    def list_for_lost_item(self, lost_item_id: int, *, limit: int = 10) -> list[MatchResult]:
        """读取某条寻物记录最近的匹配结果。"""
        raise NotImplementedError("TODO(成员2/成员4)：实现匹配结果查询")

    def delete_for_lost_item(self, lost_item_id: int) -> None:
        """删除某条寻物记录的历史匹配结果（重新匹配前调用）。"""
        raise NotImplementedError("TODO(成员2/成员4)：实现匹配结果清理")


__all__ = ["MatchingResultRepository"]
