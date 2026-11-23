"""UI 工厂。

根据配置或命令行参数选择 UI 框架。当前阶段允许 ``unset``，此时启动会给出
明确提示，而不是静默失败。适配器在函数内部延迟导入，未安装对应框架时不会
影响其他模块导入。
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
    if selected in {"", "unset"}:
        raise ConfigError(
            "尚未选择 UI 框架。请在 config.json 的 ui.framework 中选择 "
            "'streamlit' 或 'pyside6'，或通过环境变量 "
            "CAMPUS_LOST_FOUND_UI_FRAMEWORK 指定。"
        )
    if selected not in SUPPORTED_UI_FRAMEWORKS:
        raise ConfigError(
            f"不支持的 UI 框架：{selected!r}；可选值："
            + ", ".join(item for item in SUPPORTED_UI_FRAMEWORKS if item != "unset")
        )

    if selected == "streamlit":
        from app.ui.adapters.streamlit_adapter import StreamlitAdapter

        return StreamlitAdapter(config)

    from app.ui.adapters.pyside_adapter import PySide6Adapter

    return PySide6Adapter(config)


__all__ = ["create_ui_adapter"]
