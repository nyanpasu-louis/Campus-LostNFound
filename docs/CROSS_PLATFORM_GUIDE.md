# 跨平台开发指南（macOS / Windows）

本项目要求同一份代码在 **macOS** 与 **Windows 10/11** 上分别开发和运行。
所有路径使用 `pathlib.Path`，管理脚本使用 Python，不依赖 bash 专属命令。

---

## 1. 统一环境

| 项目 | 要求 |
| --- | --- |
| Python | 3.11 或 3.12（团队统一 3.12） |
| 包管理 | `venv` + `pip` |
| 数据库 | Python 标准库 SQLite |
| 配置编码 | UTF-8 |
| 换行 | Git 默认处理；源码统一 LF，Windows 由 Git 转换 |

---

## 2. macOS

### 2.1 检查 Python

```bash
cd /path/to/campus_lost_found
python3 --version
python3.12 --version || echo "请安装 Python 3.12：brew install python@3.12"
```

### 2.2 创建并激活虚拟环境

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python --version    # 应为 3.12.x
```

### 2.3 安装依赖

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

AI 依赖（可选，需先按 2.6 安装 PyTorch）：

```bash
python -m pip install -r requirements-ai.txt
```

模型权重（可选）：将 `clip_cn_rn50.pt` 放入 `data/clipcn/`（默认 `ai.model_dir`），
或用 `CAMPUS_LOST_FOUND_MODEL_DIR` 指定其他目录。项目不会自动下载权重。

UI 依赖（二选一）：

```bash
python -m pip install -e ".[streamlit]"   # 或
python -m pip install -e ".[pyside6]"
```

### 2.4 环境变量

```bash
cp .env.example .env
# 编辑 .env：按需填写 CAMPUS_LOST_FOUND_MODEL_DIR、UI 框架、LLM 配置
```

### 2.5 初始化、检查、测试、启动

```bash
python scripts/init_project.py
python scripts/check_environment.py
python -m pytest
python main.py --check-only
python main.py                     # 需先选择 UI 框架
```

### 2.6 PyTorch（Apple Silicon / Intel Mac）

```bash
# Apple Silicon 与 Intel Mac 均可使用默认 wheel
python -m pip install torch torchvision
```

- 确认设备：`python -c "import torch; print(torch.backends.mps.is_available())"`
  （Apple Silicon 上为 `True` 时可使用 MPS）；
- 模型配置中 `ai.device` 可设为 `auto` / `cpu` / `mps`；
- 不要固定某个旧版 torch；以所选 Chinese-CLIP 版本与 Python 版本的兼容性为准。

---

## 3. Windows 10 / 11

以下命令在 **PowerShell** 中执行。

### 3.1 检查 Python

```powershell
cd C:\path\to\campus_lost_found
py --list
py -3.12 --version
```

若未安装，可从 https://www.python.org/downloads/windows/ 安装，安装时勾选
“Add python.exe to PATH”。

### 3.2 创建并激活虚拟环境

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python --version
```

> 若使用 `cmd.exe`，激活命令为 `.\.venv\Scripts\activate.bat`。
> `Set-ExecutionPolicy -Scope Process` 只影响当前窗口，不会修改系统全局策略。

### 3.3 安装依赖

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

AI / UI 依赖（可选）：

```powershell
python -m pip install -r requirements-ai.txt
python -m pip install -e ".[streamlit]"   # 或 ".[pyside6]"
```

模型权重（可选）：将 `clip_cn_rn50.pt` 放入 `data\clipcn\`（默认 `ai.model_dir`），
或设置 `CAMPUS_LOST_FOUND_MODEL_DIR` 指向其他目录。

### 3.4 环境变量

```powershell
Copy-Item .env.example .env
# 用编辑器修改 .env
```

注意：PowerShell 中不要使用 `set VAR=value`（那是 cmd 语法）；本项目统一读取 `.env`，
无需在 PowerShell 中逐条设置。

### 3.5 初始化、检查、测试、启动

```powershell
python scripts\init_project.py
python scripts\check_environment.py
python -m pytest
python main.py --check-only
python main.py
```

### 3.6 PyTorch（CPU / NVIDIA CUDA）

不要在依赖文件中写死 CUDA 版本。请打开官方安装选择器：
https://pytorch.org/get-started/locally/

示例（仅示意，版本号请以官网当前推荐为准）：

```powershell
# CPU
python -m pip install torch torchvision

# NVIDIA GPU（示例：CUDA 12.x，按官网命令替换）
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
```

安装后验证：

```powershell
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

---

## 4. 平台差异与处理原则

### 4.1 路径

- 所有路径使用 `pathlib.Path`；
- 配置中的路径由 `app/core/paths.py` 统一解析：支持 `~`、相对路径（相对项目根）与绝对路径；
- 禁止在业务代码中出现 `C:\...`、`/Users/...` 或手工拼接分隔符；
- Windows 建议开启长路径支持（深目录 + 模型缓存可能超过 260 字符）。

### 4.2 编码

- `config.json`、`.env`、日志、CSV、JSON 导出统一 UTF-8；
- Python 默认 UTF-8 源码；读取文件时显式指定 `encoding="utf-8"`；
- Windows 控制台若显示中文乱码，可执行 `chcp 65001`，或使用 Windows Terminal；
- CSV 如需用 Excel 打开中文，后续导出可考虑 `utf-8-sig`（由导出功能负责人决定）。

### 4.3 SQLite 文件锁

- 已启用 WAL 与 `busy_timeout`；
- 不要在服务运行时直接复制 `.db` 文件；使用 SQLite 在线备份 API；
- Windows 上同步盘（OneDrive/Dropbox）和杀毒软件可能短暂锁定文件；
- 多进程并发写同一数据库时，捕获 `database is locked` 并提示重试；
- `data/` 不要放在网络共享盘上运行。

### 4.4 虚拟环境

| 平台 | 创建 | 激活 |
| --- | --- | --- |
| macOS | `python3.12 -m venv .venv` | `source .venv/bin/activate` |
| Windows PowerShell | `py -3.12 -m venv .venv` | `.\.venv\Scripts\Activate.ps1` |
| Windows CMD | `py -3.12 -m venv .venv` | `.\.venv\Scripts\activate.bat` |

`.venv/` 已在 `.gitignore` 中忽略。

### 4.5 文件权限与删除

- Windows 文件被占用时删除会失败，捕获 `PermissionError` 并提示关闭占用程序；
- macOS 上传目录若位于“桌面/文稿”，首次访问可能触发系统权限弹窗；
- 数据目录可通过 `CAMPUS_LOST_FOUND_DATA_DIR` 指向用户数据目录。

### 4.6 网络与 LLM API

- 所有请求必须设置连接/读取超时；
- 仅对超时、5xx、429 做有限重试（建议最多 2 次，指数退避）；
- 失败时使用 `DisabledLLMClient` 或返回 `None`，保留原始描述；
- 代理环境（校园网/公司网络）由用户自行配置系统代理或 `HTTPS_PROXY`；
- 不得让发布、浏览、认领流程依赖 LLM 可用性。

---

## 5. 跨平台自查清单

- [ ] 代码中没有平台专属路径字符串
- [ ] 新增文件读写显式 UTF-8
- [ ] 新增子进程/命令使用 `sys.executable` 或跨平台 Python 脚本
- [ ] 新增依赖在 macOS 与 Windows 均可安装（或文档说明差异）
- [ ] 涉及 PyTorch 的说明未写死单一 CUDA wheel
- [ ] 测试在两个平台均可运行
- [ ] 未提交 `.venv`、`data/` 内容、日志、数据库、模型权重
