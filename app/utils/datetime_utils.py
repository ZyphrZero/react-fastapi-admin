from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

APP_TIMEZONE_NAME = "Asia/Shanghai"
APP_TIMEZONE = ZoneInfo(APP_TIMEZONE_NAME)


def app_now() -> datetime:
    """Return the current naive wall-clock datetime in the application timezone (Asia/Shanghai)."""
    return datetime.now(APP_TIMEZONE).replace(tzinfo=None)


def app_today() -> date:
    """Return the current calendar date in the application timezone (Asia/Shanghai)."""
    return app_now().date()


def normalize_app_datetime(value: datetime | None) -> datetime | None:
    """Convert any aware datetime to naive Asia/Shanghai wall-clock time; leave naive values intact."""
    if value is None:
        return None
    if value.tzinfo is not None and value.utcoffset() is not None:
        return value.astimezone(APP_TIMEZONE).replace(tzinfo=None)
    return value
