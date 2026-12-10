from __future__ import annotations

import asyncio
import csv
import json
import os
import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from tortoise import Tortoise
from tortoise.expressions import Q

from app.core.exceptions import AuthorizationError, InvalidParameterError, RecordNotFoundError
from app.models.admin import User
from app.repositories.audit_log_repository import audit_log_repository
from app.repositories.user_repository import user_repository
from app.schemas.audit_logs import AuditLogExportRequest
from app.settings import settings
from app.utils.datetime_utils import app_now, normalize_app_datetime
from app.utils.log_control import logger

AUDIT_EXPORT_DIR = settings.BASE_DIR / "exports" / "auditlogs"
AUDIT_EXPORT_MAX_ROWS = 50000
AUDIT_EXPORT_BATCH_SIZE = 2000
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "|", "%", "\t", "\r", "\n")
AUDIT_EXPORT_RETENTION_SECONDS = 24 * 60 * 60
SAFE_EXPORT_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+\.csv$")
OWNED_EXPORT_FILENAME_PATTERN = re.compile(r"^auditlog_export_u(\d+)_\d{14}_[0-9a-f]{16}\.csv$")
_RESTRICTED_AUDIT_PATH_PREFIX = "/api/v1/system_settings"

EXPORT_FIELD_MAP: tuple[tuple[str, str], ...] = (
    ("ID", "id"),
    ("请求追踪ID", "request_id"),
    ("用户ID", "user_id"),
    ("用户UID", "user_uuid"),
    ("用户名", "username"),
    ("功能模块", "module"),
    ("请求描述", "summary"),
    ("请求方法", "method"),
    ("请求路径", "path"),
    ("路由模板", "route_path"),
    ("HTTP状态码", "status"),
    ("业务状态码", "response_code"),
    ("响应时间(ms)", "response_time"),
    ("异常诊断摘要", "error_msg"),
    ("IP地址", "ip_address"),
    ("操作类型", "operation_type"),
    ("日志级别", "log_level"),
    ("创建时间", "created_at"),
    ("更新时间", "updated_at"),
)


def parse_user_agent(ua: str) -> dict[str, str]:
    raw = (ua or "").strip()
    if not raw:
        return {
            "browser": "未知客户端",
            "os": "未知系统",
            "device": "未知设备",
            "client_type": "unknown",
            "raw": "",
        }

    lowered = raw.lower()

    # Detect CLI / SDK / Automation clients first.
    cli_patterns: tuple[tuple[str, str], ...] = (
        (r"curl/([\d.]+)", "cURL"),
        (r"python-httpx/([\d.]+)", "Python HTTPX"),
        (r"python-requests/([\d.]+)", "Python Requests"),
        (r"aiohttp/([\d.]+)", "Python aiohttp"),
        (r"postmanruntime/([\d.]+)", "Postman"),
        (r"apifox/([\d.]+)", "Apifox"),
        (r"insomnia/([\d.]+)", "Insomnia"),
        (r"axios/([\d.]+)", "Axios"),
        (r"node-fetch/([\d.]+)", "Node Fetch"),
        (r"undici", "Node Undici"),
        (r"testclient", "FastAPI TestClient"),
    )
    for pattern, label in cli_patterns:
        match = re.search(pattern, lowered)
        if match:
            version = f" {match.group(1)}" if match.lastindex else ""
            return {
                "browser": f"{label}{version}",
                "os": "API / 脚本运行环境",
                "device": "命令行 / SDK",
                "client_type": "cli",
                "raw": raw,
            }

    if any(bot in lowered for bot in ("bot", "spider", "crawler", "headless")):
        return {
            "browser": "自动化脚本 / 爬虫",
            "os": "自动化环境",
            "device": "Bot / Headless",
            "client_type": "bot",
            "raw": raw,
        }

    # Operating system detection.
    os_name = "未知系统"
    if "windows nt 10.0" in lowered:
        os_name = "Windows 10 / 11"
    elif "windows nt" in lowered:
        os_name = "Windows"
    elif "android" in lowered:
        m = re.search(r"android\s+([\d.]+)", lowered)
        os_name = f"Android {m.group(1)}" if m else "Android"
    elif "iphone" in lowered or "ipad" in lowered or "cpu os" in lowered:
        os_name = "iOS / iPadOS"
    elif "mac os x" in lowered or "macintosh" in lowered:
        os_name = "macOS"
    elif "linux" in lowered:
        os_name = "Linux"

    # Browser detection (order matters: Edge/Opera before Chrome, Chrome before Safari).
    browser = "浏览器"
    browser_rules: tuple[tuple[str, str], ...] = (
        (r"edg/([\d.]+)", "Microsoft Edge"),
        (r"opr/([\d.]+)", "Opera"),
        (r"firefox/([\d.]+)", "Firefox"),
        (r"chrome/([\d.]+)", "Chrome"),
        (r"version/([\d.]+).*safari", "Safari"),
    )
    for pattern, name in browser_rules:
        match = re.search(pattern, lowered)
        if match:
            major = match.group(1).split(".")[0]
            browser = f"{name} {major}"
            break

    device = "移动端" if any(k in lowered for k in ("mobile", "android", "iphone", "ipad")) else "桌面端"
    return {
        "browser": browser,
        "os": os_name,
        "device": device,
        "client_type": "browser",
        "raw": raw,
    }


def diagnose_status(status: int, response_code: int | None, error_msg: str) -> dict[str, str]:
    effective_code = response_code if (response_code and response_code >= 400) else status
    if effective_code >= 500:
        return {
            "level": "error",
            "category": "服务端异常 (5xx)",
            "hint": "后端执行过程中出现未预期错误或下游依赖故障，建议结合请求追踪 ID 在服务端错误日志中排查堆栈。",
            "message": error_msg or "服务器内部错误",
        }
    if effective_code == 429:
        return {
            "level": "warning",
            "category": "触发访问限流 (429)",
            "hint": "该来源 IP 或账号在窗口期内的请求频率超过安全策略上限。",
            "message": error_msg or "请求过于频繁，已被限流拦截",
        }
    if effective_code == 422 or effective_code == 400:
        return {
            "level": "warning",
            "category": "参数或业务校验未通过",
            "hint": "客户端传入的参数不满足字段约束或业务规则，请核对请求查询参数与请求体载荷。",
            "message": error_msg or "请求参数或业务校验失败",
        }
    if effective_code == 403:
        return {
            "level": "warning",
            "category": "权限不足或访问受限 (403)",
            "hint": "当前角色未授予该接口权限、账号被禁用，或来源 IP 不在白名单内。",
            "message": error_msg or "当前操作被权限控制器拒绝",
        }
    if effective_code == 401:
        return {
            "level": "warning",
            "category": "身份认证失效 (401)",
            "hint": "请求缺少有效访问令牌、令牌已过期，或用户会话版本已变更。",
            "message": error_msg or "未授权访问或登录状态已过期",
        }
    if effective_code == 404:
        return {
            "level": "warning",
            "category": "目标资源不存在 (404)",
            "hint": "请求的记录已删除或接口路径不存在。",
            "message": error_msg or "请求的资源不存在",
        }
    if effective_code >= 400:
        return {
            "level": "warning",
            "category": f"客户端请求异常 ({effective_code})",
            "hint": "请求未能通过前置检查，请核对入参和权限上下文。",
            "message": error_msg or "请求处理失败",
        }
    return {
        "level": "info",
        "category": "请求正常完成",
        "hint": "接口正常响应并通过业务校验。",
        "message": "",
    }


def _estimate_json_bytes(value: Any) -> int:
    if value is None:
        return 0
    try:
        return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    except Exception:
        return len(str(value).encode("utf-8"))


def _prune_expired_exports(export_dir: Path, retention_seconds: int = AUDIT_EXPORT_RETENTION_SECONDS) -> None:
    if not export_dir.exists():
        return
    cutoff = time.time() - retention_seconds
    for candidate in export_dir.glob("auditlog_export_*.csv"):
        try:
            if candidate.is_file() and candidate.stat().st_mtime < cutoff:
                candidate.unlink(missing_ok=True)
        except OSError:
            continue


def _sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection payloads in exported CSV cells."""
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" \t\r\n\x00\x0b\x0c")
    if value.startswith(_CSV_FORMULA_PREFIXES) or stripped.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _prepare_export_tmp_sync(export_path: Path) -> Path:
    export_path.parent.mkdir(parents=True, exist_ok=True)
    _prune_expired_exports(export_path.parent)
    fieldnames = [display_name for display_name, _ in EXPORT_FIELD_MAP]
    tmp_path = export_path.with_suffix(".csv.tmp")
    with tmp_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
    return tmp_path


def _append_export_batch_sync(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    fieldnames = [display_name for display_name, _ in EXPORT_FIELD_MAP]
    with tmp_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        for row in rows:
            csv_row: dict[str, Any] = {}
            for display_name, field_name in EXPORT_FIELD_MAP:
                value = row.get(field_name)
                if field_name in ("created_at", "updated_at") and isinstance(value, datetime):
                    value = value.strftime("%Y-%m-%d %H:%M:%S")
                csv_row[display_name] = _sanitize_csv_cell(value)
            writer.writerow(csv_row)


def _finalize_export_tmp_sync(tmp_path: Path, export_path: Path) -> None:
    os.replace(tmp_path, export_path)


def _write_export_csv_sync(export_path: Path, rows: list[dict[str, Any]]) -> None:
    tmp_path = _prepare_export_tmp_sync(export_path)
    try:
        _append_export_batch_sync(tmp_path, rows)
        _finalize_export_tmp_sync(tmp_path, export_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


class AuditLogService:
    @staticmethod
    def ensure_superuser(actor: User, detail: str = "权限不足，只有超级管理员可以管理审计日志") -> None:
        if not getattr(actor, "is_superuser", False):
            raise AuthorizationError(detail)

    @staticmethod
    async def _list_superuser_identities() -> tuple[list[int], list[str]]:
        if not getattr(Tortoise, "_inited", False):
            return [], []
        rows = await User.filter(is_superuser=True).values("id", "username")
        ids = sorted({int(row["id"]) for row in rows if row.get("id")})
        usernames = sorted({str(row["username"]) for row in rows if row.get("username")})
        return ids, usernames

    @classmethod
    async def build_actor_scope_q(cls, actor: User | None) -> Q | None:
        """Restrict non-superusers from viewing superuser or system-settings audit logs."""
        if actor is None or getattr(actor, "is_superuser", False):
            return None

        scope_q = ~Q(path=_RESTRICTED_AUDIT_PATH_PREFIX) & ~Q(path__startswith=f"{_RESTRICTED_AUDIT_PATH_PREFIX}/")
        su_ids, su_usernames = await cls._list_superuser_identities()
        if su_ids:
            scope_q &= ~Q(user_id__in=su_ids)
        if su_usernames:
            scope_q &= ~Q(username__in=su_usernames)
        return scope_q

    @classmethod
    async def _is_restricted_log_for_actor(cls, detail: dict[str, Any], actor: User | None) -> bool:
        if actor is None or getattr(actor, "is_superuser", False):
            return False
        path = str(detail.get("path") or "")
        if path == _RESTRICTED_AUDIT_PATH_PREFIX or path.startswith(f"{_RESTRICTED_AUDIT_PATH_PREFIX}/"):
            return True
        su_ids, su_usernames = await cls._list_superuser_identities()
        raw_uid = detail.get("user_id")
        if raw_uid is not None and int(raw_uid) in su_ids:
            return True
        username = str(detail.get("username") or "")
        if username and username in su_usernames:
            return True
        return False

    @staticmethod
    async def _attach_user_uuids(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not rows:
            return rows
        user_ids = [int(row["user_id"]) for row in rows if row.get("user_id") and int(row["user_id"]) > 0]
        uuid_map = await user_repository.list_uuid_map_by_ids(user_ids)
        for row in rows:
            raw_uid = row.get("user_id")
            row["user_uuid"] = uuid_map.get(int(raw_uid), "") if raw_uid and int(raw_uid) > 0 else ""
        return rows

    @staticmethod
    async def _resolve_uid_filters(
        *,
        user_uuid: str = "",
        keyword: str = "",
    ) -> tuple[list[int] | None, list[int] | None]:
        matched_user_ids: list[int] | None = None
        if user_uuid and user_uuid.strip():
            matched_user_ids = await user_repository.list_ids_by_uuid(user_uuid)

        keyword_user_ids: list[int] | None = None
        if keyword and keyword.strip():
            keyword_user_ids = await user_repository.list_ids_by_uuid(keyword)

        return matched_user_ids, keyword_user_ids

    async def list_audit_logs(
        self,
        *,
        page_size: int = 100,
        cursor: str | None = None,
        request_id: str = "",
        username: str = "",
        user_uuid: str = "",
        module: str = "",
        modules: str = "",
        method: str = "",
        path: str = "",
        summary: str = "",
        status: int | None = None,
        status_group: str = "",
        ip_address: str = "",
        operation_type: str = "",
        log_level: str = "",
        keyword: str = "",
        min_response_time: int | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        actor: User | None = None,
    ) -> dict[str, Any]:
        normalized_start = normalize_app_datetime(start_time)
        normalized_end = normalize_app_datetime(end_time)
        if normalized_start and normalized_end and normalized_start > normalized_end:
            raise InvalidParameterError("开始时间不能晚于结束时间")

        matched_user_ids, keyword_user_ids = await self._resolve_uid_filters(
            user_uuid=user_uuid,
            keyword=keyword,
        )
        base_q = audit_log_repository.build_query_filter(
            request_id=request_id,
            username=username,
            user_ids=matched_user_ids,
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
            keyword_user_ids=keyword_user_ids,
            min_response_time=min_response_time,
            start_time=normalized_start,
            end_time=normalized_end,
        )
        scope_q = await self.build_actor_scope_q(actor)
        if scope_q is not None:
            base_q &= scope_q

        result = await audit_log_repository.list_logs(
            page_size=page_size,
            cursor=cursor,
            base_q=base_q,
            scope_q=scope_q,
        )
        await self._attach_user_uuids(result["data"])
        return result

    async def get_audit_log_detail(self, log_id: int, *, actor: User | None = None) -> dict[str, Any]:
        detail = await audit_log_repository.get_detail(log_id)
        if await self._is_restricted_log_for_actor(detail, actor):
            raise AuthorizationError("权限不足，无法查看超级管理员或系统设置审计日志")
        scope_q = await self.build_actor_scope_q(actor)
        await self._attach_user_uuids([detail])
        recent_actor_logs = await audit_log_repository.list_actor_timeline(
            current_log_id=int(detail["id"]),
            user_id=int(detail.get("user_id") or 0),
            username=str(detail.get("username") or ""),
            ip_address=str(detail.get("ip_address") or ""),
            scope_q=scope_q,
        )
        client_info = parse_user_agent(str(detail.get("user_agent") or ""))
        diagnosis = diagnose_status(
            int(detail.get("status") or 0),
            detail.get("response_code"),
            str(detail.get("error_msg") or ""),
        )
        payload_meta = {
            "query_param_count": len(detail["query_params"]) if isinstance(detail.get("query_params"), dict) else 0,
            "request_header_count": (
                len(detail["request_headers"]) if isinstance(detail.get("request_headers"), dict) else 0
            ),
            "response_header_count": (
                len(detail["response_headers"]) if isinstance(detail.get("response_headers"), dict) else 0
            ),
            "request_body_bytes": _estimate_json_bytes(detail.get("request_body")),
            "response_body_bytes": _estimate_json_bytes(detail.get("response_body")),
        }

        return {
            **detail,
            "client_info": client_info,
            "diagnosis": diagnosis,
            "payload_meta": payload_meta,
            "recent_actor_logs": recent_actor_logs,
        }

    async def delete_audit_log(self, log_id: int, *, actor: User) -> None:
        self.ensure_superuser(actor, "权限不足，只有超级管理员可以删除日志")
        await audit_log_repository.soft_delete(log_id)

    async def batch_delete_audit_logs(self, log_ids: list[int], *, actor: User) -> int:
        self.ensure_superuser(actor, "权限不足，只有超级管理员可以删除日志")
        if not log_ids:
            raise InvalidParameterError("请提供要删除的日志ID")
        return await audit_log_repository.batch_soft_delete(log_ids)

    async def clear_audit_logs(self, *, days: int | None, actor: User) -> int:
        self.ensure_superuser(actor, "权限不足，只有超级管理员可以清空日志")
        return await audit_log_repository.clear_logs(days)

    async def export_audit_logs(
        self,
        payload: AuditLogExportRequest,
        *,
        actor: User | None = None,
    ) -> dict[str, Any]:
        normalized_start = normalize_app_datetime(payload.start_time)
        normalized_end = normalize_app_datetime(payload.end_time)
        if normalized_start and normalized_end and normalized_start > normalized_end:
            raise InvalidParameterError("开始时间不能晚于结束时间")

        matched_user_ids, keyword_user_ids = await self._resolve_uid_filters(
            user_uuid=payload.user_uuid,
            keyword=payload.keyword,
        )
        base_q = audit_log_repository.build_query_filter(
            request_id=payload.request_id,
            username=payload.username,
            user_ids=matched_user_ids,
            module=payload.module,
            modules=payload.modules,
            method=payload.method,
            path=payload.path,
            summary=payload.summary,
            status=payload.status,
            status_group=payload.status_group,
            ip_address=payload.ip_address,
            operation_type=payload.operation_type,
            log_level=payload.log_level,
            keyword=payload.keyword,
            keyword_user_ids=keyword_user_ids,
            min_response_time=payload.min_response_time,
            start_time=normalized_start,
            end_time=normalized_end,
        )
        scope_q = await self.build_actor_scope_q(actor)
        if scope_q is not None:
            base_q &= scope_q

        owner_id = int(getattr(actor, "id", 0) or 0)
        timestamp = app_now().strftime("%Y%m%d%H%M%S")
        random_hex = secrets.token_hex(8)
        if owner_id > 0:
            export_file = f"auditlog_export_u{owner_id}_{timestamp}_{random_hex}.csv"
        else:
            export_file = f"auditlog_export_{timestamp}_{random_hex}.csv"
        export_path = AUDIT_EXPORT_DIR / export_file

        written_count = 0
        truncated = False
        tmp_path: Path | None = None
        try:
            tmp_path = await asyncio.to_thread(_prepare_export_tmp_sync, export_path)
            async for batch in audit_log_repository.iter_export_batches(
                base_q,
                limit=AUDIT_EXPORT_MAX_ROWS,
                batch_size=AUDIT_EXPORT_BATCH_SIZE,
            ):
                remaining = AUDIT_EXPORT_MAX_ROWS - written_count
                if remaining <= 0:
                    truncated = True
                    break
                if len(batch) > remaining:
                    batch = batch[:remaining]
                    truncated = True
                await self._attach_user_uuids(batch)
                await asyncio.to_thread(_append_export_batch_sync, tmp_path, batch)
                written_count += len(batch)
            await asyncio.to_thread(_finalize_export_tmp_sync, tmp_path, export_path)
        except Exception as exc:
            logger.exception(f"Failed to export audit logs to CSV: {exc}")
            raise
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        return {
            "filename": export_file,
            "count": written_count,
            "truncated": truncated,
            "ready": True,
        }

    def resolve_export_file_path(self, filename: str, *, actor: User | None = None) -> Path:
        if (
            not filename
            or ".." in filename
            or "/" in filename
            or "\\" in filename
            or not SAFE_EXPORT_FILENAME_PATTERN.fullmatch(filename)
        ):
            raise InvalidParameterError("无效的文件名")

        if actor is not None and not getattr(actor, "is_superuser", False):
            match = OWNED_EXPORT_FILENAME_PATTERN.fullmatch(filename)
            actor_id = int(getattr(actor, "id", 0) or 0)
            if not match or int(match.group(1)) != actor_id:
                raise AuthorizationError("无权下载其他用户的审计导出文件")

        export_root = AUDIT_EXPORT_DIR.resolve()
        candidate = AUDIT_EXPORT_DIR / filename
        if candidate.is_symlink():
            raise InvalidParameterError("无效的文件名")
        file_path = candidate.resolve()
        if export_root not in file_path.parents:
            raise InvalidParameterError("无效的文件名")
        if not file_path.is_file():
            raise RecordNotFoundError("文件不存在或已被删除")
        return file_path

    async def get_audit_log_statistics(self, days: int = 7, *, actor: User | None = None) -> dict[str, Any]:
        scope_q = await self.build_actor_scope_q(actor)
        return await audit_log_repository.get_statistics(days, scope_q=scope_q)


audit_log_service = AuditLogService()
