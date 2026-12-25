"""应用日志配置与模块级日志器。

统一通过 :func:`setup_logging` 初始化根日志器，业务代码通过 :func:`get_logger`
获取带模块名的子日志器。日志文件写入 ``data/logs``（可通过配置调整）。

约定：
- 业务代码不得使用 ``print`` 输出运行信息（命令行脚本除外）；
- 不得记录 API Key、密码哈希原文或完整用户隐私数据。
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import LoggingConfig

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_HANDLER_FLAG = "_clf_handler"

_LEVELS: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def setup_logging(
    config: LoggingConfig,
    log_dir: Path,
    *,
    console: bool = True,
    console_level: str | None = None,
) -> logging.Logger:
    """初始化根日志器并返回应用日志器。

    重复调用时会先移除本模块添加的旧处理器，避免日志重复输出。
    """
    level = _to_level(config.level)
    root = logging.getLogger()
    root.setLevel(level)

    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_FLAG, False):
            root.removeHandler(handler)
            handler.close()

    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_dir / config.file_name,
        maxBytes=config.max_bytes,
        backupCount=config.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(logging.Formatter(_LOG_FORMAT, _DATE_FORMAT))
    setattr(file_handler, _HANDLER_FLAG, True)
    root.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(_to_level(console_level or config.level))
        console_handler.setFormatter(logging.Formatter(_LOG_FORMAT, _DATE_FORMAT))
        setattr(console_handler, _HANDLER_FLAG, True)
        root.addHandler(console_handler)

    return logging.getLogger("app")


def get_logger(name: str) -> logging.Logger:
    """获取日志器；建议传入 ``__name__``。"""
    return logging.getLogger(name)


def shutdown_logging() -> None:
    """刷新并关闭本模块添加的处理器。"""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_FLAG, False):
            root.removeHandler(handler)
            handler.flush()
            handler.close()


def _to_level(value: str) -> int:
    return _LEVELS.get(value.upper(), logging.INFO)


__all__ = ["get_logger", "setup_logging", "shutdown_logging"]
