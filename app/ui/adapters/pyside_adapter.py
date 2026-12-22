"""PySide6 桌面应用适配器。

仅在选择 PySide6 方案时安装依赖（``pip install -e ".[pyside6]"``）。
"""

from __future__ import annotations

from app.core.exceptions import ConfigError
from app.ui.adapters.base_adapter import BaseUIAdapter


class PySide6Adapter(BaseUIAdapter):
    """PySide6 桌面窗口容器。"""

    framework_name = "pyside6"

    def run(self, *, demo: bool = False) -> int:
        """启动校园寻物通桌面工作台。"""
        try:
            from app.ui.pyside_app import run_pyside_app
        except ModuleNotFoundError as exc:
            if exc.name == "PySide6":
                raise ConfigError(
                    "当前选择了 PySide6 界面，但未安装依赖。"
                    "请运行 python -m pip install -e '.[pyside6]'。"
                ) from exc
            raise
        return run_pyside_app(self.config, demo=demo)


__all__ = ["PySide6Adapter"]
