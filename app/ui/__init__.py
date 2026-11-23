"""UI 适配层。

本层只负责界面渲染与交互，只能调用业务服务层，禁止直接访问数据库或模型。
当前阶段不绑定具体框架，通过 :mod:`app.ui.ui_factory` 在 Streamlit 与 PySide6
之间切换。
"""
