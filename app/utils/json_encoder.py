#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
JSON encoder utility module backed by Rust-native `orjson`.
Provides high-performance serialization for API responses and caches.
"""

from datetime import date, datetime, time
import decimal
import json
from typing import Any

import orjson

from app.settings.config import settings

_BASE_ORJSON_OPTIONS = orjson.OPT_PASSTHROUGH_DATETIME | orjson.OPT_NON_STR_KEYS


def _orjson_default(obj: Any) -> Any:
    """Serialize domain types consistently with the legacy ModelJSONEncoder contract."""
    from app.models.base import BaseModel

    if isinstance(obj, BaseModel):
        raise TypeError(f"对象 {obj} 不支持直接JSON序列化，请使用 await obj.to_json() 方法")
    if isinstance(obj, datetime):
        return obj.strftime(settings.DATETIME_FORMAT)
    if isinstance(obj, (date, time)):
        return obj.isoformat()
    if isinstance(obj, decimal.Decimal):
        return str(obj)
    return str(obj)


class ModelJSONEncoder(json.JSONEncoder):
    """Legacy stdlib JSONEncoder retained for callers that explicitly pass `cls=ModelJSONEncoder`."""

    def default(self, obj: Any) -> Any:
        return _orjson_default(obj)


def safe_json_dumps_bytes(obj: Any, *, indent: bool = False, sort_keys: bool = False) -> bytes:
    """Serialize an object directly to UTF-8 JSON bytes using orjson."""
    option = _BASE_ORJSON_OPTIONS
    if indent:
        option |= orjson.OPT_INDENT_2
    if sort_keys:
        option |= orjson.OPT_SORT_KEYS
    return orjson.dumps(obj, option=option, default=_orjson_default)


def safe_json_dumps(obj: Any, **kwargs) -> str:
    """Safely serialize an object to a UTF-8 JSON string using orjson."""
    return safe_json_dumps_bytes(
        obj,
        indent=bool(kwargs.get("indent")),
        sort_keys=bool(kwargs.get("sort_keys")),
    ).decode("utf-8")


def safe_json_loads(s: str | bytes, **kwargs) -> Any:
    """Safely deserialize a JSON string or bytes payload using orjson."""
    return orjson.loads(s)
