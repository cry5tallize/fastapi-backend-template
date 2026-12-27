import asyncio
import time

from sqlalchemy import select

from app.db.mixins import NOT_DELETED
from app.models.user import User
from tests.conftest import SessionFactory


def test_not_deleted_constant_is_minus_one() -> None:
    assert NOT_DELETED == -1


def test_user_deleted_at_column_definition() -> None:
    column = User.__table__.columns["deleted_at"]

    assert column.type.__class__.__name__ in {"BigInteger", "BIGINT"}
    assert column.nullable is False
    assert column.default is not None
    assert column.default.arg == NOT_DELETED
    assert column.server_default is not None


async def test_new_user_defaults_to_not_deleted(session_factory: SessionFactory) -> None:
    async with session_factory() as session:
        user = User(email="a@example.com", username="alice", hashed_password="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)

        assert user.deleted_at == -1
        assert user.is_deleted is False


async def test_soft_delete_and_restore_on_model(session_factory: SessionFactory) -> None:
    async with session_factory() as session:
        user = User(email="a@example.com", username="alice", hashed_password="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)

        before = int(time.time() * 1000)
        user.soft_delete()
        deleted_at = user.deleted_at
        assert user.is_deleted is True
        assert before <= deleted_at <= int(time.time() * 1000)
        assert len(str(deleted_at)) == 13

        # 重复调用 soft_delete 不会覆盖首次删除时间
        await asyncio.sleep(0.01)
        user.soft_delete()
        assert user.deleted_at == deleted_at

        await session.commit()
        await session.refresh(user)
        assert user.deleted_at == deleted_at
        assert user.updated_at >= user.created_at

        user.restore()
        assert user.is_deleted is False
        assert user.deleted_at == NOT_DELETED
        await session.commit()
        await session.refresh(user)
        assert user.deleted_at == NOT_DELETED


async def test_soft_deleted_user_is_hidden_but_kept_in_database(
    client, session_factory: SessionFactory
) -> None:
    created = (
        await client.post(
            "/api/v1/users",
            json={"email": "alice@example.com", "username": "alice", "password": "s3cret-password"},
        )
    ).json()

    deleted = await client.delete(f"/api/v1/users/{created['id']}")
    assert deleted.status_code == 204

    # 接口层面：详情 404，列表不再返回
    assert (await client.get(f"/api/v1/users/{created['id']}")).status_code == 404
    assert (await client.get("/api/v1/users")).json() == []

    # 数据库层面：记录仍存在，deleted_at 为毫秒时间戳
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.id == created["id"]))
        assert user is not None
        assert user.deleted_at != NOT_DELETED
        assert user.deleted_at >= created["created_at"]
        assert len(str(user.deleted_at)) == 13
        assert user.is_deleted is True


async def test_soft_deleted_user_still_occupies_unique_email(
    client, session_factory: SessionFactory
) -> None:
    payload = {"email": "alice@example.com", "username": "alice", "password": "s3cret-password"}
    created = (await client.post("/api/v1/users", json=payload)).json()
    await client.delete(f"/api/v1/users/{created['id']}")

    # 软删除记录仍占用数据库唯一索引，避免直接触发 IntegrityError
    response = await client.post(
        "/api/v1/users",
        json={**payload, "username": "alice2"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


async def test_repository_filters_deleted_records_by_default(
    client, session_factory: SessionFactory
) -> None:
    from app.repositories.user import UserRepository

    payload = {"email": "alice@example.com", "username": "alice", "password": "s3cret-password"}
    created = (await client.post("/api/v1/users", json=payload)).json()
    await client.delete(f"/api/v1/users/{created['id']}")

    async with session_factory() as session:
        repo = UserRepository(session)
        assert await repo.get(created["id"]) is None
        assert await repo.get_by_email("alice@example.com") is None
        assert await repo.get_by_username("alice") is None
        assert await repo.list() == []
        # 显式包含已删除记录时可以查到
        deleted = await repo.get_by_email("alice@example.com", include_deleted=True)
        assert deleted is not None
        assert deleted.is_deleted is True
