"""寻物与招领共用的事务写入。"""

from app.core.exceptions import ClaimStateError, ConflictError
from app.models.found_item import FoundItem
from app.models.lost_item import LostItem
from app.storage.database import Database
from app.storage.repositories._mapping import datetime_to_text, images_to_json, structured_to_json
from app.utils.time_utils import utc_now


def persist_change(database: Database, item: FoundItem | LostItem, *, delete: bool) -> None:
    if isinstance(item, FoundItem):
        kind, owner, event = "found", item.finder_id, item.found_at
        owner_column = "finder_id"
        editable = item.status.value == "available"
    else:
        kind, owner, event = "lost", item.owner_id, item.lost_at
        owner_column = "owner_id"
        editable = item.status.value in ("open", "matched")
    if not editable and not (delete and item.status.value in ("closed", "cancelled")):
        raise ConflictError("当前记录状态不允许此操作，请先处理认领。")
    now = utc_now()
    stamp = datetime_to_text(now)
    with database.transaction():
        if database.query_one(
            f"SELECT 1 FROM claims WHERE {kind}_item_id = ? AND "
            "(status IN ('pending_review','approved') OR appeal_status = 'pending')",
            (item.id,),
        ):
            raise ClaimStateError("请先处理这条记录的认领或申诉。")
        changed = database.execute(
            f"UPDATE {kind}_items SET title=?, raw_description=?, category=?, location=?, "
            f"{kind}_at=?, image_paths_json=?, structured_description_json=?, "
            f"updated_at=?, deleted_at=? WHERE id=? AND {owner_column}=? AND status=? "
            "AND updated_at=? AND deleted_at IS NULL",
            (
                item.title,
                item.raw_description,
                item.category,
                item.location,
                datetime_to_text(event),
                images_to_json(item.image_paths),
                structured_to_json(item.structured_description),
                stamp,
                stamp if delete else None,
                item.id,
                owner,
                item.status.value,
                datetime_to_text(item.updated_at),
            ),
        )
        if not changed:
            raise ConflictError("记录已变化，请重新打开。")
        # 历史运行没有保存物品快照，不能用旧分数展示修改后的内容。
        if kind == "lost":
            database.execute("DELETE FROM matching_runs WHERE lost_item_id=?", (item.id,))
        else:
            database.execute("DELETE FROM matching_candidates WHERE found_item_id=?", (item.id,))
    item.updated_at = now
