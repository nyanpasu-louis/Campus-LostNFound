# 开发指南

## 1. 环境要求

- Python **3.11 或 3.12**（团队统一使用 3.12 开发；3.13+ 未验证）
- Git
- 可选：AI 依赖（PyTorch、cn_clip）、UI 依赖（Streamlit 或 PySide6）
- 无需网络即可开发与运行基础功能

跨平台完整命令见 [CROSS_PLATFORM_GUIDE.md](CROSS_PLATFORM_GUIDE.md)。

## 2. 初始化

```bash
# 1. 创建虚拟环境（示例：macOS/Linux；Windows 见跨平台文档）
python3.12 -m venv .venv
source .venv/bin/activate

# 2. 安装开发依赖
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt

# 3. 本地环境变量
cp .env.example .env

# 4. 初始化目录与数据库
python scripts/init_project.py

# 5. 检查环境
python scripts/check_environment.py

# 6. 运行测试
python -m pytest
```

`scripts/init_project.py` 是幂等的，可重复执行；不会覆盖已有数据库数据。

## 3. 配置体系

### 3.1 优先级

```text
内置默认值（app/core/config.py: DEFAULT_CONFIG）
    ↓ 被覆盖
config.json
    ↓ 被覆盖
环境变量（.env 或系统环境）
```

`config.json` 与内置默认值必须一致（`tests/test_config.py` 会校验）。

### 3.2 关键配置项

| 配置项 | 说明 |
| --- | --- |
| `app.*` | 名称、版本、环境（development/testing/production） |
| `paths.*` | 数据、数据库、图片、特征、模型、日志、导出目录 |
| `ai.model_name` / `ai.model_dir` | Chinese-CLIP 名称（`RN50`）与本地权重目录（默认 `data/clipcn`） |
| `ai.device` | `auto` / `cpu` / `cuda` / `mps` |
| `ai.max_image_size_mb` / `ai.allowed_image_formats` | 上传限制 |
| `matching.weights.*` | 图文/类别/时间/地点融合权重（总和需 > 0） |
| `matching.candidate_limit` | 候选展示上限 |
| `matching.low_confidence_threshold` | 低可信阈值 |
| `ui.framework` | `unset` / `streamlit` / `pyside6` |
| `llm.*` | 是否启用、地址、模型、超时、重试；`api_key_env` 只存变量名 |
| `logging.*` | 级别、文件名、大小、轮转数量 |

### 3.3 环境变量

常用变量（详见 `.env.example`）：

```text
CAMPUS_LOST_FOUND_CONFIG_FILE
CAMPUS_LOST_FOUND_DATA_DIR
CAMPUS_LOST_FOUND_MODEL_DIR
CAMPUS_LOST_FOUND_DEVICE
CAMPUS_LOST_FOUND_UI_FRAMEWORK
CAMPUS_LOST_FOUND_LOG_LEVEL
CAMPUS_LOST_FOUND_LLM_ENABLED
CAMPUS_LOST_FOUND_LLM_BASE_URL
CAMPUS_LOST_FOUND_LLM_MODEL
CAMPUS_LOST_FOUND_LLM_API_KEY      # 仅此变量保存密钥
```

**禁止**把 API Key 写入 `config.json`、源码、测试或提交到 Git。

## 4. 常用命令

| 命令 | 用途 |
| --- | --- |
| `python scripts/init_project.py` | 创建目录、`.env`、数据库表 |
| `python scripts/check_environment.py` | 环境与依赖检查 |
| `python scripts/check_resources.py` | 磁盘、缓存、模型、数据库状态 |
| `python main.py --check-only` | 启动检查 |
| `python main.py --require-model` | 启动并要求模型可用 |
| `python -m pytest` | 全部测试 |
| `python -m pytest tests/test_config.py -q` | 单个测试文件 |
| `python -m ruff check .` | 代码检查 |
| `python -m ruff format .` | 格式化（如团队采用） |
| `python -m mypy app` | 类型检查（渐进式） |

## 5. 编码规范

1. **Python 3.11+ 语法**，所有公共函数/方法带类型注解。
2. 每个模块必须有模块级 docstring；公共接口有函数/类 docstring。
3. 统一使用 `pathlib.Path`，禁止硬编码 `/` 或 `\\` 平台路径。
4. 文件读写显式 `encoding="utf-8"`；CSV 使用 `newline=""`。
5. 时间统一 UTC；展示层再转本地时区。
6. 业务错误使用 `AppError` 子类，不用裸 `Exception`。
7. 日志使用 `get_logger(__name__)`；脚本可用 `print` 输出面向用户的结果。
8. 不在导入期做重活（加载模型、连接数据库、读取网络）。
9. 可选依赖在函数内部延迟导入（Pillow、numpy、torch、UI 框架）。
10. 依赖方向必须遵守 `PROJECT_ARCHITECTURE.md`；跨层类型提示可用 `TYPE_CHECKING`。
11. 不提交密钥、数据库、图片、模型权重、缓存。

### 命名

- 模块/函数/变量：`snake_case`
- 类：`PascalCase`
- 常量：`UPPER_SNAKE_CASE`
- 私有属性：`_leading_underscore`

### 注释

- 只在需要解释“为什么”或业务约束时写注释；
- TODO 必须带负责人：`TODO(成员N)：...`；
- 不写与代码重复的无意义注释。

## 6. 错误处理与日志

- 底层异常在边界处转换为 `AppError` 子类；
- UI 只处理 `AppError`，不感知 `sqlite3.Error`、`requests` 异常等；
- 日志不得包含密码、完整 API Key、完整个人信息；
- LLM/网络失败记录 warning 并降级，不吞掉数据校验错误；
- 数据库写操作使用事务，失败回滚。

## 7. 添加新模块的步骤

1. 确认它属于哪一层，检查依赖方向；
2. 在 `docs/MODULE_RESPONSIBILITIES.md` 与 `docs/API_INTERFACE.md` 登记职责与接口；
3. 创建模块文件（模块 docstring + 类型注解 + TODO 负责人）；
4. 如需配置项，先更新 `DEFAULT_CONFIG` 与 `config.json`，再更新校验；
5. 补充最小必要测试（覆盖新增行为与边界）；
6. 运行 `python -m pytest`、`python -m ruff check .`、`python scripts/check_environment.py`；
7. 提交 PR（见 `TEAM_COLLABORATION.md`）。

## 8. 测试规范

- 使用 `pytest`，测试放在 `tests/`，文件名 `test_*.py`；
- 使用 `tmp_path`，不写入真实 `data/`；
- 不依赖真实网络、真实模型权重、真实用户数据；
- 外部依赖用协议/假实现替换；
- 测试公共契约与边界条件，不测试实现细节；
- 当前基础设施测试：配置、路径、权限、存储、匹配领域不变量、集成降级。

## 9. 完成标准（Definition of Done）

- [ ] 功能符合 `API_INTERFACE.md` 契约
- [ ] 权限在服务层校验
- [ ] 错误类型与日志符合规范
- [ ] 新增/修改行为有针对性测试
- [ ] `python -m pytest` 通过
- [ ] `python -m ruff check .` 通过（或说明豁免）
- [ ] `python scripts/check_environment.py` 通过（无致命项）
- [ ] 文档（架构/接口/数据库）同步更新
- [ ] 未提交任何密钥、运行数据或模型权重

## 10. 常见问题

**Q：`python main.py` 提示“尚未选择 UI 框架”？**
在 `config.json` 设置 `"ui": {"framework": "streamlit"}`，或设置
`CAMPUS_LOST_FOUND_UI_FRAMEWORK=streamlit`，并安装对应可选依赖：
`python -m pip install -e ".[streamlit]"`。

**Q：启动检查提示数据库未初始化？**
运行 `python scripts/init_project.py`。

**Q：模型目录为空能否开发？**
可以。系统以降级模式运行；`python main.py --check-only` 会给出 warning。
只有 `--require-model` 才会把模型缺失视为错误。

**Q：配置 JSON 报错？**
错误信息会包含文件名与行列号。可用 `python -m json.tool config.json` 校验。

**Q：SQLite 报 `database is locked`？**
确认没有多个进程长时间占用；WAL 与 `busy_timeout` 已启用。Windows 下注意同步盘/杀毒软件锁文件。
