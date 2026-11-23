"""PySide6 适配器骨架。

仅在选择 PySide6 方案时安装依赖（``pip install -e ".[pyside6]"``）。
"""

from __future__ import annotations

from app.ui.adapters.base_adapter import BaseUIAdapter


class PySide6Adapter(BaseUIAdapter):
    """PySide6 桌面窗口容器。"""

    framework_name = "pyside6"

    def run(self) -> int:
        """启动 Qt 事件循环。

        TODO(成员3)：
        1. 创建主窗口与页面栈；
        2. 耗时操作（特征提取、匹配）放入工作线程，避免界面卡死；
        3. 页面只调用业务服务层。
        """
        raise NotImplementedError("TODO(成员3)：实现 PySide6 适配器")


__all__ = ["PySide6Adapter"]
