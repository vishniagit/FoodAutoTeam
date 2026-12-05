"""AI settings contract: response models and the admin gate.

Kept free of service imports so routers can declare them at import time:
importing apps.api.domains.ai_jobs first used to close a cycle through
services.ai_jobs -> card_images -> platform_editor -> domains.platform_v3.
"""
from datetime import datetime
from decimal import Decimal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from ..security import effective_roles, require


class GlobalSettings(BaseModel):
    enabled: bool = True
    version: int = 0
    changed_by: str | None = None
    changed_at: datetime | None = None
    saved_task_codes: list[str] = Field(default_factory=list)


class TaskState(BaseModel):
    code: str
    label: str
    enabled: bool
    version: int
    can_request: bool
    changed_by: str | None
    changed_at: datetime | None
    monthly_budget: Decimal | None
    monthly_spent: Decimal
    managed_separately: bool


class TaskSettingsStatus(BaseModel):
    provider: str
    provider_ready: bool
    daily_limit: int
    used_today: int
    configurable: bool
    tasks: list[TaskState]
    active_task_count: int
    global_settings: GlobalSettings = Field(serialization_alias='global')


class TaskSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = Field(strict=True)
    version: int = Field(ge=0, strict=True)


def owner(user=Depends(require('team.write'))):
    if 'admin' not in effective_roles(user):
        raise HTTPException(403, 'Настройки ИИ доступны администратору')
    return user
