# 模块职责说明

本文档定义每个包的职责、可依赖对象、对外接口与负责人。修改职责边界必须先更新本文档与 `API_INTERFACE.md`。

---

## 1. 公共基础设施 `app/core/`

| 模块 | 职责 | 可依赖 | 对外接口 | 负责人 |
| --- | --- | --- | --- | --- |
| `config.py` | 读取/合并/校验配置，环境变量覆盖，配置读写 | `paths`、`exceptions` | `load_config`、`get_llm_api_key`、`ConfigManager`、配置数据类 | 成员5 |
| `paths.py` | 跨平台路径解析、目录集合与创建 | `exceptions` | `ProjectPaths`、`resolve_path`、`is_within` | 成员5 |
| `logger.py` | 统一日志格式与滚动文件 | 标准库 | `setup_logging`、`get_logger` | 成员5 |
| `exceptions.py` | 统一异常与错误码 | 无 | `AppError` 及子类 | 成员5（全员遵守） |
| `validators.py` | 用户名/密码/文本等通用校验 | `exceptions` | `validate_*` | 成员5 |
| `startup.py` | 启动环境与资源检查 | `config`、`paths`、`exceptions` | `StartupChecker`、`ensure_supported_python` | 成员5 |

**约束**：本层不得导入 `services`、`storage`、`ai`、`integrations`、`ui`。

---

## 2. 领域模型 `app/models/`

| 模块 | 职责 | 关键类型 |
| --- | --- | --- |
| `user.py` | 用户、角色、会话 | `User`、`UserRole`、`UserSession` |
| `description.py` | 原始描述与 LLM 结构化字段 | `StructuredDescription`、`DescriptionSource` |
| `lost_item.py` | 寻物记录 | `LostItem`、`LostItemStatus` |
| `found_item.py` | 招领记录 | `FoundItem`、`FoundItemStatus` |
| `claim.py` | 认领申请与状态机 | `Claim`、`ClaimStatus` |
| `matching.py` | 匹配查询/评分/候选/结果 | `MatchQuery`、`ScoreBreakdown`、`MatchCandidate`、`MatchResult` |
| `ai_task.py` | AI 任务状态 | `AITask`、`AITaskType`、`AITaskStatus` |
| `operation_log.py` | 操作日志 | `OperationLog` |

**约束**：
- 所有层可依赖 models；models 不得依赖任何上层；
- 字段变更属于公共接口变更，必须走接口评审（见 `TEAM_COLLABORATION.md`）；
- 模型可做数据不变量校验（如评分区间、必填文本），但不做权限与业务编排。

**负责人**：成员4（主），相关字段由对应功能成员提出变更。

---

## 3. 数据存储 `app/storage/`

| 模块 | 职责 | 对外接口 |
| --- | --- | --- |
| `database.py` | SQLite 连接、事务、查询封装、错误转换 | `Database` |
| `db_initializer.py` | 建表、索引、schema 版本 | `initialize_database`、`SCHEMA_VERSION`、`list_tables` |
| `repositories/user_repository.py` | 用户读写 | `UserRepository` |
| `repositories/lost_repository.py` | 寻物记录读写与候选查询 | `LostItemRepository` |
| `repositories/found_repository.py` | 招领记录读写与候选查询 | `FoundItemRepository` |
| `repositories/claim_repository.py` | 认领申请读写 | `ClaimRepository` |
| `repositories/notification_repository.py` | 站内通知读写、未读数和已读状态 | `NotificationRepository` |
| `repositories/matching_repository.py` | 匹配运行与候选结果持久化 | `MatchingResultRepository` |
| `repositories/log_repository.py` | 操作日志读写 | `LogRepository` |
| `file_storage.py` | 图片路径生成、格式/大小校验、防目录穿越 | `ImageStorage` |
| `backup.py` | SQLite 在线备份、备份校验、恢复 | `create_backup`、`validate_backup`、`restore_backup` |
| `local_validation_store.py` | 旧版本地验证档案（保留用于迁移与回归测试） | `LocalValidationStore` |
| `validation_archive.py` | 旧档案/清单导入统一 `found_items` | `ensure_archive_user`、`seed_found_items_from_manifest`、`migrate_local_validation_store` |

**约束**：
- 只有本层可以出现 SQL；
- 仓储返回领域模型，不向上层暴露 `sqlite3.Row`；
- 仓储不做权限、不决定状态流转；
- 大文件（图片）只存相对路径，文件本体位于 `data/images/`。

**负责人**：成员4。

---

## 4. 业务服务 `app/services/`

| 模块 | 职责 | 主要调用 |
| --- | --- | --- |
| `auth_service.py` | 注册、登录、改密、会话创建 | `UserRepository`、密码哈希器 |
| `permission_service.py` | 角色-操作映射、所有权校验 | models |
| `lost_item_service.py` | 寻物发布/查询/关闭 | `LostItemRepository`、`ImageStorage`、权限 |
| `found_item_service.py` | 招领发布/查询/关闭 | `FoundItemRepository`、`ImageStorage`、权限 |
| `matching_service.py` | 匹配任务编排与结果保存 | 仓储、候选筛选、特征提取、排序、解释 |
| `claim_service.py` | 认领提交/审核/交还/取消 | 认领/寻物/招领仓储、权限、日志 |
| `admin_service.py` | 用户管理、审计、备份恢复、导出 | 用户/日志仓储、`Database`、权限 |
| `support.py` | 登录态校验、操作日志辅助 | `LogRepository` |
| `accounts.py` | 桌面账号/管理员服务装配 | `AuthService`、`AdminService` |

**约束**：
- 所有权限判断必须在此层执行；
- 服务层通过构造注入获取依赖；
- 服务层负责把底层异常转换为用户可理解的信息；
- 不直接构造 SQL，不直接加载模型。

**负责人**：
- 权限/认证：成员3
- 寻物/招领/认领/管理员：成员4
- 匹配服务：成员2

---

## 5. AI 核心 `app/ai/`

| 模块 | 职责 | 负责人 |
| --- | --- | --- |
| `model_manager.py` | Chinese-CLIP 加载/卸载/编码入口 | 成员1 |
| `image_processor.py` | 图片校验、EXIF、尺寸与张量预处理 | 成员1 |
| `feature_extractor.py` | 图片/文本特征批量提取 | 成员1 |
| `feature_cache.py` | 内容哈希缓存键与特征缓存读写 | 成员1 |
| `candidate_filter.py` | 类别、时间窗口、数量筛选 | 成员2 |
| `similarity.py` | 余弦相似度、归一化、类别/时间/地点分 | 成员2 |
| `ranking.py` | 权重融合与稳定排序 | 成员2 |
| `matching_explainer.py` | 可解释依据与免责说明 | 成员2 |

**约束**：
- 本层不访问业务数据库，不修改业务状态；
- 不得把模型相似度直接称为“相同概率”；
- 模型缺失时通过 `ModelNotAvailableError` 或 `degraded` 结果显式表达，不静默返回随机分数；
- 默认权重为 `data/clipcn/clip_cn_rn50.pt`（Chinese-CLIP RN50），路径可通过 `ai.model_dir` 覆盖。

---

## 6. API 集成 `app/integrations/`

| 模块 | 职责 | 负责人 |
| --- | --- | --- |
| `llm_client.py` | 客户端协议、离线空实现、HTTP 请求骨架（超时/重试） | 成员5 |
| `description_parser.py` | 描述整理编排与失败降级 | 成员5 |
| `response_validator.py` | 白名单字段校验，拒绝所有权/概率字段 | 成员5 |

**约束**：
- 不访问数据库、不决定所有权；
- 原始描述永远保留在业务记录中；
- 未配置或无网络时不得阻断发布/浏览/认领流程；
- LLM 输出必须先通过 `validate_structured_response`。

---

## 7. UI 适配 `app/ui/`

| 模块 | 职责 | 负责人 |
| --- | --- | --- |
| `ui_factory.py` | 根据配置创建适配器 | 成员3 |
| `common/` | 页面枚举、标题、主导航 | 成员3 |
| `adapters/base_adapter.py` | 适配器抽象基类 | 成员3 |
| `adapters/streamlit_adapter.py` | Streamlit 实现 | 成员3 |
| `adapters/pyside_adapter.py` | PySide6 实现 | 成员3 |
| `pages/` | 各页面实现 | 成员3 |

**约束**：
- UI 只调用服务层；
- 上传图片必须经过服务层校验与保存；
- 匹配结果页必须展示免责说明与低可信提示；
- 不把业务规则写入视图代码。

---

## 8. 评估与工具

| 模块 | 职责 | 负责人 |
| --- | --- | --- |
| `app/analytics/metrics.py` | P@K、R@K、MRR | 成员2 |
| `app/analytics/evaluator.py` | 离线评估报告 | 成员2 |
| `app/analytics/visualization.py` | 评估可视化（可选依赖） | 成员2 |
| `app/utils/time_utils.py` | UTC 时间处理 | 成员5 |
| `app/utils/image_utils.py` | 扩展名/MIME/缩略图 | 成员1 |
| `app/utils/export_utils.py` | JSON/CSV 导出 | 成员5 |

---

## 9. 脚本与测试

| 路径 | 职责 | 负责人 |
| --- | --- | --- |
| `scripts/init_project.py` | 目录、`.env`、数据库初始化 | 成员5 |
| `scripts/check_environment.py` | 环境检查 | 成员5 |
| `scripts/check_resources.py` | 资源检查 | 成员5 |
| `tests/test_config.py` | 配置加载/校验/密钥隔离 | 成员5 |
| `tests/test_paths.py` | 路径解析与跨平台 | 成员5 |
| `tests/test_permissions.py` | 角色与所有权 | 成员3 |
| `tests/test_storage.py` | 建表、事务、文件校验 | 成员4 |
| `tests/test_matching.py` | 评分口径与领域不变量 | 成员2 |
| `tests/test_integrations.py` | 离线降级与输出校验 | 成员5 |

测试不得依赖真实网络、真实模型权重或用户数据；使用临时目录与假实现。
