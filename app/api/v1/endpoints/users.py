from fastapi import APIRouter, Query, Response, status

from app.api.deps import UserServiceDep
from app.models.user import User
from app.schemas.user import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED, summary="创建用户")
async def create_user(payload: UserCreate, service: UserServiceDep) -> User:
    return await service.create_user(payload)


@router.get("", response_model=list[UserRead], summary="用户列表")
async def list_users(
    service: UserServiceDep,
    offset: int = Query(0, ge=0, description="跳过条数"),
    limit: int = Query(20, ge=1, le=100, description="返回条数"),
) -> list[User]:
    return await service.list_users(offset=offset, limit=limit)


@router.get("/{user_id}", response_model=UserRead, summary="用户详情")
async def get_user(user_id: int, service: UserServiceDep) -> User:
    return await service.get_user(user_id)


@router.patch("/{user_id}", response_model=UserRead, summary="更新用户")
async def update_user(user_id: int, payload: UserUpdate, service: UserServiceDep) -> User:
    return await service.update_user(user_id, payload)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="删除用户")
async def delete_user(user_id: int, service: UserServiceDep) -> Response:
    await service.delete_user(user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
