from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime, time, timedelta

from tortoise.expressions import Q

from app.models.admin import Api, AuditLog, Role, User
from app.repositories import api_repository, role_repository
from app.repositories.audit_log_repository import audit_log_repository
from app.services.audit_log_service import audit_log_service
from app.settings import settings
from app.utils.datetime_utils import app_today


STATUS_DISTRIBUTION_LABELS = {
    "2xx": "2xx 成功",
    "3xx": "3xx 重定向",
    "4xx": "4xx 请求异常",
    "5xx": "5xx 服务异常",
    "other": "其他状态",
}


def _calculate_share(count: int, total: int) -> int:
    if total <= 0:
        return 0
    return round((count / total) * 100)


def _resolve_status_bucket(status: int | None) -> str:
    try:
        status_code = int(status)
    except (TypeError, ValueError):
        return "other"

    if 200 <= status_code < 300:
        return "2xx"
    if 300 <= status_code < 400:
        return "3xx"
    if 400 <= status_code < 500:
        return "4xx"
    if 500 <= status_code < 600:
        return "5xx"
    return "other"


def _build_module_activity(rows: list[dict], limit: int = 5) -> list[dict]:
    total = len(rows)
    module_counter = Counter((row.get("module") or "基础模块") for row in rows)

    return [
        {
            "key": label,
            "label": label,
            "count": count,
            "share": _calculate_share(count, total),
        }
        for label, count in module_counter.most_common(limit)
    ]


def _build_status_distribution(rows: list[dict]) -> list[dict]:
    total = len(rows)
    status_counter = Counter(_resolve_status_bucket(row.get("status")) for row in rows)
    distribution: list[dict] = []

    for key in ("2xx", "3xx", "4xx", "5xx", "other"):
        count = status_counter.get(key, 0)
        if count <= 0:
            continue

        distribution.append(
            {
                "key": key,
                "label": STATUS_DISTRIBUTION_LABELS[key],
                "count": count,
                "share": _calculate_share(count, total),
            }
        )

    return distribution


async def _can_view_global_overview(current_user: User | None) -> bool:
    if current_user is None or getattr(current_user, "is_superuser", False):
        return True
    bundle = await role_repository.list_permissions_for_user(current_user.id)
    api_ids = bundle.get("api_ids") or []
    if not api_ids:
        return False
    permission_keys = set(await api_repository.list_permission_keys_by_ids(api_ids))
    return "get/api/v1/auditlog/list" in permission_keys


async def get_platform_overview(current_user: User | None = None) -> dict:
    today = app_today()
    today_start = datetime.combine(today, time.min)
    today_end = today_start + timedelta(days=1)
    trend_start = today_start - timedelta(days=6)

    has_global_access = await _can_view_global_overview(current_user)

    if not has_global_access and current_user is not None:
        user_id = current_user.id
        daily_counts = {(today - timedelta(days=6 - i)).strftime("%Y-%m-%d"): 0 for i in range(7)}
        today_audit_total, recent_logs, chart_rows = await asyncio.gather(
            AuditLog.filter(
                user_id=user_id, created_at__gte=today_start, created_at__lt=today_end, is_deleted=False
            ).count(),
            AuditLog.filter(user_id=user_id, is_deleted=False)
            .only(
                "id",
                "username",
                "module",
                "summary",
                "operation_type",
                "path",
                "method",
                "status",
                "log_level",
                "response_time",
                "created_at",
            )
            .order_by("-created_at")
            .limit(8),
            AuditLog.filter(
                user_id=user_id, created_at__gte=trend_start, created_at__lt=today_end, is_deleted=False
            ).values("created_at", "module", "status"),
        )

        for row in chart_rows:
            ts = row.get("created_at")
            if ts:
                date_key = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
                if date_key in daily_counts:
                    daily_counts[date_key] += 1

        recent_activities = [
            {
                "id": log.id,
                "username": log.username or current_user.username,
                "module": log.module or "基础模块",
                "action": log.summary or log.operation_type or f"{log.method} {log.path}",
                "path": log.path,
                "method": log.method,
                "status": log.status,
                "log_level": log.log_level,
                "response_time": log.response_time,
                "created_at": log.created_at.strftime(settings.DATETIME_FORMAT) if log.created_at else None,
            }
            for log in recent_logs
        ]

        return {
            "scope": "self",
            "summary": {
                "user_total": 1,
                "active_user_total": 1 if current_user.is_active else 0,
                "role_total": 0,
                "api_total": 0,
                "today_audit_total": today_audit_total,
            },
            "system": {
                "app_title": settings.APP_TITLE,
                "version": settings.VERSION,
            },
            "audit_trend": [{"date": date, "count": count} for date, count in daily_counts.items()],
            "charts": {
                "module_activity": _build_module_activity(chart_rows),
                "status_distribution": _build_status_distribution(chart_rows),
            },
            "recent_activities": recent_activities,
        }

    scope_q = await audit_log_service.build_actor_scope_q(current_user)
    base_audit_q = Q(is_deleted=False)
    if scope_q is not None:
        base_audit_q &= scope_q

    async def _load_daily_trend() -> dict[str, int]:
        if scope_q is None:
            return await AuditLog.get_logs_statistics(days=7)
        stats = await audit_log_repository.get_statistics(days=7, scope_q=scope_q)
        return dict(stats.get("daily_counts") or {})

    (
        user_total,
        active_user_total,
        role_total,
        api_total,
        today_audit_total,
        recent_logs,
        audit_statistics,
        chart_rows,
    ) = await asyncio.gather(
        User.all().count(),
        User.filter(is_active=True).count(),
        Role.all().count(),
        Api.all().count(),
        AuditLog.filter(base_audit_q & Q(created_at__gte=today_start, created_at__lt=today_end)).count(),
        AuditLog.filter(base_audit_q)
        .only(
            "id",
            "username",
            "module",
            "summary",
            "operation_type",
            "path",
            "method",
            "status",
            "log_level",
            "response_time",
            "created_at",
        )
        .order_by("-created_at")
        .limit(8),
        _load_daily_trend(),
        AuditLog.filter(base_audit_q & Q(created_at__gte=trend_start, created_at__lt=today_end)).values(
            "module", "status"
        ),
    )

    recent_activities = []
    for log in recent_logs:
        created_at_value = log.created_at.strftime(settings.DATETIME_FORMAT) if log.created_at else None
        recent_activities.append(
            {
                "id": log.id,
                "username": log.username or "system",
                "module": log.module or "基础模块",
                "action": log.summary or log.operation_type or f"{log.method} {log.path}",
                "path": log.path,
                "method": log.method,
                "status": log.status,
                "log_level": log.log_level,
                "response_time": log.response_time,
                "created_at": created_at_value,
            }
        )

    audit_trend = [{"date": date, "count": count} for date, count in audit_statistics.items()]
    module_activity = _build_module_activity(chart_rows)
    status_distribution = _build_status_distribution(chart_rows)

    return {
        "scope": "global",
        "summary": {
            "user_total": user_total,
            "active_user_total": active_user_total,
            "role_total": role_total,
            "api_total": api_total,
            "today_audit_total": today_audit_total,
        },
        "system": {
            "app_title": settings.APP_TITLE,
            "version": settings.VERSION,
            "environment": settings.APP_ENV,
            "database": settings.DB_CONNECTION,
            "access_log_enabled": settings.LOG_ENABLE_ACCESS_LOG,
            "startup_side_effects_enabled": False,
            "migration_mode": "explicit",
            "seed_mode": "explicit",
            "api_catalog_mode": "explicit",
            "management_entry": "python -m app",
        },
        "audit_trend": audit_trend,
        "charts": {
            "module_activity": module_activity,
            "status_distribution": status_distribution,
        },
        "recent_activities": recent_activities,
    }
