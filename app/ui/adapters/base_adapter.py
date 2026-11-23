"""UI 适配器基类。

所有 UI 框架实现必须继承本类，保证入口、页面导航与生命周期一致。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar

from app.ui.common import Page

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import AppConfig


class BaseUIAdapter(ABC):
    """UI 适配器抽象基类。"""

    framework_name: ClassVar[str] = "base"

    def __init__(self, config: AppConfig) -> None:
        self._config = config

    @property
    def config(self) -> AppConfig:
        return self._config

    @abstractmethod
    def run(self) -> int:
        """启动应用主循环，返回进程退出码。"""

    def render_page(self, page: Page) -> None:
        """渲染指定页面（各框架自行实现）。"""
        raise NotImplementedError("TODO(成员3)：实现页面渲染")


__all__ = ["BaseUIAdapter"]
