"""成员四数据业务层测试：仓储 CRUD、发布/认领状态流转、备份恢复。

测试使用 ``tmp_path`` 下的临时数据库与图片目录，不依赖真实用户数据、网络或
模型权重，可直接在 CI 或本地 ``pytest`` 中运行。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest
from app.core.exceptions import (
    ClaimStateError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    StorageError,
    ValidationError,
)
from app.models.claim import AppealStatus, ClaimStatus
from app.models.description import DescriptionSource, StructuredDescription
from app.models.found_item import FoundItem, FoundItemStatus
from app.models.lost_item import LostItem, LostItemStatus
from app.models.user import User, UserRole
from app.services.admin_service import AdminService
from app.services.claim_service import ClaimService
from app.services.found_item_service import FoundItemService
from app.services.lost_item_service import LostItemService
from app.services.notification_service import NotificationService
from app.services.permission_service import PermissionService
from app.storage.backup import validate_backup
from app.storage.database import Database
from app.storage.db_initializer import SCHEMA_VERSION
from app.storage.file_storage import ImageStorage
from app.storage.repositories.claim_repository import ClaimRepository
from app.storage.repositories.found_repository import FoundItemRepository
from app.storage.repositories.log_repository import LogRepository
from app.storage.repositories.lost_repository import LostItemRepository
from app.storage.repositories.notification_repository import NotificationRepository
from app.storage.repositories.user_repository import UserRepository

#: 1x1 透明 PNG，用于验证图片保存流程。
PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c636000000002000148af04130000000049454e44ae426082"
)


def _build_services(tmp_path: Path, database: Database) -> SimpleNamespace:
    permissions = PermissionService()
    users = UserRepository(database)
    logs = LogRepository(database)
    lost_repository = LostItemRepository(database)
    found_repository = FoundItemRepository(database)
    claim_repository = ClaimRepository(database)
    notification_repository = NotificationRepository(database)
    images = ImageStorage(tmp_path / "images", allowed_formats=("png",))
    images.ensure_layout()

    return SimpleNamespace(
        users=users,
        logs=logs,
        lost=LostItemService(
            lost_repository,
            images,
            permissions=permissions,
            logs=logs,
        ),
        found=FoundItemService(
            found_repository,
            images,
            permissions=permissions,
            logs=logs,
        ),
        claims=ClaimService(
            claim_repository,
            lost_repository,
            found_repository,
            users=users,
            permissions=permissions,
            database=database,
            logs=logs,
            notifications=notification_repository,
        ),
        notifications=NotificationService(
            notification_repository,
            permissions=permissions,
        ),
        notification_repository=notification_repository,
        admin=AdminService(users, logs, database, permissions=permissions),
        images=images,
        database=database,
        lost_repository=lost_repository,
        found_repository=found_repository,
    )


def _make_user(
    services: SimpleNamespace,
    username: str,
    *,
    role: UserRole = UserRole.USER,
) -> User:
    return services.users.add(
        User(
            username=username,
            password_hash="scrypt$demo$not-a-real-hash",
            display_name=username.title(),
            role=role,
        )
    )


@pytest.fixture
def services(tmp_path: Path, database: Database) -> SimpleNamespace:
    return _build_services(tmp_path, database)


def test_user_repository_add_get_update_and_conflict(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")

    assert alice.id is not None
    loaded = services.users.get_by_id(alice.id)
    assert loaded is not None
    assert loaded.username == "alice"
    assert services.users.get_by_username("alice").id == alice.id  # type: ignore[union-attr]

    with pytest.raises(ConflictError):
        _make_user(services, "alice")

    alice.display_name = "Alice Zhang"
    services.users.update(alice)
    assert services.users.get_by_id(alice.id).display_name == "Alice Zhang"  # type: ignore[union-attr]
    assert [item.username for item in services.users.list_all(keyword="Zhang")] == ["alice"]


def test_lost_repository_maps_structured_description_and_images(
    services: SimpleNamespace,
    tmp_path: Path,
) -> None:
    alice = _make_user(services, "alice")
    source = tmp_path / "umbrella.png"
    source.write_bytes(PNG_BYTES)
    relative = services.images.save_image(source, owner_id=alice.id)

    item = services.lost_repository.add(
        LostItem(
            owner_id=alice.id,
            title="丢失雨伞",
            raw_description="黑色长柄雨伞",
            structured_description=StructuredDescription(
                raw_description="黑色长柄雨伞",
                item_name="雨伞",
                keywords=("黑色", "长柄"),
                source=DescriptionSource.LLM_ASSISTED,
            ),
            image_paths=(relative.as_posix(),),
        )
    )

    loaded = services.lost_repository.get_by_id(item.id)  # type: ignore[arg-type]
    assert loaded is not None
    assert loaded.image_paths == (relative.as_posix(),)
    assert loaded.structured_description is not None
    assert loaded.structured_description.item_name == "雨伞"
    assert loaded.structured_description.keywords == ("黑色", "长柄")
    assert loaded.structured_description.raw_description == "黑色长柄雨伞"


def test_publish_search_and_close(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失校园卡",
        raw_description="蓝色卡套，姓名首字母 A.Z.",
        category="证件",
        location="图书馆",
    )
    found = services.found.publish(
        bob,
        title="捡到校园卡",
        raw_description="在图书馆三楼自习区捡到一张校园卡",
        category="证件",
        location="图书馆三楼",
    )

    assert lost.id is not None and found.id is not None
    assert lost.status == LostItemStatus.OPEN
    assert found.status == FoundItemStatus.AVAILABLE
    assert services.lost.get(alice, lost.id).title == "丢失校园卡"
    assert [item.id for item in services.lost.list_public(keyword="校园卡")] == [lost.id]
    assert [item.id for item in services.found.list_public(keyword="图书馆")] == [found.id]
    assert services.lost.list_own(alice, status=LostItemStatus.OPEN)[0].id == lost.id

    closed = services.lost.close(alice, lost.id)
    assert closed.status == LostItemStatus.CLOSED
    with pytest.raises(ConflictError):
        services.lost.close(alice, lost.id)

    with pytest.raises(PermissionDeniedError):
        services.lost.close(bob, lost.id)
    with pytest.raises(NotFoundError):
        services.lost.get(alice, 9999)


def test_claim_approve_and_complete_flow(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")
    carol = _make_user(services, "carol")

    lost = services.lost.publish(
        alice,
        title="丢失黑色雨伞",
        raw_description="黑色长柄雨伞，伞柄有划痕",
        category="雨伞",
        location="教学楼 A",
    )
    found = services.found.publish(
        bob,
        title="捡到黑色雨伞",
        raw_description="教学楼 A 门口捡到黑色长柄雨伞",
        category="雨伞",
        location="教学楼 A",
    )

    claim = services.claims.submit(
        alice,
        lost_item_id=lost.id,
        found_item_id=found.id,
        message="伞柄有划痕，是我的",
    )
    assert claim.status == ClaimStatus.PENDING_REVIEW
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.CLAIM_PENDING
    assert services.claims.list_mine(alice)[0].id == claim.id
    assert services.claims.list_received(bob)[0].id == claim.id

    with pytest.raises(ConflictError):
        services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)

    with pytest.raises(PermissionDeniedError):
        services.claims.review(carol, claim.id, approved=True)

    reviewed = services.claims.review(bob, claim.id, approved=True, note="描述一致")
    assert reviewed.status == ClaimStatus.APPROVED
    assert reviewed.reviewed_by == bob.id
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.RESERVED

    completed = services.claims.complete_handover(bob, claim.id)
    assert completed.status == ClaimStatus.COMPLETED
    assert completed.completed_at is not None
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.RETURNED
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.CLOSED

    actions = {log.action for log in services.logs.list_recent()}
    expected = {
        "lost_item.publish",
        "found_item.publish",
        "claim.submit",
        "claim.review",
        "claim.complete",
    }
    assert expected <= actions


def test_user_cannot_claim_own_found_record(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    lost = services.lost.publish(
        alice,
        title="丢失黑色耳机",
        raw_description="黑色入耳式耳机，充电盒有贴纸",
    )
    found = services.found.publish(
        alice,
        title="捡到黑色耳机",
        raw_description="教学楼捡到黑色耳机和充电盒",
    )

    with pytest.raises(PermissionDeniedError, match="不能认领自己发布"):
        services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.OPEN
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.AVAILABLE


def test_claim_reject_and_cancel(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失水杯",
        raw_description="白色保温杯",
        category="水杯",
    )
    found = services.found.publish(
        bob,
        title="捡到水杯",
        raw_description="白色保温杯，放在食堂",
        category="水杯",
    )

    first = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    rejected = services.claims.review(bob, first.id, approved=False, note="颜色不符")
    assert rejected.status == ClaimStatus.REJECTED
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.MATCHED
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.AVAILABLE

    second = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    cancelled = services.claims.cancel(alice, second.id)
    assert cancelled.status == ClaimStatus.CANCELLED
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.MATCHED

    with pytest.raises(ClaimStateError):
        services.claims.cancel(alice, second.id)


def test_claim_lifecycle_creates_private_notifications(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")
    lost = services.lost.publish(alice, title="丢失水杯", raw_description="蓝色保温杯")
    found = services.found.publish(bob, title="蓝色保温杯", raw_description="蓝色杯身，黑盖")

    claim = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    assert services.notifications.count_unread(bob) == 1
    assert services.notifications.count_unread(alice) == 0
    finder_message = services.notifications.list_for_user(bob)[0]
    assert finder_message.title == "收到新的认领申请"
    assert "丢失水杯" in finder_message.message or "蓝色保温杯" in finder_message.message

    approved = services.claims.review(bob, claim.id, approved=True, note="杯盖细节一致")
    assert approved.status == ClaimStatus.APPROVED
    assert services.notifications.count_unread(alice) == 1
    assert services.notifications.list_for_user(alice)[0].title == "认领申请已同意"

    completed = services.claims.complete_handover(bob, claim.id)
    assert completed.status == ClaimStatus.COMPLETED
    assert services.notifications.count_unread(alice) == 2
    assert services.notifications.list_for_user(alice)[0].title == "物品交还已确认"

    message = services.notifications.list_for_user(alice)[0]
    assert message.id is not None
    assert services.notifications.mark_read(alice, message.id)
    assert services.notifications.count_unread(alice) == 1
    assert services.notifications.mark_all_read(alice) == 1
    assert services.notifications.count_unread(alice) == 0
    assert services.notifications.count_unread(bob) == 1


def test_claim_appeal_notifies_admin_and_claimant(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")
    admin = _make_user(services, "admin01", role=UserRole.ADMIN)
    lost = services.lost.publish(alice, title="丢失耳机", raw_description="白色无线耳机")
    found = services.found.publish(bob, title="无线耳机", raw_description="白色耳机盒")
    claim = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    services.claims.review(bob, claim.id, approved=False, note="请补充耳机盒细节")

    services.claims.request_admin_review(alice, claim.id, message="盒内左耳有一个蓝色贴纸")
    assert services.notifications.count_unread(admin) == 1
    assert services.notifications.list_for_user(admin)[0].title == "收到认领复核申请"

    services.claims.resolve_appeal(admin, claim.id, approved=False, note="说明不足")
    assert services.notifications.count_unread(alice) == 2
    assert services.notifications.list_for_user(alice)[0].title == "管理员复核已完成"


def test_rejected_claim_can_be_appealed_to_admin(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")
    admin = _make_user(services, "admin01", role=UserRole.ADMIN)
    lost = services.lost.publish(
        alice,
        title="丢失学生卡套",
        raw_description="透明卡套，背面贴了蓝色星星",
    )
    found = services.found.publish(
        bob,
        title="捡到透明卡套",
        raw_description="教学楼找到透明卡套，背面有蓝色贴纸",
    )
    claim = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    rejected = services.claims.review(bob, claim.id, approved=False, note="需要再核对卡套细节")
    assert rejected.status == ClaimStatus.REJECTED

    appealed = services.claims.request_admin_review(
        alice,
        claim.id,
        message="我可以描述贴纸的位置和卡套内的卡片信息。",
    )
    assert appealed.appeal_status == AppealStatus.PENDING
    assert services.claims.list_pending_appeals(admin)[0].id == claim.id
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.CLAIM_PENDING

    with pytest.raises(PermissionDeniedError):
        services.claims.resolve_appeal(bob, claim.id, approved=True)

    resolved = services.claims.resolve_appeal(
        admin,
        claim.id,
        approved=True,
        note="补充核验信息与候选记录相符",
    )
    assert resolved.status == ClaimStatus.APPROVED
    assert resolved.appeal_status == AppealStatus.APPROVED
    assert resolved.reviewed_by == admin.id
    assert resolved.reviewed_at is not None
    assert resolved.appeal_reviewed_by == admin.id
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.RESERVED
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.CLAIM_PENDING


def test_appeal_requires_reason_and_admin_note_is_validated(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")
    admin = _make_user(services, "admin01", role=UserRole.ADMIN)
    lost = services.lost.publish(alice, title="丢失鼠标", raw_description="无线鼠标")
    found = services.found.publish(bob, title="捡到鼠标", raw_description="教室捡到无线鼠标")
    claim = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    services.claims.review(bob, claim.id, approved=False)

    with pytest.raises(ValidationError):
        services.claims.request_admin_review(alice, claim.id, message="   ")

    services.claims.request_admin_review(alice, claim.id, message="可以提供购买凭证")
    with pytest.raises(ValidationError):
        services.claims.resolve_appeal(admin, claim.id, approved=False, note="x" * 501)


def test_claim_submit_requires_lost_item_owner(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失耳机",
        raw_description="白色无线耳机",
    )
    found = services.found.publish(
        bob,
        title="捡到耳机",
        raw_description="图书馆捡到白色无线耳机",
    )

    with pytest.raises(PermissionDeniedError):
        services.claims.submit(bob, lost_item_id=lost.id, found_item_id=found.id)


def test_claim_cannot_be_submitted_to_locked_archive_owner(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    archive_owner = _make_user(services, "archive_owner", role=UserRole.USER)
    archive_owner.is_active = False
    services.users.update(archive_owner)
    lost = services.lost.publish(
        alice,
        title="丢失校园卡",
        raw_description="蓝色卡套，背面有贴纸",
    )
    found = services.found_repository.add(
        FoundItem(
            finder_id=archive_owner.id,
            title="静态演示校园卡",
            raw_description="蓝色卡套校园卡",
        )
    )

    with pytest.raises(ClaimStateError, match="有效拾得者"):
        services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)


def test_admin_can_list_all_lost_queries_and_claims(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    carol = _make_user(services, "carol")
    bob = _make_user(services, "bobby")
    admin = _make_user(services, "admin01", role=UserRole.ADMIN)
    lost_alice = services.lost.publish(
        alice,
        title="丢失耳机",
        raw_description="白色耳机盒",
    )
    lost_carol = services.lost.publish(
        carol,
        title="丢失书本",
        raw_description="蓝色封面的书",
    )
    found_one = services.found.publish(bob, title="捡到耳机", raw_description="白色耳机盒")
    found_two = services.found.publish(bob, title="捡到书", raw_description="蓝色封面书")
    first = services.claims.submit(
        alice,
        lost_item_id=lost_alice.id,
        found_item_id=found_one.id,
    )
    second = services.claims.submit(
        carol,
        lost_item_id=lost_carol.id,
        found_item_id=found_two.id,
    )

    with pytest.raises(PermissionDeniedError):
        services.lost.list_all(alice)
    with pytest.raises(PermissionDeniedError):
        services.claims.list_all(alice)

    assert {item.id for item in services.lost.list_all(admin)} >= {
        lost_alice.id,
        lost_carol.id,
    }
    assert {claim.id for claim in services.claims.list_all(admin)} >= {
        first.id,
        second.id,
    }


def test_claim_submit_rolls_back_when_status_update_fails(
    services: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失充电器",
        raw_description="白色 65W 充电器",
    )
    found = services.found.publish(
        bob,
        title="捡到充电器",
        raw_description="图书馆捡到白色充电器",
    )

    def fail_update(*args: object, **kwargs: object) -> None:
        raise StorageError("模拟寻物状态更新失败")

    monkeypatch.setattr(services.lost_repository, "update_status", fail_update)

    with pytest.raises(StorageError):
        services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)

    # 认领申请插入与寻物状态更新在同一事务中，失败后必须一起回滚。
    assert services.claims.list_mine(alice) == []
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.OPEN
    assert all(log.action != "claim.submit" for log in services.logs.list_recent())


def test_concurrent_duplicate_submit_only_one_wins(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失钥匙",
        raw_description="一串宿舍钥匙",
    )
    found = services.found.publish(
        bob,
        title="捡到钥匙",
        raw_description="操场捡到一串钥匙",
    )

    barrier = Barrier(2)

    def attempt() -> str:
        barrier.wait(timeout=10)
        try:
            services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
            return "ok"
        except (ClaimStateError, ConflictError) as exc:
            return type(exc).__name__

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))

    assert results.count("ok") == 1
    assert len(services.claims.list_mine(alice)) == 1


def test_different_claimants_can_claim_same_found(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    carol = _make_user(services, "carol")
    bob = _make_user(services, "bobby")

    lost_alice = services.lost.publish(
        alice,
        title="丢失蓝色水杯",
        raw_description="蓝色保温杯，杯盖有贴纸",
    )
    lost_carol = services.lost.publish(
        carol,
        title="丢失银色水杯",
        raw_description="银色保温杯，黑色杯盖",
    )
    found = services.found.publish(
        bob,
        title="捡到保温杯",
        raw_description="教学楼捡到一个保温杯",
    )

    first = services.claims.submit(
        alice,
        lost_item_id=lost_alice.id,
        found_item_id=found.id,
    )
    second = services.claims.submit(
        carol,
        lost_item_id=lost_carol.id,
        found_item_id=found.id,
    )

    assert first.status == ClaimStatus.PENDING_REVIEW
    assert second.status == ClaimStatus.PENDING_REVIEW
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.AVAILABLE
    assert services.lost_repository.get_by_id(lost_alice.id).status == LostItemStatus.CLAIM_PENDING
    assert services.lost_repository.get_by_id(lost_carol.id).status == LostItemStatus.CLAIM_PENDING


def test_approve_auto_rejects_competing_claim(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    carol = _make_user(services, "carol")
    bob = _make_user(services, "bobby")

    lost_alice = services.lost.publish(
        alice,
        title="丢失黑色钱包",
        raw_description="黑色短款钱包",
    )
    lost_carol = services.lost.publish(
        carol,
        title="丢失棕色钱包",
        raw_description="棕色长款钱包",
    )
    found = services.found.publish(
        bob,
        title="捡到钱包",
        raw_description="食堂捡到一个黑色钱包",
    )

    first = services.claims.submit(
        alice,
        lost_item_id=lost_alice.id,
        found_item_id=found.id,
    )
    second = services.claims.submit(
        carol,
        lost_item_id=lost_carol.id,
        found_item_id=found.id,
    )

    services.claims.review(bob, first.id, approved=True, note="描述一致")

    received = {claim.id: claim for claim in services.claims.list_received(bob)}
    assert received[first.id].status == ClaimStatus.APPROVED
    assert received[second.id].status == ClaimStatus.REJECTED
    assert "自动" in (received[second.id].review_note or "")
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.RESERVED
    assert services.lost_repository.get_by_id(lost_alice.id).status == LostItemStatus.CLAIM_PENDING
    assert services.lost_repository.get_by_id(lost_carol.id).status == LostItemStatus.MATCHED

    services.claims.complete_handover(bob, first.id)
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.RETURNED
    assert services.lost_repository.get_by_id(lost_alice.id).status == LostItemStatus.CLOSED


def test_concurrent_approval_only_one_wins(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    carol = _make_user(services, "carol")
    bob = _make_user(services, "bobby")

    lost_alice = services.lost.publish(
        alice,
        title="丢失眼镜",
        raw_description="黑框眼镜",
    )
    lost_carol = services.lost.publish(
        carol,
        title="丢失眼镜盒",
        raw_description="蓝色眼镜盒",
    )
    found = services.found.publish(
        bob,
        title="捡到眼镜",
        raw_description="教室捡到黑框眼镜",
    )

    first = services.claims.submit(
        alice,
        lost_item_id=lost_alice.id,
        found_item_id=found.id,
    )
    second = services.claims.submit(
        carol,
        lost_item_id=lost_carol.id,
        found_item_id=found.id,
    )

    barrier = Barrier(2)

    def approve(claim_id: int) -> str:
        barrier.wait(timeout=10)
        try:
            services.claims.review(bob, claim_id, approved=True)
            return "approved"
        except ClaimStateError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(approve, (first.id, second.id)))

    assert results.count("approved") == 1
    received = services.claims.list_received(bob)
    assert sum(claim.status == ClaimStatus.APPROVED for claim in received) == 1
    assert sum(claim.status == ClaimStatus.REJECTED for claim in received) == 1
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.RESERVED


def test_found_close_blocked_by_pending_claim(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失手环",
        raw_description="黑色运动手环",
    )
    found = services.found.publish(
        bob,
        title="捡到手环",
        raw_description="操场捡到黑色手环",
    )
    claim = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)

    with pytest.raises(PermissionDeniedError, match="只能操作自己发布的记录"):
        services.found.close(alice, found.id)

    with pytest.raises(ClaimStateError):
        services.found.close(bob, found.id)
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.AVAILABLE

    services.claims.cancel(alice, claim.id)
    closed = services.found.close(bob, found.id)
    assert closed.status == FoundItemStatus.CLOSED


def test_concurrent_close_and_submit_never_leaves_orphan_claim(
    services: SimpleNamespace,
) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失笔记本",
        raw_description="银灰色轻薄笔记本",
    )
    found = services.found.publish(
        bob,
        title="捡到笔记本",
        raw_description="教室捡到银灰色笔记本",
    )

    barrier = Barrier(2)

    def close_item() -> str:
        barrier.wait(timeout=10)
        try:
            services.lost.close(alice, lost.id)
            return "closed"
        except (ClaimStateError, ConflictError):
            return "close_blocked"

    def submit_claim() -> str:
        barrier.wait(timeout=10)
        try:
            services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
            return "claimed"
        except (ClaimStateError, ConflictError):
            return "claim_blocked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(close_item), pool.submit(submit_claim)]
        outcomes = [future.result() for future in results]

    status = services.lost_repository.get_by_id(lost.id).status
    claims = services.claims.list_mine(alice)
    if status == LostItemStatus.CLOSED:
        assert claims == []
        assert "claimed" not in outcomes
    else:
        assert status == LostItemStatus.CLAIM_PENDING
        assert len(claims) == 1
        assert "closed" not in outcomes


def test_cancel_approved_releases_found_and_lost(services: SimpleNamespace) -> None:
    alice = _make_user(services, "alice")
    bob = _make_user(services, "bobby")

    lost = services.lost.publish(
        alice,
        title="丢失校园卡",
        raw_description="校园卡，姓名首字母 A.Z.",
    )
    found = services.found.publish(
        bob,
        title="捡到校园卡",
        raw_description="图书馆捡到校园卡",
    )
    claim = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    services.claims.review(bob, claim.id, approved=True)

    cancelled = services.claims.cancel(alice, claim.id)

    assert cancelled.status == ClaimStatus.CANCELLED
    assert services.found_repository.get_by_id(found.id).status == FoundItemStatus.AVAILABLE
    assert services.lost_repository.get_by_id(lost.id).status == LostItemStatus.MATCHED

    # 释放后允许重新认领。
    again = services.claims.submit(alice, lost_item_id=lost.id, found_item_id=found.id)
    assert again.id != claim.id
    assert again.status == ClaimStatus.PENDING_REVIEW


def test_backup_and_restore_round_trip(services: SimpleNamespace, tmp_path: Path) -> None:
    admin = _make_user(services, "admin01", role=UserRole.ADMIN)
    alice = _make_user(services, "alice")

    lost = services.lost.publish(
        alice,
        title="丢失笔记本",
        raw_description="黑色联想笔记本",
    )

    backup = services.admin.backup_database(admin, tmp_path / "backups")
    assert backup.is_file()
    assert validate_backup(backup) == SCHEMA_VERSION

    services.lost.close(alice, lost.id)
    assert services.lost.get(alice, lost.id).status == LostItemStatus.CLOSED

    services.admin.restore_database(admin, backup)
    assert services.lost.get(alice, lost.id).status == LostItemStatus.OPEN

    auto_backups = list((services.database.path.parent / "backups").glob("*.db"))
    assert auto_backups, "恢复前应自动备份当前数据库"


def test_admin_permissions_and_account_guard(services: SimpleNamespace) -> None:
    admin = _make_user(services, "admin01", role=UserRole.ADMIN)
    alice = _make_user(services, "alice")

    with pytest.raises(PermissionDeniedError):
        services.admin.list_users(alice)
    assert [user.username for user in services.admin.list_users(admin)] == ["admin01", "alice"]

    with pytest.raises(PermissionDeniedError):
        services.admin.set_user_active(admin, admin.id, active=False)

    services.admin.set_user_active(admin, alice.id, active=False)
    assert services.users.get_by_id(alice.id).is_active is False  # type: ignore[union-attr]
    services.admin.set_user_active(admin, alice.id, active=True)
    assert services.users.get_by_id(alice.id).is_active is True  # type: ignore[union-attr]

    actions = [log.action for log in services.admin.list_operation_logs(admin)]
    assert "admin.set_user_active" in actions


def test_image_storage_save_and_delete(services: SimpleNamespace, tmp_path: Path) -> None:
    source = tmp_path / "photo.png"
    source.write_bytes(PNG_BYTES)

    relative = services.images.save_image(source, owner_id=7)
    assert not relative.is_absolute()  # 返回的是相对路径
    absolute = services.images.absolute_path(relative)
    assert absolute.is_file()
    assert absolute.read_bytes() == PNG_BYTES

    services.images.delete_image(relative)
    assert not absolute.exists()
    # 重复删除保持幂等。
    services.images.delete_image(relative)
