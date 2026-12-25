"""UI 工厂。

根据配置或命令行参数创建 PySide6 桌面适配器。界面依赖在函数内部延迟导入，
未安装 PySide6 时会由启动适配器给出安装提示。
"""

from __future__ import annotations

from app.core.config import SUPPORTED_UI_FRAMEWORKS, AppConfig
from app.core.exceptions import ConfigError
from app.ui.adapters.base_adapter import BaseUIAdapter


def create_ui_adapter(
    config: AppConfig,
    *,
    framework: str | None = None,
) -> BaseUIAdapter:
    """创建 UI 适配器。

    :param framework: 覆盖配置中的 ``ui.framework``（命令行参数使用）。
    :raises ConfigError: 尚未选择框架或框架名称不受支持。
    """
    selected = (framework or config.ui.framework).strip().lower()
    if selected not in SUPPORTED_UI_FRAMEWORKS:
        raise ConfigError(
            f"不支持的 UI 框架：{selected!r}；可选值："
            + ", ".join(item for item in SUPPORTED_UI_FRAMEWORKS if item != "unset")
        )

    from app.ui.adapters.pyside_adapter import PySide6Adapter

    return PySide6Adapter(config)


__all__ = ["create_ui_adapter"]
