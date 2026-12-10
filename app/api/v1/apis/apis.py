from fastapi import APIRouter, Query

from app.api.catalog import build_api_catalog_route_definitions
from app.core.dependency import CurrentUser
from app.core.exceptions import AuthorizationError
from app.schemas import Success, SuccessExtra
from app.schemas.apis import ApiBatchTagsUpdate, ApiTagRename, ApiUpdate
from app.services import api_admin_service

router = APIRouter()


def _ensure_superuser(current_user: CurrentUser, detail: str = "只有超级管理员可以执行此操作") -> None:
    if not current_user.is_superuser:
        raise AuthorizationError(detail)


@router.get("/list", summary="查看API列表")
async def list_api(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=200, description="每页数量"),
    path: str | None = Query(None, max_length=128, description="API路径"),
    summary: str | None = Query(None, max_length=128, description="API简介"),
    method: str | None = Query(None, max_length=32, description="HTTP请求方法"),
    tags: str | None = Query(None, max_length=256, description="API模块标签，多个以逗号分隔"),
    keyword: str | None = Query(None, max_length=128, description="综合关键词（匹配路径、描述、标签）"),
    status: str | None = Query(None, max_length=32, description="同步状态（synced/customized/stale）"),
):
    return SuccessExtra(
        **(
            await api_admin_service.list_apis(
                page=page,
                page_size=page_size,
                path=path,
                summary=summary,
                method=method,
                tags=tags,
                keyword=keyword,
                status=status,
            )
        )
    )


@router.get("/get", summary="查看Api")
async def get_api(id: int = Query(..., ge=1, description="Api ID")):
    return Success(data=await api_admin_service.get_api_detail(id))


@router.post("/update", summary="更新Api")
async def update_api(api_in: ApiUpdate):
    updated = await api_admin_service.update_api(api_in)
    return Success(data=updated, msg="更新成功")


@router.post("/batch_update_tags", summary="批量调整API所属模块")
async def batch_update_api_tags(payload: ApiBatchTagsUpdate):
    result = await api_admin_service.batch_update_tags(payload)
    return Success(
        data=result,
        msg=f"已将 {result['total']} 个接口归属到模块「{payload.tags}」",
    )


@router.post("/rename_tag", summary="重命名API模块标签")
async def rename_api_tag(payload: ApiTagRename):
    result = await api_admin_service.rename_tag(payload)
    return Success(
        data=result,
        msg=f"已将模块「{payload.old_tag}」重命名为「{payload.new_tag}」（共更新 {result['updated']} 个接口）",
    )


@router.delete("/delete", summary="删除Api")
async def delete_api(
    current_user: CurrentUser,
    api_id: int = Query(..., ge=1, description="ApiID"),
):
    _ensure_superuser(current_user, "只有超级管理员可以删除 API")
    await api_admin_service.delete_api(api_id)
    return Success(msg="删除成功")


@router.post("/refresh", summary="刷新API列表")
async def refresh_api(
    current_user: CurrentUser,
    overwrite_custom: bool = Query(False, description="是否强制重置人工自定义的描述和模块标签为代码定义"),
):
    _ensure_superuser(current_user, "只有超级管理员可以刷新 API 目录")
    result = await api_admin_service.refresh_api_catalog(
        build_api_catalog_route_definitions(),
        overwrite_custom=overwrite_custom,
    )
    preserved_note = f"，保留自定义 {result['preserved_custom']}" if result.get("preserved_custom") else ""
    msg = (
        f"扫描完成：共 {result['total']} 个接口"
        f"（新增 {result['created']}，同步更新 {result['updated']}，清理失效 {result['removed']}{preserved_note}）"
    )
    return Success(data=result, msg=msg)


@router.get("/tags", summary="获取所有API标签")
async def get_api_tags():
    return Success(data=await api_admin_service.get_api_tags())
