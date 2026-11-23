# 校园寻物通

基于**本地图文匹配**的校园失物招领系统。拾得者发布招领信息，失主通过文字描述、旧照片或两者结合检索可能匹配的物品；系统使用本地 Chinese-CLIP 计算图文相似度，并结合类别、时间、地点进行候选排序与解释。

> 当前阶段：**项目工程初始化与整体架构搭建**。目录、模块骨架、配置、开发规范与文档已完成；业务功能、模型推理、UI 页面均未实现。

## 核心原则

- AI 只提供匹配线索，**不自动确认物品归属**；认领必须由拾得者人工核验。
- 本地图文匹配是核心 AI 功能；云端 LLM 仅辅助整理自然语言描述，不是运行的必要条件。
- 无网络、无 LLM API 或模型权重缺失时，系统仍保留基础业务功能（发布、浏览、认领流程）。
- 普通用户与管理员是两种权限身份；失主与拾得者是普通用户在不同业务中的角色。
- 权限判断在 Python 业务层完成，不能只依赖 UI 隐藏按钮。
- 原始描述与 LLM 整理后的字段分开保存；LLM 输出必须经校验并等待用户确认。
- `APPROVED`（同意认领）与 `COMPLETED`（实际交还完成）是两个不同状态。

## 技术栈

| 项目 | 选择 |
| --- | --- |
| 语言 | Python 3.11 / 3.12（统一使用 3.12 开发） |
| 数据库 | SQLite（标准库 `sqlite3`） |
| 本地 AI | Chinese-CLIP RN50（官方 `cn_clip`，权重 `clip_cn_rn50.pt` 放入 `data/clipcn/`） |
| 文件处理 | Pillow、NumPy（可选依赖延迟导入） |
| UI | 待定：Streamlit 或 PySide6（通过适配层隔离） |
| 配置 | `config.json` + `.env`（密钥只放环境变量） |
| 测试 | pytest |

## 目录速览

```text
app/
├── core/          # 配置、路径、日志、异常、校验、启动检查
├── models/        # 领域模型（共享内核）
├── storage/       # SQLite 连接、表结构、仓储、图片文件管理
├── services/      # 业务服务与权限判断
├── ai/            # 模型管理、特征提取、候选筛选、相似度、排序、解释
├── integrations/  # LLM 客户端、描述整理、输出校验
├── ui/            # UI 适配层（factory + adapters + pages）
├── analytics/     # 离线评估与可视化
└── utils/         # 时间、图片、导出工具
tests/             # pytest 测试
scripts/           # 跨平台 Python 管理脚本
docs/              # 架构、数据库、接口、开发与协作文档
data/              # 运行时数据（数据库/图片/特征/模型/日志/导出，内容不入库）
```

完整分层、依赖方向与数据流见 [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md)。

## 快速开始

### macOS

```bash
cd /path/to/campus_lost_found
python3.12 --version                  # 需要 3.11 或 3.12
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
cp .env.example .env
python scripts/init_project.py
python scripts/check_environment.py
python -m pytest
python main.py --check-only
```

### Windows 10 / 11（PowerShell）

```powershell
cd C:\path\to\campus_lost_found
py -3.12 --version                    # 需要 3.11 或 3.12
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
python scripts\init_project.py
python scripts\check_environment.py
python -m pytest
python main.py --check-only
```

详细差异（PyTorch、Apple Silicon / CUDA、路径、编码、SQLite 文件锁）见
[docs/CROSS_PLATFORM_GUIDE.md](docs/CROSS_PLATFORM_GUIDE.md)。

> 模型权重：将 `clip_cn_rn50.pt` 放入 `data/clipcn/`（默认 `ai.model_dir`），或用
> `CAMPUS_LOST_FOUND_MODEL_DIR` 指定其他目录。项目不会自动下载权重；缺失时以无 AI 的降级模式运行。

> 未选择 UI 框架时 `python main.py` 会提示在 `config.json` 的 `ui.framework`
> 或环境变量 `CAMPUS_LOST_FOUND_UI_FRAMEWORK` 中选择 `streamlit` / `pyside6`。

## 常用命令

| 命令 | 说明 |
| --- | --- |
| `python scripts/init_project.py` | 创建目录、复制 `.env`、初始化 SQLite 表结构（幂等） |
| `python scripts/check_environment.py` | 检查 Python、配置、目录、数据库、模型与依赖 |
| `python scripts/check_resources.py` | 检查磁盘空间、缓存、模型与数据库大小 |
| `python main.py --check-only` | 运行启动检查（不启动 UI） |
| `python -m pytest` | 运行测试 |
| `python -m ruff check .` | 代码检查 |
| `python -m mypy app` | 类型检查（逐步收紧） |

## 配置与密钥

- 运行配置：`config.json`（UTF-8），字段说明见 [docs/DEVELOPMENT_GUIDE.md](docs/DEVELOPMENT_GUIDE.md)。
- 本地环境变量：复制 `.env.example` 为 `.env`；`.env` 不提交。
- **API Key 不得写入 `config.json` 或源码**，只通过 `CAMPUS_LOST_FOUND_LLM_API_KEY`（名称可在 `llm.api_key_env` 中配置）读取。
- 运行时数据与模型权重均位于 `data/`（可被环境变量覆盖），不写入源码目录。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md) | 分层架构、依赖规则、数据流、设计决策与调整记录 |
| [MODULE_RESPONSIBILITIES.md](docs/MODULE_RESPONSIBILITIES.md) | 每个目录/模块的职责、依赖与负责人 |
| [DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | 表结构、状态机、索引、文件存储与备份 |
| [API_INTERFACE.md](docs/API_INTERFACE.md) | 模块间接口契约、LLM 结构化输出白名单 |
| [DEVELOPMENT_GUIDE.md](docs/DEVELOPMENT_GUIDE.md) | 环境、配置、编码规范、测试与完成标准 |
| [CROSS_PLATFORM_GUIDE.md](docs/CROSS_PLATFORM_GUIDE.md) | macOS / Windows 完整开发说明 |
| [TEAM_COLLABORATION.md](docs/TEAM_COLLABORATION.md) | 五人分工、文件所有权、分支与集成流程 |

## 团队分工

| 成员 | 方向 | 主要目录 |
| --- | --- | --- |
| 成员1 | 本地 AI | `app/ai/`（模型、图片处理、特征、缓存） |
| 成员2 | 匹配与评估 | `app/ai/`（筛选、融合、排序、解释）、`app/analytics/`、`matching_service.py` |
| 成员3 | 界面与权限 | `app/ui/`、`auth_service.py`、`permission_service.py` |
| 成员4 | 数据与业务 | `app/models/`、`app/storage/`、寻物/招领/认领/管理员服务 |
| 成员5 | API 与集成 | `app/integrations/`、`app/core/`、`scripts/`、导出与配置日志 |

详见 [docs/TEAM_COLLABORATION.md](docs/TEAM_COLLABORATION.md)。

## 安全与合规

- 不提交虚拟环境、缓存、数据库、用户上传图片、模型权重与任何密钥。
- 不生成或提交虚假业务数据。
- 日志不得记录密码、完整 API Key 或敏感个人信息。
- LLM 输出属于不可信输入，必须通过白名单校验，禁止包含所有权/概率判断字段。
