from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Path as FastAPIPath, Query, Request
from fastapi.responses import FileResponse

from app.core.dependency import AuthControl
from app.repositories.audit_log_repository import (
    AUDIT_LOG_DETAIL_FIELDS,
    AUDIT_LOG_LIST_FIELDS,
    audit_log_repository,
    decode_audit_cursor as decode_cursor,
    encode_audit_cursor as encode_cursor,
)
from app.schemas.audit_logs import AuditLogExportRequest
from app.schemas.base import Success
from app.services import audit_log_service

router = APIRouter()

build_query_filter = audit_log_repository.build_query_filter


@router.get("/list", summary="查看操作日志")
async def get_audit_log_list(
    request: Request,
    page_size: int = Query(100, description="每页数量", ge=1, le=200),
    cursor: Optional[str] = Query(None, max_length=256, description="游标，取上一页最后一条记录生成"),
    request_id: str = Query("", max_length=64, description="请求追踪ID"),
    username: str = Query("", max_length=64, description="操作人名称"),
    user_uuid: str = Query("", max_length=64, description="操作人UID"),
    module: str = Query("", max_length=64, description="功能模块（模糊匹配）"),
    modules: str = Query("", max_length=500, description="功能模块多选（逗号分隔精确匹配）"),
    method: str = Query("", max_length=16, description="请求方法"),
    path: str = Query("", max_length=255, description="请求路径"),
    summary: str = Query("", max_length=128, description="接口描述"),
    status: Optional[int] = Query(None, description="状态码"),
    status_group: str = Query("", max_length=16, description="状态码分组（2xx/3xx/4xx/5xx/abnormal）"),
    ip_address: str = Query("", max_length=64, description="IP地址"),
    operation_type: str = Query("", max_length=32, description="操作类型"),
    log_level: str = Query("", max_length=16, description="日志级别"),
    keyword: str = Query("", max_length=128, description="综合关键词"),
    min_response_time: Optional[int] = Query(None, ge=0, description="最小响应耗时(ms)"),
    start_time: Optional[datetime] = Query(None, description="开始时间"),
    end_time: Optional[datetime] = Query(None, description="结束时间"),
):
    actor = getattr(request.state, "current_user", None)
    result = await audit_log_service.list_audit_logs(
        page_size=page_size,
        cursor=cursor,
        request_id=request_id,
        username=username,
        user_uuid=user_uuid,
        module=module,
        modules=modules,
        method=method,
        path=path,
        summary=summary,
        status=status,
        status_group=status_group,
        ip_address=ip_address,
        operation_type=operation_type,
        log_level=log_level,
        keyword=keyword,
        min_response_time=min_response_time,
        start_time=start_time,
        end_time=end_time,
        actor=actor,
    )
    return Success(**result)


@router.get("/detail/{log_id}", summary="查看操作日志详情")
async def get_audit_log_detail(
    request: Request,
    log_id: int = FastAPIPath(..., ge=1, description="日志ID"),
):
    actor = getattr(request.state, "current_user", None)
    return Success(data=await audit_log_service.get_audit_log_detail(log_id, actor=actor))


@router.delete("/delete/{log_id}", summary="删除操作日志")
async def delete_audit_log(
    log_id: int = FastAPIPath(..., ge=1, description="日志ID"),
    current_user=Depends(AuthControl.is_authed),
):
    await audit_log_service.delete_audit_log(log_id, actor=current_user)
    return Success(msg="删除成功")


@router.delete("/batch_delete", summary="批量删除操作日志")
async def batch_delete_audit_logs(
    log_ids: List[int] = Body(..., min_length=1, max_length=1000, description="日志ID列表"),
    current_user=Depends(AuthControl.is_authed),
):
    count = await audit_log_service.batch_delete_audit_logs(log_ids, actor=current_user)
    return Success(data={"deleted": count}, msg=f"成功删除 {count} 条日志")


@router.delete("/clear", summary="清空操作日志")
async def clear_audit_logs(
    days: Optional[int] = Query(None, ge=1, le=3650, description="清除多少天前的日志，不提供则清除所有"),
    current_user=Depends(AuthControl.is_authed),
):
    count = await audit_log_service.clear_audit_logs(days=days, actor=current_user)
    return Success(data={"cleared": count}, msg=f"成功清除 {count} 条日志")


@router.post("/export", summary="导出操作日志")
async def export_audit_logs(
    payload: AuditLogExportRequest = Body(default_factory=AuditLogExportRequest),
    current_user=Depends(AuthControl.is_authed),
):
    result = await audit_log_service.export_audit_logs(payload, actor=current_user)
    return Success(
        data=result,
        msg=f"日志导出完成（共 {result['count']} 条），文件保存为 {result['filename']}",
    )


@router.get("/download/{filename}", summary="下载导出的日志文件")
async def download_export_file(
    filename: str = FastAPIPath(..., max_length=128, description="导出文件名"),
    current_user=Depends(AuthControl.is_authed),
):
    file_path = audit_log_service.resolve_export_file_path(filename, actor=current_user)
    return FileResponse(path=str(file_path), filename=filename, media_type="text/csv")


@router.get("/statistics", summary="获取操作日志统计信息")
async def get_audit_log_statistics(
    days: int = Query(7, description="统计最近几天的数据", ge=1, le=30),
    current_user=Depends(AuthControl.is_authed),
):
    return Success(data=await audit_log_service.get_audit_log_statistics(days, actor=current_user))


__all__ = [
    "AUDIT_LOG_DETAIL_FIELDS",
    "AUDIT_LOG_LIST_FIELDS",
    "build_query_filter",
    "decode_cursor",
    "encode_cursor",
    "router",
]
