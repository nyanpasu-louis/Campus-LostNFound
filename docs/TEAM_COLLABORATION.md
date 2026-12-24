# 团队协作规范

项目由 5 名成员共同开发。本文档定义分工、文件所有权、接口冻结范围、分支策略与集成流程。

---

## 1. 成员分工与文件所有权

| 成员 | 方向 | 负责目录/文件 | 主要交付 |
| --- | --- | --- | --- |
| 成员1 | 本地 AI | `app/ai/model_manager.py`、`image_processor.py`、`feature_extractor.py`、`feature_cache.py`、`app/utils/image_utils.py`、`requirements-ai.txt`、`data/models/`、`data/clipcn/` | 模型加载、图片预处理、图文特征、特征缓存 |
| 成员2 | 匹配与评估 | `app/ai/candidate_filter.py`、`similarity.py`、`ranking.py`、`matching_explainer.py`、`app/analytics/**`、`app/services/matching_service.py`、`tests/test_matching.py` | 候选筛选、时间/地点融合、排序解释、离线评估 |
| 成员3 | 界面与权限 | `app/ui/**`、`app/services/auth_service.py`、`permission_service.py`、`tests/test_permissions.py` | UI 页面、登录注册、改密、用户/管理员权限 |
| 成员4 | 数据与业务 | `app/models/**`、`app/storage/**`、`app/services/lost_item_service.py`、`found_item_service.py`、`claim_service.py`、`admin_service.py`、`tests/test_storage*.py`、`tests/test_validation_archive.py` | SQLite、CRUD、发布/认领/状态、备份恢复、原型档案迁移 |
| 成员5 | API 与集成 | `app/integrations/**`、`app/core/**`、`scripts/**`、`app/utils/time_utils.py`、`export_utils.py`、`tests/test_config.py`、`test_paths.py`、`test_integrations.py`、`main.py`、`config.json`、`pyproject.toml`、`requirements*.txt` | LLM、描述整理、输出校验、配置、日志、导出、启动 |

共享但需评审：

- `app/models/**`：成员4 维护，字段变更由需求提出方与成员4 共同评审；
- `app/core/exceptions.py`：成员5 维护，新增错误码需通知全员；
- `docs/**`：对应负责人维护，架构/接口文档变更需全员知晓；
- `README.md`、`.gitignore`、`.env.example`：成员5 维护。

---

## 2. 可调用的模块

| 调用方 | 允许调用 | 禁止调用 |
| --- | --- | --- |
| UI（成员3） | `services/*`、`ui/common` | 仓储、`Database`、AI、LLM 客户端 |
| 业务服务 | 仓储、AI 接口、集成接口、core、models | UI、具体模型实现 |
| AI（成员1/2） | models、core、utils | 仓储/数据库、services、UI |
| 集成（成员5） | models、core、utils | 数据库、services、UI |
| 仓储（成员4） | models、core | services、AI、UI |
| core | 标准库 | 任何业务模块 |

依赖方向图见 `PROJECT_ARCHITECTURE.md`。发现跨层调用必须在 PR 中修正。

---

## 3. 模块输入输出约定

1. **数据结构统一**：只使用 `app/models` 中的类型；不得自定义“私有版”用户/物品/匹配结果。
2. **服务返回值**：领域模型或明确的 DTO；不返回 `sqlite3.Row`、不返回 ORM 对象。
3. **异常**：只抛 `AppError` 子类；跨模块不传递底层驱动异常。
4. **时间**：UTC `datetime`；字符串只用于持久化/展示。
5. **图片**：传相对路径；文件操作通过 `ImageStorage`。
6. **匹配结果**：必须包含 `ScoreBreakdown` 与可读 `explanation`；模型不可用时标记 `degraded`。
7. **LLM 结果**：必须经 `validate_structured_response`；原始描述单独保存。
8. **权限**：每个修改状态的服务方法先调用 `PermissionService`。

---

## 4. 必须提前统一的公共接口

以下接口视为“冻结契约”，修改需走评审：

1. `app/models/*` 的字段、枚举值与默认值；
2. 服务方法签名（`docs/API_INTERFACE.md` 第 3 节）；
3. 仓储方法签名（第 4 节）；
4. AI 协议：`ModelBackend`、`FeatureExtractor`、`SimilarityCalculator`、`CandidateRanker`；
5. LLM 结构化输出白名单与禁止字段（第 6 节）；
6. UI 页面枚举与 `BaseUIAdapter`；
7. 错误码与异常类型；
8. 配置键名与含义（`config.json` / 环境变量）。

修改流程：

```text
提出变更 → 更新 docs/API_INTERFACE.md → 在群内说明影响面
        → 修改骨架与调用点 → 补测试 → PR 评审 → 合并
```

---

## 5. 避免同时修改同一个文件

1. **按所有权分工**：只修改自己负责的文件；跨文件需求先沟通。
2. **小步提交**：一个 PR 只解决一个主题，减少冲突面。
3. **接口先行**：先合入接口骨架，再各自实现内部逻辑。
4. **格式化隔离**：禁止在功能 PR 中批量重排无关文件。
5. **共享文件约定**：
   - `app/models/*`：成员4 统一修改，其他人提交字段需求；
   - `docs/API_INTERFACE.md`：需求方起草，成员5/成员4 评审；
   - `config.json`：成员5 统一修改；
   - `pyproject.toml` / `requirements*`：成员5 统一修改（AI 依赖由成员1 提需求）。
6. **每日同步**：开始工作前先 `git pull --rebase`，结束前推送分支。

---

## 6. Git 分支与提交

### 6.1 分支模型

```text
main        稳定可运行，只接受来自 develop 的合并
develop     集成分支，日常 PR 目标
feature/<member>-<topic>   功能开发，如 feature/m1-feature-cache
fix/<topic>                缺陷修复
docs/<topic>               文档
```

- `main`、`develop` 禁止直接 push；
- 功能分支从最新 `develop` 切出；
- PR 至少 1 名评审；涉及公共接口需 2 名（含接口负责人）。

### 6.2 提交信息

```text
feat(ai): 实现图片特征批量提取
fix(storage): 处理数据库锁定重试
docs(api): 更新匹配结果字段说明
test(permissions): 补充停用账户用例
refactor(core): 统一路径解析
```

### 6.3 PR 要求

- [ ] 标题与描述说明“做了什么、为什么、影响哪些模块”
- [ ] 关联任务/Issue
- [ ] `python -m pytest` 通过
- [ ] `python -m ruff check .` 通过
- [ ] 未提交密钥、数据库、图片、模型权重、`.venv`
- [ ] 接口/配置变更已更新对应文档
- [ ] 涉及权限的改动有服务层测试

### 6.4 解决冲突

- 先 rebase 再 PR；冲突时保留双方语义，重新运行测试；
- 不确认对方意图时，联系对应负责人共同解决；
- 禁止用“接受我方全部更改”粗暴覆盖。

---

## 7. 集成与测试节奏

### 7.1 模块集成顺序

```text
core + models（已完成）
    → storage（表结构/仓储）
    → AI（模型、特征、缓存）
    → 匹配（筛选、融合、排序、解释）
    → services（发布、认领、权限）
    → integrations（LLM、降级）
    → UI（页面与交互）
```

### 7.2 每周集成检查

```bash
python scripts/init_project.py
python scripts/check_environment.py
python -m pytest
python -m ruff check .
python main.py --check-only
```

### 7.3 联调约定

- 使用临时数据库与 `tests/` 夹具，不共享个人 `data/`；
- 需要模型时，由成员1 提供权重放置说明；其他成员在无权重模式下降级联调；
- LLM 联调使用测试 Key，放在个人 `.env`，禁止提交；
- 匹配接口联调前，先对齐 `API_INTERFACE.md` 第 2/3/5 节；
- UI 联调只依赖服务接口，不直接读取数据库。

### 7.4 测试责任

| 成员 | 必须覆盖 |
| --- | --- |
| 成员1 | 图片校验、缓存键稳定性、模型不可用路径 |
| 成员2 | 分数区间、归一化、排序稳定性、低可信标记、评估指标 |
| 成员3 | 权限矩阵、停用账户、所有权校验、适配器工厂 |
| 成员4 | 建表/索引、事务回滚、状态流转、备份恢复 |
| 成员5 | 配置优先级/错误、路径、离线降级、输出白名单 |

---

## 8. 沟通与评审

- 接口变更、数据库变更、依赖变更必须在群内公告；
- 代码评审重点关注：依赖方向、权限、错误处理、数据校验、跨平台、密钥安全；
- 发现他人模块 bug：先提 Issue 并 @ 负责人；紧急修复需对方确认；
- 文档与代码不一致时，以 `docs/API_INTERFACE.md` 与 `docs/DATABASE_DESIGN.md` 为准，并尽快修正。

---

## 9. 完成定义

一个任务完成需同时满足：

1. 代码符合分层与接口契约；
2. 权限在服务层校验；
3. 有针对性测试并通过；
4. 文档同步；
5. 无敏感信息与运行数据入库；
6. 在 macOS 与 Windows 至少各有一人验证（或说明未验证原因）。
