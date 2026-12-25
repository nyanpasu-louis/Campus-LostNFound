# 成员四：数据业务模块说明

本文档对应分工表中的“数据业务：`storage.py` / `service.py`”，在本项目分层骨架中
落地为 `app/storage/**` 与 `app/services/**` 中与业务数据相关的部分。

覆盖职责：

- SQLite 表结构初始化与 CRUD；
- 寻物 / 招领信息发布、查询、关闭；
- 认领申请提交、审核、交还、取消的状态流转；
- 管理员用户管理与操作审计；
- 数据库在线备份与恢复；
- 图片文件的本地保存 / 删除；
- 流程测试与可运行演示。

---

## 1. 对应文件

| 分工表模块 | 项目内文件 | 说明 |
| --- | --- | --- |
| `storage.py` | `app/storage/database.py` | 连接、事务、查询封装 |
| | `app/storage/db_initializer.py` | 建表、索引、schema 版本 |
| | `app/storage/repositories/*.py` | 用户 / 寻物 / 招领 / 认领 / 日志仓储 |
| | `app/storage/file_storage.py` | 图片保存、路径校验、删除 |
| | `app/storage/backup.py` | SQLite 在线备份、校验、恢复 |
| | `app/storage/validation_archive.py` | 旧本地档案/验证清单迁移到统一 `found_items` |
| `service.py` | `app/services/lost_item_service.py` | 寻物发布 / 查询 / 关闭 |
| | `app/services/found_item_service.py` | 招领发布 / 查询 / 关闭 |
| | `app/services/claim_service.py` | 认领状态机 |
| | `app/services/admin_service.py` | 用户管理、日志、备份恢复 |
| | `app/services/support.py` | 登录态校验、操作日志辅助 |
| 流程测试 | `tests/test_storage_services.py` | 仓储 + 服务 + 备份恢复测试 |
| 档案接入测试 | `tests/test_validation_archive.py` | 清单导入、旧档案迁移、发布持久化、图片路径解析 |
| 演示脚本 | `scripts/demo_member4_flow.py` | 命令行跑通完整业务流 |

> 说明：仓库已有 `app/services/permission_service.py`（成员3 维护）与
> `app/models/**` 领域模型（成员4 维护），本实现直接复用，没有另起一套数据结构。

---

## 2. 数据库

Schema 版本 `3`，由 `app/storage/db_initializer.py` 创建，共 10 张表：

```text
schema_meta / users / lost_items / found_items / claims /
matching_runs / matching_candidates / ai_tasks / operation_logs / feature_cache
```

本模块主要读写：

| 表 | 用途 |
| --- | --- |
| `users` | 账号、角色、启用状态 |
| `lost_items` | 寻物记录（状态、图片相对路径、结构化描述） |
| `found_items` | 招领记录（含原型展示编号 `display_id`） |
| `claims` | 认领申请与审核信息 |
| `operation_logs` | 审计日志 |

约定：

- 时间统一保存为带时区的 UTC ISO 8601 字符串；
- 图片只保存**相对路径**，统一使用 `/` 分隔，避免 Windows / Linux 差异；
- 结构化描述与图片数组保存为 JSON 文本；
- 数据库启用 `foreign_keys=ON`、`journal_mode=WAL`、`busy_timeout`；
- `found_items.display_id` 用于保留历史展示编号，并为新发布记录接续 `OBJ001` 序列，
  非空时唯一；旧库通过 `ALTER TABLE` 自动迁移，无需删除重建。

### 2.1 寻物状态

```text
open ──匹配到候选──> matched ──提交认领──> claim_pending ──交还完成──> closed
  │                     │                      │
  └─────────────────────┴──────────────────────┴──> cancelled
```

当前实现中的流转：

| 动作 | 寻物状态变化 |
| --- | --- |
| 发布 | → `open` |
| 提交认领 | `open` / `matched` → `claim_pending` |
| 审核拒绝 | `claim_pending` → `matched` |
| 取消申请 | `claim_pending` → `matched` |
| 确认交还 | `claim_pending` → `closed` |
| 本人关闭 | `open` / `matched` → `closed`（有待处理申请时禁止） |

### 2.2 招领状态

```text
available ──审核同意──> reserved ──确认交还──> returned
    │                       │
    └──本人关闭──> closed   └──申请人取消──> available
```

### 2.3 认领状态机

```text
pending_review ──同意──> approved ──确认交还──> completed
       │                    │
       └──拒绝──> rejected  └──取消──> cancelled
```

**`approved` 不是结案**；只有 `completed` 表示物品已实际交还。普通申请由招领记录的
拾得者处理。申请被拒绝后，失主可以提交管理员复核，管理员只处理这类争议。

---

## 3. 仓储接口

所有仓储只做数据映射，返回领域模型，不返回 `sqlite3.Row`，不判断权限与状态。

| 仓储 | 方法 |
| --- | --- |
| `UserRepository` | `add` / `get_by_id` / `get_by_username` / `update` / `list_all(keyword, limit, offset)` / `count_active_admins` |
| `LostItemRepository` | `add` / `get_by_id` / `list_by_owner(status)` / `list_candidates` / `search` / `update_status` / `update_status_if` |
| `FoundItemRepository` | `add` / `get_by_id` / `list_by_finder(status)` / `list_open_candidates` / `search` / `update_status` / `close_if_available` |
| `ClaimRepository` | `add` / `get_by_id` / `list_for_claimant` / `list_for_finder` / `list_by_status` / `find_active` / `list_active_for_found` / `list_active_for_lost` / `update` |
| `LogRepository` | `append` / `list_recent` |

错误约定：

- 用户名重复 → `ConflictError`；
- 更新不存在的记录 → `NotFoundError`；
- 查询不存在 → 返回 `None` / 空列表；
- 数据库损坏或 JSON 脏数据 → `StorageError`。

---

## 4. 服务接口

### 4.1 `LostItemService` / `FoundItemService`

```python
publish(actor, *, title, raw_description, category=None, location=None,
        lost_at/found_at=None, image_paths=()) -> LostItem | FoundItem
get(actor, item_id) -> LostItem | FoundItem
list_own(actor, *, status=None, limit=50) -> list[...]
list_public(*, keyword=None, status=None, limit=50) -> list[...]
close(actor, item_id) -> LostItem | FoundItem
```

### 4.2 `ClaimService`

```python
submit(actor, *, lost_item_id, found_item_id, message="") -> Claim
review(actor, claim_id, *, approved: bool, note=None) -> Claim
complete_handover(actor, claim_id) -> Claim
cancel(actor, claim_id) -> Claim
list_mine(actor, *, limit=50) -> list[Claim]
list_received(actor, *, limit=50) -> list[Claim]
```

`ClaimService` 构造时必须注入 `database: Database`，用于把“读取状态 → 判断 →
写入”包在同一个事务中；`logs` 可选。

### 4.3 `AdminService`

```python
list_users(actor, *, keyword=None, limit=50) -> list[User]
set_user_active(actor, user_id, *, active: bool) -> User
list_operation_logs(actor, *, limit=100) -> list[OperationLog]
backup_database(actor, destination: Path) -> Path
restore_database(actor, source: Path) -> None
export_records(...)  # TODO(成员5)
```

所有服务方法先做权限校验；写操作同时写入 `operation_logs`。

管理保护规则：

- 不能停用当前登录账户；
- 不能停用最后一个启用状态的管理员；
- 恢复数据库前自动备份当前库，恢复后再次做完整性校验。

---

## 5. 关键实现说明

### 5.1 连接与事务

`Database` 默认每次操作创建独立连接；进入 `Database.transaction()` 后，同一
线程/上下文内的仓储操作会自动复用事务连接（`ContextVar`），因此服务层不需要把
`sqlite3.Connection` 逐个传给仓储。

- 事务使用 `BEGIN IMMEDIATE` 取得写锁，多个写事务串行执行；
- 嵌套 `transaction()` 使用 `SAVEPOINT`，内层失败只回滚内层；
- 认领的提交 / 审核 / 交还 / 取消全部包在事务中：例如“插入申请 + 修改寻物状态”
  要么一起成功，要么一起回滚；
- 审计日志是 best-effort：日志写入失败不会让已经成功的业务回滚。

### 5.2 并发认领

`ClaimService` 通过事务串行化处理并发：

1. 两个用户同时提交同一招领记录：事务串行执行，后一个会看到最新状态并得到
   `ClaimStateError` / `ConflictError`，最终只有一条有效申请；
2. 两个拾得者同时审核不同申请：只有第一个事务能通过，后一个看到招领记录已
   `reserved` 或申请已被自动拒绝，得到 `ClaimStateError`；
3. 同意某条申请时，同一招领记录下其他 `pending_review` 申请自动转为
   `rejected`（备注“其他认领申请已通过，系统自动拒绝”），并同步恢复对应
   寻物记录的 `matched` / `claim_pending` 状态；
4. 取消已同意的申请会释放招领记录为 `available`，寻物记录按剩余活跃申请恢复；
5. “关闭寻物/招领记录”使用条件更新（寻物 `update_status_if`、招领
   `close_if_available`），与认领事务竞争时由 SQLite 写锁串行化，不会出现
   “记录已关闭但认领仍待审核”的孤儿状态。

同一招领记录允许多个不同失主同时提交待审核申请；通过其中一条后其余自动拒绝。

### 5.3 图片路径

- `ImageStorage.save_image` 校验格式 / 大小后复制到 `data/images/YYYY/MM/`；
- 数据库只保存 `YYYY/MM/u{owner}_{时间戳}_{随机}.png` 形式的相对路径；
- 读取时 `absolute_path` 拒绝 `..` 与目录穿越；
- 服务层统一转为 POSIX 风格入库。

### 5.4 备份与恢复

实现位于 `app/storage/backup.py`：

1. `create_backup`：SQLite 在线备份 API → 临时文件 → `PRAGMA integrity_check`
   → 原子替换目标文件；
2. `validate_backup`：只读打开、完整性检查、必要表检查、schema 版本检查；
3. `restore_backup`：校验备份 → 自动备份当前库 → backup API 覆盖 → 再次校验。

禁止直接复制 `.db` 文件，避免 WAL 未合并导致备份不一致。

### 5.5 操作日志

- 发布、关闭、认领提交 / 审核 / 自动拒绝 / 交还 / 取消、管理员操作均写入
  `operation_logs`；
- `detail_json` 只记录非敏感摘要，不写密码、密钥与完整联系方式；
- 审计日志写入失败只记录 Python 日志，不阻断已经成功的业务操作。

### 5.6 原型档案接入统一仓储

`ValidationMatchingRuntime` 不再把拾得记录写到独立的
`local_validation_found_records` 表，而是使用统一 `found_items`：

1. 启动时若 `found_items` 为空，先尝试迁移旧
   `data/local_validation/prototype_found_items.db`；
2. 旧库不存在或为空时，再把验证清单（或内置样本）导入；
3. 图片统一复制到 `data/images/`，数据库保存相对路径；
4. 保留原 `display_id`；无发布者的旧记录归到不可登录的 `archive_owner`；
5. 读取时由运行时适配器把相对路径转成绝对路径，再交给 UI / `MatchingService`；
6. 发布新记录时先校验字段，再复制图片、写 `found_items`，失败会清理刚复制的图片。

---

## 6. 运行测试与演示

```bash
# 全部测试
python -m pytest

# 只跑成员四相关测试
python -m pytest tests/test_storage.py tests/test_storage_services.py tests/test_validation_archive.py -q

# 完整业务流演示（临时目录，退出自动删除）
python scripts/demo_member4_flow.py

# 保留演示数据
python scripts/demo_member4_flow.py --data-dir data/demo_member4

# 代码检查
python -m ruff check app tests scripts
```

演示脚本输出依次展示：建表 → 发布 → 检索 → 备份 → 认领 → 审核 → 交还 →
操作日志 → 从备份恢复。

---

## 7. 与其他成员的对接

| 对接方 | 约定 |
| --- | --- |
| 成员3（UI） | 只调用服务方法，捕获 `AppError` 子类；`actor` 传 `User` 实例；工作台通过 `ValidationMatchingRuntime` 使用统一仓储 |
| 成员3（Auth） | 注册 / 登录成功后返回 `User`；`UserRepository` 保持最新账号版本校验接口 |
| 成员2（匹配） | 用 `LostItemRepository.list_candidates`、`FoundItemRepository.list_open_candidates` 取候选；运行时适配器负责把 DB 相对图片路径转绝对路径；`MatchingResultRepository` 保存前五名候选及排序解释 |
| 成员1（图片） | 上传文件先由 `ImageStorage.save_image` 保存，再把相对路径传给发布接口 |
| 成员5（导出 / 日志） | `AdminService.export_records` 保留 TODO(成员5)；Python 日志使用 `app.core.logger` |

---

## 8. 当前边界与下一步

已完成数据业务模块与原型档案迁移，可直接跑通课程演示；以下按优先级列出后续可完善项：

1. **数据库级唯一约束**：为“同一招领记录最多一条 approved”增加 partial unique
   index，作为服务层事务之外的第二道防线；
2. **图片去重**：按内容 SHA-256 去重，避免重复上传占空间；
3. **备份策略**：定时备份、保留 N 份、恢复二次确认（UI 层）；
4. **导出**：由成员5 实现 `export_records`，默认脱敏；
5. **删除策略**：记录软删除与图片引用计数，当前只提供关闭状态；
6. **审计查询**：按操作人 / 时间 / 动作过滤日志；
7. **查询留存策略**：当前保存每次查询及前五名候选；后续可按课程展示或真实使用需要调整保留期限。

---

## 9. 自测清单

- [x] 建表可重复执行，schema 版本正确；
- [x] 用户 CRUD、用户名冲突提示；
- [x] 寻物 / 招领发布、关键词检索、本人列表、关闭；
- [x] 认领提交 → 同意 → 交还完整链路；
- [x] 认领拒绝、取消、重复提交拦截；
- [x] 被拒绝的申请可进入管理员复核队列并保留复核人、结论与时间；
- [x] 同一招领记录多人认领时，通过一条后其余自动拒绝；
- [x] 并发提交 / 并发审核只有一个赢家；
- [x] 关闭记录与提交认领并发时不会留下孤儿申请；
- [x] 事务失败后认领申请与状态变更一起回滚；
- [x] 嵌套事务只回滚内层；
- [x] 非本人提交 / 非拾得者审核被拒绝；
- [x] 备份文件可校验、恢复后数据回到快照状态；
- [x] 管理员权限与账户停用保护；
- [x] 图片保存 / 删除 / 目录穿越拦截；
- [x] 操作日志覆盖关键动作；
- [x] 原型清单导入统一 `found_items`，保留展示编号；
- [x] 旧本地验证档案自动迁移，图片复制到统一目录；
- [x] 工作台发布记录重启后仍可读取并参与匹配。
- [x] 失主查询与前五名匹配依据重启后仍可查看；
- [x] 关闭拾得记录保留数据库行和图片，并从后续候选池排除。
