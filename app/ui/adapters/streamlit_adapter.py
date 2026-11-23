"""Streamlit 适配器骨架。

仅在选择 Streamlit 方案时安装 ``streamlit`` 依赖（``pip install -e ".[streamlit]"``）。
"""

from __future__ import annotations

from app.ui.adapters.base_adapter import BaseUIAdapter


class StreamlitAdapter(BaseUIAdapter):
    """Streamlit 页面容器。"""

    framework_name = "streamlit"

    def run(self) -> int:
        """启动 Streamlit 应用。

        TODO(成员3)：
        1. 实现会话状态与页面导航；
        2. 页面只调用业务服务层，不直接连接数据库；
        3. 上传图片先经过业务服务校验与保存。
        """
        raise NotImplementedError("TODO(成员3)：实现 Streamlit 适配器")


__all__ = ["StreamlitAdapter"]
