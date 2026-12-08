from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel
from tortoise.exceptions import IntegrityError

from app.models.system_setting import SystemSetting
from app.repositories.base import BaseRepository


class SystemSettingRepository(BaseRepository[SystemSetting, BaseModel, BaseModel]):
    def __init__(self) -> None:
        super().__init__(model=SystemSetting)

    async def get_by_key(self, key: str) -> SystemSetting | None:
        return await self.model.get_or_none(key=key)

    async def get_value(self, key: str, default: dict | None = None) -> dict | None:
        setting = await self.get_by_key(key)
        if setting is None:
            return default
        return setting.value

    async def get_latest_updated_at(self) -> datetime | None:
        row = await self.model.all().order_by("-updated_at").limit(1).values_list("updated_at", flat=True)
        return row[0] if row else None

    async def set_value(self, *, key: str, value: dict, description: str | None = None) -> SystemSetting:
        setting = await self.get_by_key(key)
        if setting is None:
            try:
                return await self.model.create(key=key, value=value, description=description)
            except IntegrityError:
                setting = await self.get_by_key(key)
                if setting is None:
                    raise

        setting.value = value
        if description is not None:
            setting.description = description
        await setting.save(update_fields=["value", "description", "updated_at"])
        return setting


system_setting_repository = SystemSettingRepository()
