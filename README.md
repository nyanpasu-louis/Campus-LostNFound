# 校园寻物通

基于本地图文匹配的校园失物招领系统。

## 桌面版

Windows 用户双击 [demo.bat](demo.bat) 即可演示账号权限。登录页可一键填入普通用户或管理员的凭据。关闭应用后演示数据清空。详见[演示步骤和界面截图](docs/ACCOUNT_DEMO.md)。

双击 [start.bat](start.bat) 进入正式模式。首次由本机负责人创建管理员，后续注册的账号默认为普通用户。数据保存在本机。

使用 Python 3.11 或 3.12 手动启动也可以。

```powershell
python -m pip install -e ".[pyside6]"
python main.py --demo
```

去掉 `--demo` 即可启动正式模式。

## 电子宠物

![Stone Badge](https://stone.professorlee.work/api/stone/nyanpasu-louis/Campus-LostNFound)
