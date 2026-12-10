from __future__ import annotations

import asyncio
import base64
import json
from collections import Counter
from collections.abc import AsyncIterator
from datetime import datetime, time, timedelta
from typing import Any

from tortoise.expressions import Q
from tortoise.functions import Avg, Count

from app.core.exceptions import InvalidParameterError, RecordNotFoundError
from app.models.admin import AuditLog
from app.utils.datetime_utils import app_now, app_today, normalize_app_datetime

AUDIT_LOG_LIST_FIELDS = (
    "id",
    "request_id",
    "user_id",
    "username",
    "module",
    "summary",
    "method",
    "path",
    "route_path",
    "status",
    "response_code",
    "response_time",
    "error_msg",
    "ip_address",
    "operation_type",
    "log_level",
    "created_at",
)

AUDIT_LOG_DETAIL_FIELDS = AUDIT_LOG_LIST_FIELDS + (
    "query_params",
    "request_body",
    "request_headers",
    "response_body",
    "response_headers",
    "user_agent",
    "updated_at",
)

AUDIT_LOG_EXPORT_FIELDS = AUDIT_LOG_LIST_FIELDS + ("updated_at",)

SLOW_REQUEST_THRESHOLD_MS = 500


def encode_audit_cursor(created_at: Any, log_id: int) -> str:
    if isinstance(created_at, datetime):
        normalized_dt = normalize_app_datetime(created_at)
        created_at_value = normalized_dt.isoformat() if normalized_dt else ""
    else:
        created_at_value = str(created_at)
    payload = json.dumps({"created_at": created_at_value, "id": int(log_id)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("utf-8")


def decode_audit_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        payload = base64.urlsafe_b64decode(cursor.encode("utf-8")).decode("utf-8")
        parsed = json.loads(payload)
        dt = normalize_app_datetime(datetime.fromisoformat(parsed["created_at"]))
        if dt is None:
            raise ValueError("missing created_at")
        return dt, int(parsed["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise InvalidParameterError("无效的分页游标") from None


class AuditLogRepository:
    def __init__(self) -> None:
        self.model = AuditLog

    @staticmethod
    def build_query_filter(
        *,
        request_id: str = "",
        username: str = "",
        user_ids: list[int] | None = None,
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
        keyword_user_ids: list[int] | None = None,
        min_response_time: int | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> Q:
        q = Q(is_deleted=False)

        if keyword and keyword.strip():
            kw = keyword.strip()
            kw_q = (
                Q(path__icontains=kw)
                | Q(summary__icontains=kw)
                | Q(username__icontains=kw)
                | Q(module__icontains=kw)
                | Q(ip_address__icontains=kw)
                | Q(request_id__icontains=kw)
                | Q(error_msg__icontains=kw)
            )
            if keyword_user_ids:
                kw_q |= Q(user_id__in=keyword_user_ids)
            q &= kw_q
        if request_id and request_id.strip():
            q &= Q(request_id__icontains=request_id.strip())
        if username and username.strip():
            q &= Q(username__icontains=username.strip())
        if user_ids is not None:
            # Avoid passing an empty list to `user_id__in=[]`, which generates invalid SQL `IN ()`.
            q &= Q(user_id__in=user_ids) if user_ids else Q(user_id=-1)
        if modules and modules.strip():
            module_values = [item.strip() for item in modules.split(",") if item.strip()]
            normalized_values: list[str] = []
            include_empty = False
            for val in module_values:
                if val == "基础模块":
                    include_empty = True
                    normalized_values.append(val)
                else:
                    normalized_values.append(val)
            if include_empty:
                q &= Q(module__in=[*normalized_values, ""])
            elif normalized_values:
                q &= Q(module__in=normalized_values)
        elif module and module.strip():
            q &= Q(module__icontains=module.strip())

        if method and method.strip() and method.strip().lower() != "all":
            q &= Q(method=method.strip().upper())
        if path and path.strip():
            q &= Q(path__icontains=path.strip())
        if summary and summary.strip():
            q &= Q(summary__icontains=summary.strip())
        if ip_address and ip_address.strip():
            q &= Q(ip_address__icontains=ip_address.strip())
        if operation_type and operation_type.strip() and operation_type.strip().lower() != "all":
            q &= Q(operation_type__icontains=operation_type.strip())
        if log_level and log_level.strip() and log_level.strip().lower() != "all":
            q &= Q(log_level=log_level.strip().lower())

        if status is not None:
            q &= Q(status=status)
        elif status_group and status_group.strip() and status_group.strip().lower() != "all":
            normalized_group = status_group.strip().lower()
            if normalized_group == "2xx":
                q &= Q(status__gte=200, status__lt=300)
            elif normalized_group == "3xx":
                q &= Q(status__gte=300, status__lt=400)
            elif normalized_group == "4xx":
                q &= Q(status__gte=400, status__lt=500)
            elif normalized_group == "5xx":
                q &= Q(status__gte=500)
            elif normalized_group in {"abnormal", "failed", "error"}:
                q &= Q(status__gte=400)

        if min_response_time is not None and min_response_time > 0:
            q &= Q(response_time__gte=min_response_time)

        start_dt = normalize_app_datetime(start_time)
        end_dt = normalize_app_datetime(end_time)
        if start_dt and end_dt:
            q &= Q(created_at__range=[start_dt, end_dt])
        elif start_dt:
            q &= Q(created_at__gte=start_dt)
        elif end_dt:
            q &= Q(created_at__lte=end_dt)

        return q

    async def list_available_modules(self, *, scope_q: Q | None = None) -> list[dict[str, Any]]:
        query_filter = Q(is_deleted=False)
        if scope_q is not None:
            query_filter &= scope_q
        rows = (
            await self.model.filter(query_filter)
            .annotate(count=Count("id"))
            .group_by("module")
            .values("module", "count")
        )
        counter: Counter[str] = Counter()
        for row in rows:
            label = (row.get("module") or "").strip() or "基础模块"
            counter[label] += int(row.get("count") or 0)
        return [
            {"label": name, "value": name, "count": count}
            for name, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))
        ]

    async def _compute_filter_summary(self, base_q: Q, total: int) -> dict[str, int | float]:
        if total <= 0:
            return {
                "total": 0,
                "success_count": 0,
                "client_error_count": 0,
                "server_error_count": 0,
                "abnormal_count": 0,
                "slow_count": 0,
                "avg_response_time": 0,
            }

        client_error_count, server_error_count, slow_count, avg_rows = await asyncio.gather(
            self.model.filter(base_q & Q(status__gte=400, status__lt=500)).count(),
            self.model.filter(base_q & Q(status__gte=500)).count(),
            self.model.filter(base_q & Q(response_time__gte=SLOW_REQUEST_THRESHOLD_MS)).count(),
            self.model.filter(base_q).annotate(avg_rt=Avg("response_time")).values("avg_rt"),
        )
        abnormal_count = client_error_count + server_error_count
        success_count = max(0, total - abnormal_count)
        raw_avg = avg_rows[0].get("avg_rt") if avg_rows else 0
        avg_response_time = round(float(raw_avg or 0), 1)

        return {
            "total": total,
            "success_count": success_count,
            "client_error_count": client_error_count,
            "server_error_count": server_error_count,
            "abnormal_count": abnormal_count,
            "slow_count": slow_count,
            "avg_response_time": avg_response_time,
        }

    async def list_logs(
        self,
        *,
        page_size: int,
        cursor: str | None,
        base_q: Q,
        scope_q: Q | None = None,
    ) -> dict[str, Any]:
        paged_q = base_q
        if cursor:
            cursor_created_at, cursor_id = decode_audit_cursor(cursor)
            paged_q = base_q & (
                Q(created_at__lt=cursor_created_at) | (Q(created_at=cursor_created_at) & Q(id__lt=cursor_id))
            )

        total, rows, available_modules = await asyncio.gather(
            self.model.filter(base_q).count(),
            self.model.filter(paged_q)
            .order_by("-created_at", "-id")
            .limit(page_size + 1)
            .values(*AUDIT_LOG_LIST_FIELDS),
            self.list_available_modules(scope_q=scope_q),
        )

        has_more = len(rows) > page_size
        data = rows[:page_size]
        next_cursor = encode_audit_cursor(data[-1]["created_at"], data[-1]["id"]) if has_more and data else None
        summary = await self._compute_filter_summary(base_q, total)

        return {
            "data": data,
            "total": total,
            "page_size": page_size,
            "has_more": has_more,
            "next_cursor": next_cursor,
            "summary": summary,
            "available_modules": available_modules,
        }

    async def get_detail(self, log_id: int) -> dict[str, Any]:
        detail_rows = await self.model.filter(id=log_id, is_deleted=False).limit(1).values(*AUDIT_LOG_DETAIL_FIELDS)
        if not detail_rows:
            raise RecordNotFoundError("日志不存在")
        return detail_rows[0]

    async def list_actor_timeline(
        self,
        *,
        current_log_id: int,
        user_id: int,
        username: str,
        ip_address: str,
        limit: int = 8,
        scope_q: Q | None = None,
    ) -> list[dict[str, Any]]:
        actor_q = Q(is_deleted=False)
        if user_id and user_id > 0:
            actor_q &= Q(user_id=user_id)
        elif username:
            actor_q &= Q(username=username)
        elif ip_address:
            actor_q &= Q(ip_address=ip_address)
        else:
            return []
        if scope_q is not None:
            actor_q &= scope_q

        rows = (
            await self.model.filter(actor_q)
            .order_by("-created_at", "-id")
            .limit(limit)
            .values(
                "id",
                "request_id",
                "method",
                "path",
                "module",
                "summary",
                "operation_type",
                "status",
                "response_time",
                "error_msg",
                "created_at",
            )
        )
        for row in rows:
            row["is_current"] = row["id"] == current_log_id
        return rows

    async def soft_delete(self, log_id: int) -> None:
        updated = await self.model.filter(id=log_id, is_deleted=False).update(is_deleted=True)
        if not updated:
            raise RecordNotFoundError("日志不存在")

    async def batch_soft_delete(self, log_ids: list[int]) -> int:
        unique_ids = sorted({int(item) for item in log_ids if item is not None})
        if not unique_ids:
            raise InvalidParameterError("请提供要删除的日志ID")
        return await self.model.filter(id__in=unique_ids, is_deleted=False).update(is_deleted=True)

    async def clear_logs(self, days: int | None = None) -> int:
        q = Q(is_deleted=False)
        if days is not None:
            if days < 1:
                raise InvalidParameterError("清理天数必须大于或等于 1")
            cutoff = app_now() - timedelta(days=days)
            q &= Q(created_at__lt=cutoff)
        return await self.model.filter(q).update(is_deleted=True)

    async def list_for_export(self, base_q: Q, *, limit: int = 50000) -> list[dict[str, Any]]:
        return (
            await self.model.filter(base_q)
            .order_by("-created_at", "-id")
            .limit(limit + 1)
            .values(*AUDIT_LOG_EXPORT_FIELDS)
        )

    async def iter_export_batches(
        self,
        base_q: Q,
        *,
        limit: int = 50000,
        batch_size: int = 2000,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Stream export rows in keyset-paginated batches to avoid holding 50k rows in memory at once."""
        fetched = 0
        target_total = max(1, int(limit)) + 1
        effective_batch = max(1, min(int(batch_size), target_total))
        last_created_at: datetime | None = None
        last_id: int | None = None

        while fetched < target_total:
            chunk_limit = min(effective_batch, target_total - fetched)
            paged_q = base_q
            if last_created_at is not None and last_id is not None:
                paged_q = base_q & (
                    Q(created_at__lt=last_created_at)
                    | (Q(created_at=last_created_at) & Q(id__lt=last_id))
                )
            rows = list(
                await self.model.filter(paged_q)
                .order_by("-created_at", "-id")
                .limit(chunk_limit)
                .values(*AUDIT_LOG_EXPORT_FIELDS)
            )
            if not rows:
                break
            yield rows
            fetched += len(rows)
            if len(rows) < chunk_limit:
                break
            last_created_at = normalize_app_datetime(rows[-1]["created_at"])
            last_id = int(rows[-1]["id"])

    async def get_statistics(self, days: int = 7, *, scope_q: Q | None = None) -> dict[str, Any]:
        bounded_days = max(1, min(days, 30))
        today = app_today()
        today_start = datetime.combine(today, time.min)
        window_start = today_start - timedelta(days=bounded_days - 1)
        window_end = today_start + timedelta(days=1)

        daily_counts = {
            (today - timedelta(days=bounded_days - 1 - i)).strftime("%Y-%m-%d"): 0 for i in range(bounded_days)
        }

        stats_q = Q(
            created_at__gte=window_start,
            created_at__lt=window_end,
            is_deleted=False,
        )
        if scope_q is not None:
            stats_q &= scope_q

        rows = await self.model.filter(stats_q).values("created_at", "module", "operation_type", "status", "response_time")

        module_counter: Counter[str] = Counter()
        operation_counter: Counter[str] = Counter()
        abnormal_count = 0
        slow_count = 0
        total_rt = 0
        for row in rows:
            ts = row.get("created_at")
            if ts:
                date_key = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
                if date_key in daily_counts:
                    daily_counts[date_key] += 1
            module_counter[row.get("module") or "基础模块"] += 1
            operation_counter[row.get("operation_type") or "其他"] += 1
            if (row.get("status") or 0) >= 400:
                abnormal_count += 1
            rt = int(row.get("response_time") or 0)
            if rt >= SLOW_REQUEST_THRESHOLD_MS:
                slow_count += 1
            total_rt += rt

        avg_rt = round(total_rt / len(rows), 1) if rows else 0

        return {
            **daily_counts,
            "daily_counts": daily_counts,
            "summary": {
                "days": bounded_days,
                "total": len(rows),
                "abnormal_count": abnormal_count,
                "slow_count": slow_count,
                "avg_response_time": avg_rt,
                "top_modules": [{"module": name, "count": count} for name, count in module_counter.most_common(10)],
                "top_operations": [
                    {"operation_type": name, "count": count} for name, count in operation_counter.most_common(10)
                ],
            },
        }


audit_log_repository = AuditLogRepository()
