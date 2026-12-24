"""成员四数据业务演示脚本。

覆盖：数据库初始化 → 发布寻物/招领 → 关键词检索 → 认领提交/审核/交还 →
操作日志 → 数据库备份与恢复。

用法::

    python scripts/demo_member4_flow.py
    python scripts/demo_member4_flow.py --data-dir data/demo_member4

默认使用临时目录，结束后自动删除；传入 ``--data-dir`` 可保留演示数据。
本脚本不依赖 PySide6、网络或模型权重。
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.models.user import User, UserRole  # noqa: E402
from app.services.admin_service import AdminService  # noqa: E402
from app.services.claim_service import ClaimService  # noqa: E402
from app.services.found_item_service import FoundItemService  # noqa: E402
from app.services.lost_item_service import LostItemService  # noqa: E402
from app.services.permission_service import PermissionService  # noqa: E402
from app.storage.database import Database  # noqa: E402
from app.storage.db_initializer import initialize_database, list_tables  # noqa: E402
from app.storage.file_storage import ImageStorage  # noqa: E402
from app.storage.repositories.claim_repository import ClaimRepository  # noqa: E402
from app.storage.repositories.found_repository import FoundItemRepository  # noqa: E402
from app.storage.repositories.log_repository import LogRepository  # noqa: E402
from app.storage.repositories.lost_repository import LostItemRepository  # noqa: E402
from app.storage.repositories.user_repository import UserRepository  # noqa: E402
from app.utils.time_utils import utc_now  # noqa: E402

PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c636000000002000148af04130000000049454e44ae426082"
)


def build_services(data_dir: Path) -> SimpleNamespace:
    """在 ``data_dir`` 下搭建一套最小可用的服务对象。"""
    data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(data_dir / "database" / "campus_lost_found.db")
    initialize_database(database)

    permissions = PermissionService()
    users = UserRepository(database)
    logs = LogRepository(database)
    lost_repository = LostItemRepository(database)
    found_repository = FoundItemRepository(database)
    claim_repository = ClaimRepository(database)
    images = ImageStorage(data_dir / "images", allowed_formats=("png",))
    images.ensure_layout()

    return SimpleNamespace(
        database=database,
        users=users,
        logs=logs,
        images=images,
        lost_repository=lost_repository,
        found_repository=found_repository,
        lost=LostItemService(lost_repository, images, permissions=permissions, logs=logs),
        found=FoundItemService(found_repository, images, permissions=permissions, logs=logs),
        claims=ClaimService(
            claim_repository,
            lost_repository,
            found_repository,
            permissions=permissions,
            database=database,
            logs=logs,
        ),
        admin=AdminService(users, logs, database, permissions=permissions),
    )


def make_user(
    services: SimpleNamespace,
    username: str,
    display_name: str,
    *,
    role: UserRole = UserRole.USER,
) -> User:
    """演示脚本直接写仓储；正式注册由 AuthService（成员3）负责。"""
    return services.users.add(
        User(
            username=username,
            password_hash="demo$hash$not-for-production",
            display_name=display_name,
            role=role,
        )
    )


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def show(label: str, value: object) -> None:
    print(f"  {label}：{value}")


def main() -> int:
    parser = argparse.ArgumentParser(description="成员四数据业务演示")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="演示数据目录；默认使用临时目录并在结束后删除",
    )
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    temporary: tempfile.TemporaryDirectory[str] | None = None
    if args.data_dir is None:
        temporary = tempfile.TemporaryDirectory(prefix="campus_member4_")
        data_dir = Path(temporary.name)
    else:
        # 不删除用户已有目录，而是在其下创建带时间戳的独立演示目录。
        data_dir = (
            args.data_dir.expanduser().resolve()
            / f"member4_demo_{utc_now().strftime('%Y%m%d_%H%M%S')}"
        )

    try:
        services = build_services(data_dir)

        section("1. 初始化数据库")
        show("数据库", services.database.path)
        show("数据表", ", ".join(list_tables(services.database)))

        admin = make_user(services, "admin01", "系统管理员", role=UserRole.ADMIN)
        alice = make_user(services, "alice", "失主 Alice")
        bob = make_user(services, "bobby", "拾得者 Bob")
        carol = make_user(services, "carol", "失主 Carol")

        image_source = data_dir / "demo_umbrella.png"
        image_source.write_bytes(PNG_BYTES)
        lost_image = services.images.save_image(image_source, owner_id=alice.id)
        found_image = services.images.save_image(image_source, owner_id=bob.id)

        section("2. 发布寻物 / 招领")
        lost = services.lost.publish(
            alice,
            title="丢失黑色雨伞",
            raw_description="黑色长柄雨伞，伞柄有一道划痕，昨天下午落在图书馆。",
            category="雨伞",
            location="图书馆三楼",
            lost_at=utc_now() - timedelta(days=1),
            image_paths=[str(lost_image)],
        )
        found = services.found.publish(
            bob,
            title="捡到黑色雨伞",
            raw_description="图书馆三楼自习区捡到黑色长柄雨伞，伞柄有划痕。",
            category="雨伞",
            location="图书馆三楼",
            found_at=utc_now() - timedelta(hours=5),
            image_paths=[str(found_image)],
        )
        show("寻物记录", f"#{lost.id} {lost.title}（{lost.status.value}）")
        show("招领记录", f"#{found.id} {found.title}（{found.status.value}）")
        show("图片相对路径", lost.image_paths[0])

        lost_carol = services.lost.publish(
            carol,
            title="丢失黑色折叠伞",
            raw_description="黑色折叠伞，伞套是灰色的，可能也落在图书馆。",
            category="雨伞",
            location="图书馆三楼",
        )

        section("3. 信息广场检索：关键词“雨伞”")
        for item in services.found.list_public(keyword="雨伞"):
            show(f"招领 #{item.id}", f"{item.title} @ {item.location}")

        section("4. 管理员备份（认领前的快照）")
        backup = services.admin.backup_database(admin, data_dir / "backups")
        show("备份文件", backup.name)
        show("文件大小", f"{backup.stat().st_size} 字节")

        section("5. 认领状态流转与竞争申请")
        claim = services.claims.submit(
            alice,
            lost_item_id=lost.id,
            found_item_id=found.id,
            message="伞柄划痕和我的伞一致，麻烦确认。",
        )
        other_claim = services.claims.submit(
            carol,
            lost_item_id=lost_carol.id,
            found_item_id=found.id,
            message="也可能是我的折叠伞，请帮忙核对。",
        )
        show("Alice 提交", f"claim #{claim.id} → {claim.status.value}")
        show("Carol 提交", f"claim #{other_claim.id} → {other_claim.status.value}")
        show("寻物状态", services.lost_repository.get_by_id(lost.id).status.value)
        show("招领状态", services.found_repository.get_by_id(found.id).status.value)

        reviewed = services.claims.review(
            bob,
            claim.id,
            approved=True,
            note="描述与实物一致，同意认领。",
        )
        show("拾得者审核", f"claim #{reviewed.id} → {reviewed.status.value}")
        show("招领状态", services.found_repository.get_by_id(found.id).status.value)

        received = {item.id: item for item in services.claims.list_received(bob)}
        other_after = received[other_claim.id]
        show(
            "竞争申请",
            f"claim #{other_after.id} → {other_after.status.value}（自动拒绝）",
        )
        show("Carol 寻物状态", services.lost_repository.get_by_id(lost_carol.id).status.value)

        completed = services.claims.complete_handover(bob, claim.id)
        show("确认交还", f"claim #{completed.id} → {completed.status.value}")
        show("寻物状态", services.lost_repository.get_by_id(lost.id).status.value)
        show("招领状态", services.found_repository.get_by_id(found.id).status.value)

        section("6. 操作日志（最近 10 条）")
        for entry in reversed(services.logs.list_recent(limit=10)):
            if entry.target_type and entry.target_id is not None:
                target = f"{entry.target_type}#{entry.target_id}"
            elif entry.target_type:
                target = entry.target_type
            else:
                target = "-"
            show(entry.action, f"actor={entry.actor_id} target={target}")

        section("7. 从备份恢复（回到认领前）")
        services.admin.restore_database(admin, backup)
        show("寻物状态", services.lost_repository.get_by_id(lost.id).status.value)
        show("招领状态", services.found_repository.get_by_id(found.id).status.value)
        show("说明", "备份恢复会覆盖恢复点之后的业务数据，恢复前已自动备份当前库")

        section("完成")
        if temporary is not None:
            show("演示目录", "临时目录，退出后自动删除")
        else:
            show("演示目录", data_dir)
        return 0
    finally:
        if temporary is not None:
            temporary.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
