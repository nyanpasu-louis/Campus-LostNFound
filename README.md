# 校园寻物通（UI-test分支）

![Stone Badge](https://stone.professorlee.work/api/stone/nyanpasu-louis/Campus-LostNFound)

基于**本地图文匹配**的校园失物招领系统。当前分支提供 **PySide6 桌面匹配工作台**。可浏览拾得样本、提交文字或照片查询，并在同一窗口查看候选排名和匹配依据。账号、失物发布与认领流程仍处于接口阶段。


## 启动桌面工作台

Windows 上安装 Python 3.11 或 3.12 后，双击 [start.bat](start.bat)。脚本会准备虚拟环境、安装依赖并启动桌面界面。点击「填入示例」和「开始匹配」可以试用内置样本。

启用本地图文模型时，将 `clip_cn_rn50.pt` 放在 `data/clipcn/`。数据来源、界面操作和手动安装方式见 [本地验证文档](docs/LOCAL_VALIDATION_DEMO.md)。
