"""业务服务层通用工具。

- ``ensure_actor_id``：所有写操作开始前确认当前用户已登录且已持久化；
- ``record_operation``：统一写入操作日志，日志失败不阻断主业务，但要留下
  Python 日志便于排查。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.core.exceptions import AppError, AuthenticationError, PermissionDeniedError
from app.core.logger import get_logger
from app.models.operation_log import OperationLog
from app.models.user import User

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.repositories.log_repository import LogRepository

logger = get_logger(__name__)


def ensure_actor_id(actor: User | None) -> int:
    """返回当前用户主键；未登录、未持久化或账户停用时抛出业务异常。"""
    if actor is None:
        raise AuthenticationError("该操作需要登录")
    if actor.id is None:
        raise AuthenticationError("当前用户尚未保存到数据库，无法执行该操作")
    if not actor.is_active:
        raise PermissionDeniedError("账户已被停用")
    return actor.id


def record_operation(
    logs: LogRepository | None,
    *,
    action: str,
    actor_id: int | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """写入一条操作日志；``logs`` 为 ``None`` 时跳过（便于单元测试）。"""
    if logs is None:
        return
    try:
        logs.append(
            OperationLog(
                action=action,
                actor_id=actor_id,
                target_type=target_type,
                target_id=target_id,
                detail=detail or {},
            )
        )
    except AppError:
        # 审计日志失败不应让已经成功的发布/认领流程整体失败。
        logger.exception("操作日志写入失败：action=%s target=%s#%s", action, target_type, target_id)


__all__ = ["ensure_actor_id", "record_operation"]
