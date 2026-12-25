# 项目架构说明

本文档描述「校园寻物通」的整体分层、模块边界、依赖方向与关键设计决策。
本文记录项目初期确定的分层约定。当前仓库已在该结构上接入本地匹配、排序器、SQLite
持久化与 PySide 业务闭环，运行功能请参阅[本地验证与使用说明](LOCAL_VALIDATION_DEMO.md)。

---

## 1. 目标与边界

### 1.1 核心场景

1. 拾得者拍摄物品照片，发布招领信息。
2. 失主通过文字描述、旧照片或两者结合寻找物品。
3. 本地 Chinese-CLIP 计算图文相似度。
4. 融合类别、时间、地点进行候选排序。
5. 向失主展示候选与匹配依据。
6. 失主提交认领申请，拾得者人工核验。
7. 实际交还完成后正式结案。
8. 云端 LLM 仅辅助整理自然语言描述，不参与所有权判定。

### 1.2 本阶段边界

允许：目录、包结构、接口与类型注解、配置、日志骨架、数据库表结构、UI 适配层骨架、测试与文档。

禁止：完整登录注册、完整 CRUD、模型加载与推理、特征提取算法、匹配算法、LLM 网络请求、完整 UI、认领流程实现、虚假数据、模型权重下载、擅自改变技术路线。

---

## 2. 分层与依赖方向

```text
┌───────────────────────────────────────────────┐
│                    UI 层                      │
│  ui_factory / adapters / pages / common       │
└──────────────────────┬────────────────────────┘
                       │ 只调用业务服务
┌──────────────────────▼────────────────────────┐
│                 业务服务层                    │
│  auth / permission / lost / found / matching  │
│  claim / admin                                │
└──────────┬───────────────────┬────────────────┘
           │                   │
┌──────────▼────────┐ ┌────────▼─────────┐ ┌──────────────┐
│    AI 核心层      │ │   数据存储层     │ │ API 集成层   │
│ model / feature   │ │ database / repo  │ │ llm / parser │
│ filter / rank     │ │ file storage     │ │ validator    │
└──────────┬────────┘ └────────┬─────────┘ └──────┬───────┘
           └───────────────────┴──────────────────┘
                               │
┌──────────────────────────────▼────────────────┐
│              公共基础设施层                   │
│  config / paths / logger / exceptions         │
│  validators / startup                         │
└───────────────────────────────────────────────┘

共享内核：app/models（各层均可依赖，但 models 不依赖任何上层）
工具：app/utils（无业务状态的纯函数）
```

### 2.1 依赖规则

| 规则 | 说明 |
| --- | --- |
| UI → 服务 | UI 只能调用业务服务，禁止直接连接数据库或调用模型 |
| 服务 → AI / 存储 / 集成 | 由服务层编排，各下层互不越界 |
| AI ↛ 数据库 | AI 层只处理传入的数据，不修改业务数据库 |
| 集成 ↛ 数据库 | LLM 层不决定所有权、不写入业务数据 |
| 存储 ↛ UI | 数据层不感知界面 |
| 所有层 → core / models / utils | 公共基础设施无业务依赖，可被安全引用 |
| models ↛ 任何上层 | 领域模型只表达数据结构与不变量 |

`tests/test_*` 与 `scripts/*` 可以组合依赖多个模块，但脚本不得实现业务逻辑。

### 2.2 防止循环导入

- 跨层引用使用构造函数注入（依赖倒置）；
- 仅用于类型提示的依赖放在 `TYPE_CHECKING` 块内；
- UI 适配器在 `ui_factory` 内部延迟导入；
- 不设置模块级全局单例，避免导入期副作用。

---

## 3. 目录与模块

```text
app/
├── core/                    # 公共基础设施
│   ├── config.py            # 配置读取/校验/读写（含 env 覆盖）
│   ├── paths.py             # 跨平台路径解析与目录创建
│   ├── logger.py            # 滚动日志与统一格式
│   ├── exceptions.py        # 统一异常体系（含错误码）
│   ├── validators.py        # 通用输入校验
│   └── startup.py           # 启动检查（Python/SQLite/目录/DB/模型/LLM/可选依赖）
├── models/                  # 共享领域模型
│   ├── user.py              # User / UserRole / UserSession
│   ├── description.py       # 原始描述 + 待确认结构化字段
│   ├── lost_item.py         # 寻物记录与状态
│   ├── found_item.py        # 招领记录与状态
│   ├── claim.py             # 认领申请与状态机
│   ├── matching.py          # 查询、评分明细、候选、结果
│   ├── ai_task.py           # AI 任务记录
│   └── operation_log.py     # 操作日志
├── storage/                 # 持久化
│   ├── database.py          # 连接、事务、查询封装
│   ├── db_initializer.py    # DDL、索引、schema 版本
│   ├── repositories/        # 各实体仓储（SQL 仅在此层）
│   └── file_storage.py      # 图片路径与校验
├── services/                # 业务编排与权限
├── ai/                      # 本地图文能力
│   ├── model_manager.py     # Chinese-CLIP 生命周期
│   ├── image_processor.py   # 图片校验/预处理
│   ├── feature_extractor.py # 图片/文本特征
│   ├── feature_cache.py     # 按内容哈希缓存
│   ├── candidate_filter.py  # 候选筛选（不访问 DB）
│   ├── similarity.py        # 余弦/归一化/类别/时间/地点分
│   ├── ranking.py           # 权重融合与排序
│   └── matching_explainer.py# 可解释依据与免责语
├── integrations/            # 外部服务
│   ├── llm_client.py        # 协议、离线空实现、HTTP 骨架
│   ├── description_parser.py# 描述整理与降级
│   └── response_validator.py# 白名单校验
├── ui/                      # 界面适配层
│   ├── ui_factory.py
│   ├── common/              # Page 枚举与标题
│   ├── pages/               # 页面实现目录
│   └── adapters/            # base / streamlit / pyside6
├── analytics/               # 离线评估（指标/评估器/可视化）
└── utils/                   # 时间、图片、导出工具
```

---

## 4. 核心数据流

### 4.1 发布招领

```text
UI
 └─ FoundItemService.publish(actor, ...)
     ├─ PermissionService.require(actor, PUBLISH_FOUND_ITEM)
     ├─ validators 校验标题/描述/类别/地点
     ├─ ImageStorage.save_image(...)          # 返回相对路径
     ├─ （可选）FeatureExtractor.extract(...) # 生成并缓存特征
     ├─ FoundItemRepository.add(item)
     └─ LogRepository.append(...)
```

### 4.2 寻物匹配

```text
UI
 └─ MatchingService.find_candidates(actor, MatchQuery)
     ├─ 权限与参数校验
     ├─ FoundItemRepository.list_open_candidates(...)
     ├─ CandidateFilter.filter(...)           # 类别/时间窗口
     ├─ ImageFeatureExtractor / TextFeatureExtractor
     ├─ SimilarityCalculator                  # 原始 → 归一化 → 辅助分
     ├─ CandidateRanker.final_score/rank      # 业务融合排序
     ├─ MatchingExplainer.explain             # 可解释依据
     └─ MatchResult（degraded 标记模型缺失）
```

模型不可用时返回 `model_available=False` 的结果并携带 `warnings`，不得阻断发布、浏览、认领等基础流程。

### 4.3 认领与结案

```text
失主 submit ──> pending_review
拾得者/管理员 review(approved=True) ──> approved（招领记录 reserved）
拾得者/管理员 complete_handover ──> completed（正式结案）
                    │
                    ├─ reject ──> rejected
                    └─ cancel ──> cancelled
```

`approved` 不等于交还完成；UI 必须分别展示“已同意认领”和“已完成交还”。

---

## 5. 关键设计决策

1. **共享内核**：`app/models` 定义所有跨模块数据结构，禁止各成员自行定义不兼容的数据类。
2. **UI 适配层**：`BaseUIAdapter` 固定入口，Streamlit / PySide6 各自实现；业务代码不引用任何 UI 框架。
3. **构造注入**：服务与仓储通过构造函数接收依赖，便于替换与测试，避免全局状态。
4. **配置与密钥分离**：`config.json` 保存非敏感配置；环境变量保存密钥；配置模块只暴露环境变量名称。
5. **评分口径分层**：`model_similarity`（[-1,1]）→ `normalized_similarity`（[0,1]）→ `final_score`（业务排序），任何一层都不得称为“相同概率”。
6. **认领双状态**：`approved` 与 `completed` 分离，反映“同意认领”和“实际交还”两种事实。
7. **原始描述不可覆盖**：`LostItem/FoundItem.raw_description` 永久保留；LLM 结果仅为待确认字段。
8. **SQL 只存在于仓储层**：服务层不拼 SQL，AI 层不访问数据库。
9. **权限在服务层**：`PermissionService` 提供角色-操作映射与所有权校验，UI 隐藏按钮只是体验优化。
10. **离线优先**：LLM 未配置时使用 `DisabledLLMClient`；模型缺失时匹配结果标记 `degraded`；基础业务不依赖网络。
11. **跨平台脚本**：管理操作使用 Python 脚本，不要求 bash；文档分别提供 PowerShell 与 macOS 命令。

---

## 6. 相对建议目录的调整记录

| 调整 | 原因 |
| --- | --- |
| 新增 `app/models/description.py` | `StructuredDescription` 同时被寻物、招领、LLM 校验使用，独立文件避免跨模型互相导入 |
| 新增 `app/models/operation_log.py` | 操作日志是跨模块共享的领域数据，不应由仓储层临时定义 |
| 新增 `requirements-ai.txt` | AI 依赖与基础依赖分离；PyTorch 需按平台单独安装，避免写死不兼容命令 |
| 本地 AI 模型定为 Chinese-CLIP RN50 | `clip_cn_rn50.pt` 体积与推理成本更适合校园部署；`ai.model_name=RN50`，默认权重目录 `data/clipcn/`，AI 依赖改用官方 `cn_clip` |
| UI 依赖放入 `pyproject.toml` 的可选组（`streamlit` / `pyside6`） | 两种 UI 互斥，避免同时安装两套完整框架 |
| `config.json` 增加 `logging` 段 | 日志级别、文件大小与轮转数量需要可配置 |
| `config.json` 增加 `llm` 段的 `api_key_env` | 只保存环境变量名，不保存密钥 |
| `permission_service.py` 在本阶段实现静态角色映射 | 权限是安全边界，先固定契约，认证与会话后续实现 |
| 基础设施（config/paths/DB/validators/权限）提供实现与测试 | 保证项目可导入、可初始化、可回归验证；不涉及业务功能 |

以上调整不改变模块边界与技术路线。

---

## 7. 验收清单

- [x] 项目目录完整创建
- [x] Python 包结构完整（所有包含 `__init__.py`）
- [x] 关键模块文件已创建
- [x] 各模块职责清晰（见 `MODULE_RESPONSIBILITIES.md`）
- [x] 关键接口具有类型注解和文档字符串
- [x] 配置文件具备默认结构（`config.json` 与内置默认值一致，有测试保障）
- [x] API 密钥不出现在源码或配置文件中
- [x] `.gitignore` 忽略虚拟环境、缓存、数据库、上传图片、模型与密钥
- [x] 依赖文件已创建（基础/开发/AI；UI 通过可选组）
- [x] README 已说明项目基本信息
- [x] 架构、模块职责、团队分工文档已创建
- [x] macOS 与 Windows 开发文档已创建
- [x] 测试目录与测试骨架已创建
- [x] 不存在明显循环导入
- [x] 项目基础包可以通过导入（`python -c "import app"`）

验证命令：

```bash
python scripts/check_environment.py
python -m pytest
python main.py --check-only
python -c "import app; print(app.__version__)"
```
