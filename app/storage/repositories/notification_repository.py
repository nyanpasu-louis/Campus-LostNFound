"""SQLite 站内通知仓储。"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from app.models.notification import Notification
from app.storage.repositories._mapping import datetime_to_text, required_datetime

if TYPE_CHECKING:
    from app.storage.database import Database


def _notification(row) -> Notification:
    return Notification(
        id=int(row["id"]),
        recipient_id=int(row["recipient_id"]),
        related_claim_id=(
            int(row["related_claim_id"]) if row["related_claim_id"] is not None else None
        ),
        kind=str(row["kind"]),
        title=str(row["title"]),
        message=str(row["message"]),
        is_read=bool(row["is_read"]),
        created_at=required_datetime(row["created_at"], field="notifications.created_at"),
    )


class NotificationRepository:
    """按接收者存取消息，并提供未读数和已读状态更新。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, notification: Notification) -> Notification:
        notification_id = self._database.execute_insert(
            """INSERT INTO notifications
               (recipient_id, related_claim_id, kind, title, message, is_read, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                notification.recipient_id,
                notification.related_claim_id,
                notification.kind,
                notification.title,
                notification.message,
                int(notification.is_read),
                datetime_to_text(notification.created_at),
            ),
        )
        return replace(notification, id=notification_id)

    def list_for_user(
        self,
        recipient_id: int,
        *,
        unread_only: bool = False,
        limit: int = 100,
    ) -> list[Notification]:
        sql = "SELECT * FROM notifications WHERE recipient_id = ?"
        parameters: list[object] = [recipient_id]
        if unread_only:
            sql += " AND is_read = 0"
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        parameters.append(max(1, min(int(limit), 500)))
        return [_notification(row) for row in self._database.query_all(sql, parameters)]

    def count_unread(self, recipient_id: int) -> int:
        row = self._database.query_one(
            "SELECT COUNT(*) AS count FROM notifications WHERE recipient_id = ? AND is_read = 0",
            (recipient_id,),
        )
        return int(row["count"]) if row else 0

    def mark_read(self, recipient_id: int, notification_id: int) -> bool:
        return self._database.execute(
            "UPDATE notifications SET is_read = 1 "
            "WHERE id = ? AND recipient_id = ? AND is_read = 0",
            (notification_id, recipient_id),
        ) == 1

    def mark_all_read(self, recipient_id: int) -> int:
        return self._database.execute(
            "UPDATE notifications SET is_read = 1 WHERE recipient_id = ? AND is_read = 0",
            (recipient_id,),
        )


__all__ = ["NotificationRepository"]
