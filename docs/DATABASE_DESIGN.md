# 数据库设计

数据库：SQLite。表结构定义位于 `app/storage/db_initializer.py`，本文档与代码必须保持同步。

- 当前 schema 版本：`2`（`schema_meta.schema_version`）
- 时间字段：统一保存为带时区的 UTC ISO 8601 字符串
- 布尔字段：`INTEGER`（0/1）
- 图片与结构化字段：JSON 文本（图片只保存相对路径数组）

---

## 1. 实体关系概览

```text
users 1 ──< lost_items        (owner_id)
users 1 ──< found_items       (finder_id)
users 1 ──< claims            (claimant_id / reviewed_by)
lost_items 1 ──< claims
found_items 1 ──< claims
lost_items 1 ──< matching_runs ──< matching_candidates >── found_items
users 1 ──< operation_logs    (actor_id)
```

---

## 2. 表结构

### 2.1 `users`

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | INTEGER | PK, AUTOINCREMENT | 主键 |
| `username` | TEXT | NOT NULL, UNIQUE | 登录名 |
| `password_hash` | TEXT | NOT NULL | 带盐哈希，禁止明文 |
| `display_name` | TEXT | NOT NULL | 展示名 |
| `role` | TEXT | CHECK (`user`,`admin`) | 权限身份 |
| `is_active` | INTEGER | CHECK (0,1) | 是否启用 |
| `created_at` / `updated_at` | TEXT | NOT NULL | UTC ISO 时间 |

### 2.2 `lost_items`

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | INTEGER | PK | 主键 |
| `owner_id` | INTEGER | FK → users(id), RESTRICT | 失主 |
| `title` | TEXT | NOT NULL | 标题 |
| `raw_description` | TEXT | NOT NULL | 用户原始描述（不可覆盖） |
| `structured_description_json` | TEXT | 可空 | LLM 辅助字段（待用户确认） |
| `category` / `location` | TEXT | 可空 | 类别、地点 |
| `lost_at` | TEXT | 可空 | 丢失时间（UTC） |
| `image_paths_json` | TEXT | NOT NULL DEFAULT `[]` | 图片相对路径 |
| `status` | TEXT | CHECK | 见状态机 |
| `created_at` / `updated_at` | TEXT | NOT NULL | 时间 |

状态：`open` → `matched` → `claim_pending` → `closed`；任意未结案可 `cancelled`。

### 2.3 `found_items`

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | INTEGER | PK | 主键 |
| `display_id` | TEXT | UNIQUE（非空时） | 原型档案展示编号（`OBJ001` / `NEW-XXXX`） |
| `finder_id` | INTEGER | FK → users(id), RESTRICT | 拾得者；历史档案归到不可登录的 `archive_owner` |
| `title` | TEXT | NOT NULL | 标题 |
| `raw_description` | TEXT | NOT NULL | 原始描述 |
| `structured_description_json` | TEXT | 可空 | 待确认结构化字段 |
| `category` / `location` | TEXT | 可空 | 类别、地点 |
| `found_at` | TEXT | 可空 | 拾得时间 |
| `image_paths_json` | TEXT | NOT NULL DEFAULT `[]` | 图片相对路径 |
| `status` | TEXT | CHECK | `available` / `reserved` / `returned` / `closed` |
| `created_at` / `updated_at` | TEXT | NOT NULL | 时间 |

### 2.4 `claims`

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | INTEGER | PK | 主键 |
| `lost_item_id` | INTEGER | FK → lost_items, RESTRICT | 对应寻物记录 |
| `found_item_id` | INTEGER | FK → found_items, RESTRICT | 对应招领记录 |
| `claimant_id` | INTEGER | FK → users, RESTRICT | 申请人 |
| `status` | TEXT | CHECK | 见状态机 |
| `message` | TEXT | NOT NULL DEFAULT `''` | 认领说明 |
| `review_note` | TEXT | 可空 | 审核备注 |
| `reviewed_by` | INTEGER | FK → users, SET NULL | 审核人 |
| `reviewed_at` / `completed_at` | TEXT | 可空 | 审核/交还时间 |
| `created_at` / `updated_at` | TEXT | NOT NULL | 时间 |

认领状态机：

```text
pending_review ──同意──> approved ──实际交还──> completed
      │                     │
      └──拒绝──> rejected    └──取消──> cancelled
```

**`approved` 不是结案**；只有 `completed` 表示物品已实际交还。

### 2.5 `matching_runs` / `matching_candidates`

- `matching_runs`：一次匹配任务
  - `lost_item_id`（FK）、`model_name`、`model_available`、`degraded`、`created_at`
- `matching_candidates`：该次任务的候选明细
  - `run_id`（FK）、`found_item_id`（FK）、`rank_position`
  - `final_score`、`model_similarity`、`normalized_similarity`
  - `category_score`、`time_score`、`location_score`
  - `explanation_json`
  - `UNIQUE (run_id, found_item_id)`

评分语义见 `API_INTERFACE.md`，禁止把 `final_score` 解释为相同概率。

### 2.6 `ai_tasks`

| 字段 | 说明 |
| --- | --- |
| `task_type` | `feature_extraction` / `matching` / `description_parsing` / `evaluation` |
| `status` | `pending` / `running` / `succeeded` / `failed` / `cancelled` |
| `payload_json` | 非敏感调度参数 |
| `attempt_count` | 已尝试次数 |
| `error_message` | 失败原因（不含隐私） |
| `created_at` / `started_at` / `finished_at` | 时间 |

### 2.7 `operation_logs`

| 字段 | 说明 |
| --- | --- |
| `actor_id` | 操作人（FK，删除用户时 SET NULL） |
| `action` | 动作标识，例如 `claim.review` |
| `target_type` / `target_id` | 操作对象 |
| `detail_json` | 变更摘要，禁止记录密码/密钥 |
| `created_at` | 时间 |

### 2.8 `feature_cache`

| 字段 | 说明 |
| --- | --- |
| `cache_key` | UNIQUE，`sha256(model_name + content_hash)` |
| `content_hash` | 图片内容 SHA-256 |
| `model_name` | 生成该特征的模型 |
| `dimension` | 特征维度 |
| `feature_path` | 相对 `features_dir` 的路径 |
| `created_at` | 时间 |

缓存文件本体位于 `data/features/<两位分桶>/<key>.feature`。

---

## 3. 索引

```text
idx_lost_items_status
idx_lost_items_owner
idx_lost_items_category_time (category, lost_at)
idx_found_items_status
idx_found_items_finder
idx_found_items_category_time (category, found_at)
idx_claims_status
idx_claims_claimant
idx_matching_runs_lost
idx_operation_logs_created
```

---

## 4. 事务、并发与文件锁

- `Database` 默认每次操作创建独立连接，避免跨线程复用；
- 启用 `PRAGMA foreign_keys = ON`；
- 启用 `PRAGMA journal_mode = WAL` 与 `busy_timeout`，缓解 macOS / Windows 文件锁差异；
- 多步写操作使用 `Database.transaction()`（`BEGIN IMMEDIATE`），异常回滚；
- 进入事务后，同一上下文内的仓储操作通过 `ContextVar` 复用事务连接；嵌套事务使用
  `SAVEPOINT`，内层失败只回滚内层；
- 认领状态流转全部在事务内完成：并发提交 / 审核由写锁串行化，通过一条申请后
  其他待审核申请自动拒绝；关闭寻物/招领使用带状态条件的单条 `UPDATE`，避免留下
  孤儿申请；
- 备份必须使用 SQLite 在线备份 API 或 `VACUUM INTO`，禁止在写入过程中直接复制 `.db` 文件；
- Windows 下杀毒软件或同步盘可能短暂锁定文件，捕获 `sqlite3.OperationalError` 并提示重试。

---

## 5. 文件存储布局

```text
data/
├── database/campus_lost_found.db
├── images/YYYY/MM/u{owner}_{timestamp}_{random}.{ext}
├── features/<2位分桶>/<cache_key>.feature
├── models/<model_name>/...        # 通用模型目录
├── clipcn/clip_cn_rn50.pt         # 默认 Chinese-CLIP RN50 权重（ai.model_dir）
├── logs/campus_lost_found.log
└── exports/...
```

- 数据库只保存相对路径；
- `ImageStorage.absolute_path` 拒绝 `..` 与目录穿越；
- 上传图片必须校验扩展名与大小（默认 10 MB，可配置）；
- 删除图片前必须确认无业务引用，并写入操作日志。

可通过 `CAMPUS_LOST_FOUND_DATA_DIR` 把整个 `data/` 指向用户数据目录（macOS/Windows 均适用）。

---

## 6. 备份与恢复

实现位置：

- 存储层：`app/storage/backup.py`（`create_backup` / `validate_backup` / `restore_backup`）；
- 业务层：`AdminService.backup_database` / `restore_database`（权限与日志）。

接口：

- `backup_database(actor, destination)`：管理员权限校验 → 在线备份 → 记录日志；
- `restore_database(actor, source)`：先备份当前库 → 校验备份文件 → 替换 → 记录日志；
- 恢复操作必须二次确认（UI 层提示，权限仍由服务层校验）。

实现约束：

- 使用 SQLite Online Backup API，禁止直接复制 `.db` 文件；
- 备份先写临时文件，`PRAGMA integrity_check` 通过后再原子替换；
- 恢复前自动备份当前数据库，恢复后再次校验；
- 只接受 schema 版本与当前代码一致的备份；
- 备份文件默认放在数据库目录下的 `backups/`。

---

## 7. Schema 变更记录

### 1 → 2

- `found_items` 增加 `display_id TEXT` 与唯一索引（`WHERE display_id IS NOT NULL`）；
- `initialize_database` 幂等执行 `ALTER TABLE`，旧数据库无需删除重建；
- 原型旧档案（`local_validation_found_records`）在首次启动时迁移到 `found_items`，
  保留 `display_id`，图片复制到统一 `data/images/`，无发布者的记录归到
  `archive_owner` 账号。

## 8. Schema 变更流程

1. 修改 `app/storage/db_initializer.py` 中的 DDL；
2. 提升 `SCHEMA_VERSION`；
3. 在本文档记录变更与迁移说明；
4. 为迁移提供幂等脚本或明确的数据保留策略；
5. 补充 `tests/test_storage.py` 验证表结构与版本；
6. 禁止在运行时静默删除或重建用户数据表。
