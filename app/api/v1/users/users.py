from fastapi import APIRouter, Query

from app.core.dependency import CurrentUser
from app.schemas.base import Success, SuccessExtra
from app.schemas.users import ResetPasswordRequest, UserCreate, UserUpdate
from app.services import user_admin_service

router = APIRouter()


@router.get("/list", summary="查看用户列表")
async def list_user(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=200, description="每页数量"),
    username: str = Query("", max_length=128, description="用户名称，用于搜索"),
    nickname: str = Query("", max_length=128, description="昵称，用于搜索"),
    email: str = Query("", max_length=128, description="邮箱地址"),
    keyword: str = Query("", max_length=128, description="综合关键词（ID/用户名/昵称/邮箱/手机号）"),
    is_active: bool | None = Query(None, description="账户启用状态"),
    is_superuser: bool | None = Query(None, description="是否超级管理员"),
    role_id: int | None = Query(None, ge=1, description="按角色ID筛选"),
):
    result = await user_admin_service.list_users(
        page=page,
        page_size=page_size,
        username=username,
        nickname=nickname,
        email=email,
        keyword=keyword,
        is_active=is_active,
        is_superuser=is_superuser,
        role_id=role_id,
    )
    return SuccessExtra(**result)


@router.get("/get", summary="查看用户")
async def get_user(user_id: int = Query(..., ge=1, description="用户ID")):
    return Success(data=await user_admin_service.get_user_detail(user_id))


@router.post("/create", summary="创建用户")
async def create_user(user_in: UserCreate, current_user: CurrentUser):
    await user_admin_service.create_user(user_in, actor=current_user)
    return Success(msg="创建成功")


@router.post("/update", summary="更新用户")
async def update_user(user_in: UserUpdate, current_user: CurrentUser):
    await user_admin_service.update_user(user_in, actor=current_user)
    return Success(msg="更新成功")


@router.delete("/delete", summary="删除用户")
async def delete_user(current_user: CurrentUser, user_id: int = Query(..., ge=1, description="用户ID")):
    await user_admin_service.delete_user(user_id=user_id, actor=current_user)
    return Success(msg="删除成功")


@router.post("/reset_password", summary="重置密码")
async def reset_password(payload: ResetPasswordRequest, current_user: CurrentUser):
    await user_admin_service.reset_user_password(payload, actor=current_user)
    return Success(msg="密码更新成功")
