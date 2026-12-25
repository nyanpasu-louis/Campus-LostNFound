# 模块接口契约

本文档固定模块之间的调用约定。任何接口变更必须**先修改本文档**，再修改代码，并通知受影响成员。

---

## 1. 通用约定

| 项目 | 约定 |
| --- | --- |
| 时间 | `datetime` 必须带时区，存储与传输使用 UTC ISO 8601 |
| ID | 数据库自增整数；未持久化对象为 `None` |
| 空值 | 可选文本使用 `None`，不使用空字符串表示“缺失” |
| 异常 | 只抛 `AppError` 子类；UI 不捕获 `sqlite3.Error` |
| 分层数据 | 仓储返回领域模型，禁止传递 `sqlite3.Row` |
| 图片 | 模型与数据库只保存相对路径；文件由 `ImageStorage` 管理 |
| 密钥 | 只从环境变量读取，任何接口都不得返回或记录密钥 |

错误码（`app/core/exceptions.py`）：

```text
config_error          配置问题
validation_error      输入不合法
authentication_error  未登录/凭据错误
permission_denied     无权限
not_found             记录不存在
conflict              唯一性/状态冲突
claim_state_error     认领状态非法
storage_error         数据库错误
file_storage_error    文件错误
model_not_available   本地模型不可用
feature_extraction_error
llm_unavailable       LLM 未配置/不可达
llm_response_error    LLM 输出不合法
startup_check_error
```

---

## 2. 领域模型契约

### 2.1 `User`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `int \| None` | 主键 |
| `username` | `str` | 3-32 位字母/数字/下划线 |
| `password_hash` | `str` | 带盐哈希 |
| `display_name` | `str` | 1-64 字符 |
| `role` | `UserRole` | `user` / `admin` |
| `is_active` | `bool` | 停用账户不可操作 |
| `created_at` / `updated_at` | `datetime` | UTC |

### 2.2 `LostItem` / `FoundItem`

| 字段 | 说明 |
| --- | --- |
| `owner_id` / `finder_id` | 发布者 |
| `title` / `raw_description` | 标题与原始描述（不可被 LLM 覆盖） |
| `structured_description` | `StructuredDescription \| None`，待用户确认 |
| `category` / `location` | 可选结构化字段 |
| `lost_at` / `found_at` | 可选 UTC 时间 |
| `image_paths` | 相对路径元组 |
| `status` | 各自状态枚举 |
| `display_id` | 仅 `FoundItem`：唯一展示编号；新发布记录沿用 `OBJ001` 顺序，历史编号保留 |

### 2.3 `Claim`

| 字段 | 说明 |
| --- | --- |
| `lost_item_id` / `found_item_id` | 关联记录 |
| `claimant_id` | 申请人 |
| `status` | `pending_review` / `approved` / `rejected` / `completed` / `cancelled` |
| `message` / `review_note` | 申请人说明 / 审核备注 |
| `reviewed_by` / `reviewed_at` | 审核信息 |
| `completed_at` | 实际交还时间 |
| `appeal_status` / `appeal_message` | 申诉状态与失主提交的复核说明 |
| `appeal_note` / `appeal_reviewed_by` / `appeal_reviewed_at` | 管理员复核结论、处理人和时间 |

### 2.4 `StructuredDescription`

```python
raw_description: str                 # 用户原文，必填
item_name: str | None
category: str | None
color: str | None
brand: str | None
keywords: tuple[str, ...]
location_hint: str | None
event_time_text: str | None
condition_note: str | None
source: DescriptionSource            # user_raw | llm_assisted
requires_user_confirmation: bool     # LLM 结果恒为 True
```

### 2.5 `MatchQuery` / `ScoreBreakdown` / `MatchCandidate` / `MatchResult`

```python
MatchQuery(
    lost_item_id: int | None,
    raw_text: str,
    image_paths: tuple[str, ...],
    category: str | None,
    location: str | None,
    lost_at: datetime | None,
    limit: int,
)

ScoreBreakdown(
    model_similarity: float | None,      # [-1, 1]，原始余弦
    normalized_similarity: float | None, # [0, 1]；缺少模型分时为 None
    category_score: float | None,         # [0, 1]；缺少类别时为 None
    time_score: float | None,             # [0, 1]；缺少任一侧时间时为 None
    location_score: float | None,         # [0, 1]；缺少任一侧地点时为 None
    final_score: float,                  # [0, 1]，仅用于排序
    weights: tuple[tuple[str, float], ...],
    modality_scores: tuple[tuple[str, float], ...], # 各可用模态原始余弦
)

MatchCandidate(
    found_item_id: int,
    final_score: float,
    breakdown: ScoreBreakdown,
    explanation: tuple[str, ...],
)

MatchResult(
    query: MatchQuery,
    candidates: tuple[MatchCandidate, ...],
    model_available: bool,
    generated_at: datetime,
    warnings: tuple[str, ...],
)
```

**禁止**在 UI、文档或接口命名中把任何分数称为“相同概率”。

---

## 3. 业务服务接口

### 3.1 `AuthService`

```python
register(*, username, password, display_name, role=UserRole.USER) -> User
authenticate(*, username, password) -> User
change_password(user, *, current_password, new_password) -> None
create_session(user) -> UserSession
```

### 3.2 `PermissionService`

```python
can(user: User | None, action: Action) -> bool
require(user: User | None, action: Action) -> None
require_admin(user: User | None) -> None
require_owner_or_admin(user, owner_id, *, action=None) -> None
```

角色映射：

- `USER`：发布寻物/招领、触发匹配、提交/取消认领、审核与自己招领记录相关的申请、完成自己记录的交还。
- `ADMIN`：全部操作。
- “只能操作自己的记录”必须再调用 `require_owner_or_admin`。

### 3.3 `LostItemService` / `FoundItemService`

```python
publish(actor, *, title, raw_description, category=None, location=None,
        lost_at/found_at=None, image_paths=(), display_id=None) -> LostItem|FoundItem
get(actor, item_id) -> LostItem|FoundItem
list_own(actor, *, status=None, limit=50) -> list[...]
list_public(*, keyword=None, status=None, limit=50) -> list[...]
close(actor, item_id) -> LostItem|FoundItem
```

`display_id` 仅 `FoundItem` 使用。桌面端新发布记录会接续现有的 `OBJ001` 编号序列，
旧档案中的展示编号保持原样。

### 3.4 `MatchingService`

```python
find_candidates(actor, query: MatchQuery, *, include_explanation=True) -> MatchResult
run_for_lost_item(actor, lost_item_id: int) -> MatchResult  # 保存后带 run_id
save_result(actor, result: MatchResult) -> int
```

约定：
- 模型不可用时返回 `model_available=False` 且不抛异常；
- 候选必须附带 `ScoreBreakdown`；
- 对失主与拾得记录当前实际具备的模态组合分别打分，再对可用模态取均值；不把图片和文字向量拼接；
- 缺失的类别、时间、地点或模型分项设为 `None`，融合时不纳入分母，不以 0 分惩罚缺失字段；
- 低可信候选由调用方用 `candidate.is_low_confidence(threshold)` 判断。

### 3.5 `ClaimService`

```python
submit(actor, *, lost_item_id, found_item_id, message="") -> Claim
review(actor, claim_id, *, approved: bool, note=None) -> Claim
complete_handover(actor, claim_id) -> Claim
cancel(actor, claim_id) -> Claim
list_mine(actor, *, limit=50) -> list[Claim]
list_received(actor, *, limit=50) -> list[Claim]
list_all(actor, *, limit=100) -> list[Claim]  # 仅管理员
request_admin_review(actor, claim_id, *, message: str) -> Claim
list_pending_appeals(actor, *, limit=100) -> list[Claim]
resolve_appeal(actor, claim_id, *, approved: bool, note=None) -> Claim
```

状态前置条件：

| 操作 | 允许的前置状态 | 结果 |
| --- | --- | --- |
| `submit` | 记录可用 | `pending_review` |
| `review(approved=True)` | `pending_review` | `approved` |
| `review(approved=False)` | `pending_review` | `rejected` |
| `complete_handover` | `approved` | `completed` |
| `cancel` | `pending_review` / `approved` | `cancelled` |

并发语义：

- `ClaimService` 构造时注入 `database: Database`，所有状态变更在
  `Database.transaction()`（`BEGIN IMMEDIATE`）内完成；
- 普通用户仅查看自己提交或收到的申请，管理员可查看全体申请；管理员查看不会开放对他人申请的日常审核操作；
- 正常认领由拾得者处理；被拒绝的失主可申请管理员复核，管理员处理申诉，不需要逐笔审批正常申请；
- 同一招领记录允许多个不同失主同时提交待审核申请，但最多只能有一条
  `approved`；
- 通过某条申请时，同一招领记录下其他 `pending_review` 申请自动转为 `rejected`；
- 并发提交 / 审核由 SQLite 写锁串行化，后到者会看到最新状态并得到
  `ClaimStateError` / `ConflictError`。

### 3.6 `AdminService`

```python
list_users(actor, *, keyword=None, limit=50, offset=0) -> list[User]
set_user_active(actor, user_id, *, active: bool) -> User
set_user_role(actor, user_id, *, role: UserRole) -> User
list_operation_logs(actor, *, limit=100) -> list[OperationLog]
backup_database(actor, destination: Path) -> Path
restore_database(actor, source: Path) -> None
export_records(actor, *, destination: Path, redact_personal_data=True) -> dict
```

---

## 4. 仓储接口

```python
UserRepository.add(user, *, first_admin=False)/get_by_id/get_by_username/
               update(user, *, admin=None)/has_admin/
               list_all(*, limit=100, offset=0, keyword=None, exclude_usernames=())
LostItemRepository.add/get_by_id/list_by_owner(owner_id, *, status=None, limit=50)/
                  list_all(*, limit=100)/
                  list_candidates(*, category=None, since=None, limit=200)/
                  search(*, keyword=None, status=None, limit=50)/
                  update_status/update_status_if(item_id, status, *, expected)
FoundItemRepository.add/get_by_id/list_by_finder(finder_id, *, status=None, limit=50)/
                   list_open_candidates(*, category=None, since=None, limit=200)/
                   search(*, keyword=None, status=None, limit=50)/
                   count/list_all/get_by_display_id/
                   update_status/close_if_available
ClaimRepository.add/get_by_id/list_for_claimant/list_for_finder/list_by_status/
                find_active(*, lost_item_id, found_item_id, claimant_id)/
                list_active_for_found(found_item_id, *, exclude_claim_id=None)/
                list_active_for_lost(lost_item_id, *, exclude_claim_id=None)/update
MatchingResultRepository.save_result/list_for_lost_item/delete_for_lost_item
LogRepository.append/list_recent
```

约定：
- `MatchingResultRepository` 保存每次匹配运行与最多前五名候选，包含评分分项和解释；
- 查询结果可在重启后由 `list_for_lost_item` 读取；
- 唯一约束冲突转换为 `ConflictError`；
- 查询不存在返回 `None` 或空列表，不抛异常；
- 仓储不判断权限，也不决定状态流转。

数据库备份/恢复的底层接口位于 `app/storage/backup.py`：

```python
create_backup(database, destination) -> Path
validate_backup(path, *, readonly=True) -> str          # 返回 schema 版本
restore_backup(database, source, *, auto_backup_dir=None) -> Path | None
```

服务层通过 `AdminService.backup_database` / `restore_database` 调用，不直接使用
`sqlite3`。

### 4.1 操作日志

`LostItemService`、`FoundItemService`、`ClaimService`、`AdminService` 的写操作
成功后会追加一条 `operation_logs` 记录（动作名如 `claim.submit`、`claim.review`、
`admin.backup_database`）。`LogRepository` 为 `operation_logs` 的持久化入口。

### 4.2 原型档案接入

`app/storage/validation_archive.py` 提供：

```python
ensure_archive_user(users) -> User
ensure_validation_user(users) -> User
seed_found_items_from_manifest(items, *, found_repository, image_storage, archive_user_id) -> int
migrate_local_validation_store(local_database_path, local_images_dir, *,
                               found_repository, image_storage, users, archive_user_id) -> int
```

工作台启动时若统一 `found_items` 为空，会优先迁移旧
`local_validation_found_records`，否则从清单导入；导入保留 `display_id`、把图片
复制到统一 `data/images/`，数据库只保存相对路径。

---

## 5. AI 接口

```python
class ModelBackend(Protocol):
    @property
    def is_loaded(self) -> bool: ...
    def load(self, checkpoint_path: Path, *, device: str) -> None: ...
    def unload(self) -> None: ...
    def encode_images(self, images, *, batch_size) -> list[tuple[float, ...]]: ...
    def encode_texts(self, texts, *, batch_size) -> list[tuple[float, ...]]: ...

class FeatureExtractor(Protocol):
    @property
    def dimension(self) -> int | None: ...
    def extract_images(self, image_paths) -> list[tuple[float, ...]]: ...
    def extract_texts(self, texts) -> list[tuple[float, ...]]: ...
```

`ModelBackend.encode_images` 接收 `ImageProcessor.prepare_for_model` 返回的 PIL 图片；模型后端使用 Chinese-CLIP 官方预处理器完成张量转换和归一化。对外的 `FeatureExtractor.extract_images` 仍接收图片路径，负责校验、缓存与保持输入顺序。

`SimilarityCalculator`：

```python
cosine_similarity(left, right) -> float           # [-1, 1]
normalize_similarity(raw) -> float                # [0, 1]，(raw + 1) / 2，不是概率
category_score(query_category, candidate_category) -> float | None
time_proximity_score(query_time, candidate_time, *, window_hours) -> float | None
location_proximity_score(query_location, candidate_location, *, radius_km) -> float | None
```

`CandidateRanker`：

```python
final_score(breakdown) -> float
rank(candidates, *, limit) -> list[MatchCandidate]
```

---

## 6. LLM 集成契约

### 6.1 客户端

```python
class LLMClient(Protocol):
    @property
    def is_configured(self) -> bool: ...
    def complete(self, request: LLMRequest) -> LLMResponse: ...
```

- 未启用/无密钥/配置不完整：返回 `DisabledLLMClient`，`is_configured == False`；
- 超时与重试：由实现方设置（建议连接 5s、读取 15s，最多 2 次重试）；
- 失败：抛 `LLMUnavailableError`，上层 `parse_or_none` 降级为 `None`。

### 6.2 结构化输出白名单

LLM 只能返回以下字段：

```json
{
  "item_name": "黑色长柄雨伞",
  "category": "雨伞",
  "color": "黑色",
  "brand": null,
  "keywords": ["长柄", "自动"],
  "location_hint": "图书馆三楼",
  "event_time_text": "上周二下午",
  "condition_note": "伞柄有磨损"
}
```

校验规则：

| 规则 | 处理 |
| --- | --- |
| 出现 `owner` / `is_owner` / `ownership` / `probability` 等字段 | 拒绝（`LLMResponseError`） |
| 出现白名单之外的字段 | 拒绝 |
| 文本字段非字符串 | 拒绝 |
| 文本字段超过 64 字符 | 拒绝 |
| `keywords` 非数组 / 单项超过 32 字符 / 超过 10 项 | 拒绝 |
| 原始描述为空或超长 | 拒绝（`ValidationError`） |

通过校验后：

```python
StructuredDescription(
    raw_description=原始文本,       # 永不被覆盖
    source=DescriptionSource.LLM_ASSISTED,
    requires_user_confirmation=True,
    ...
)
```

### 6.3 降级行为

| 场景 | 行为 |
| --- | --- |
| `llm.enabled=false` | 直接使用原始描述，不做结构化 |
| 缺少 API Key | 同上，启动检查给出 warning |
| 网络超时/5xx | 有限重试后返回 `None`；不得阻断发布 |
| 返回非法 JSON/字段 | 丢弃结果，保留原文 |

---

## 7. UI 适配接口

```python
class BaseUIAdapter(ABC):
    framework_name: ClassVar[str]
    def run(self) -> int: ...
    def render_page(self, page: Page) -> None: ...
```

页面标识（`app/ui/common`）：`login`、`register`、`plaza`、`publish_lost`、`publish_found`、`match_results`、`my_records`、`admin`。

约束：
- 适配器只调用服务层；
- 匹配结果页必须同时展示 `MatchingExplainer.disclaimer()` 与低可信提示；
- 上传图片必须通过服务层保存并校验。

---

## 8. 变更流程

1. 在本文件描述新接口/字段与迁移影响；
2. 更新代码骨架与类型注解；
3. 更新受影响模块的调用点（或保留兼容默认值）；
4. 补充/调整测试；
5. 在团队群通知并等待评审；
6. 合并后同步更新 `MODULE_RESPONSIBILITIES.md`（如职责变化）。
