from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

PlatformRole = Literal['head', 'marketplace_manager', 'designer', 'admin', 'viewer']
Section = Literal['home', 'tasks', 'products', 'sales', 'supply', 'finance', 'settings', 'new-products', 'team', 'autopilot']


class Prefs(BaseModel):
    model_config = ConfigDict(extra='forbid')
    theme: Literal['system', 'light', 'dark'] = 'system'
    density: Literal['comfortable', 'compact'] = 'comfortable'
    pinned_sections: list[Section] = Field(default_factory=list, max_length=10)


class Me(BaseModel):
    id: str
    tenant_id: str
    name: str | None
    roles: list[str]
    permissions: list[str]
    sections: list[Section]
    domain_roles: dict[str, list[str]]
    available_roles: dict[str, str]
    prefs: Prefs


class User(BaseModel):
    id: str
    subject: str
    name: str
    login: str
    roles: list[str]
    active: bool
    password_set: bool
    version: int


class Users(BaseModel):
    items: list[User]


class CreateUser(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    login: str = Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9._-]{2,79}$')
    roles: list[PlatformRole] = Field(min_length=1, max_length=5)


class UpdateUser(BaseModel):
    model_config = ConfigDict(extra='forbid')
    roles: list[PlatformRole] = Field(min_length=1, max_length=5)
    active: bool = Field(strict=True)
    version: int = Field(ge=1, strict=True)


class ResetPassword(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, strict=True)


class Invitation(BaseModel):
    user: User
    setup_path: str
    expires_at: datetime


class Ok(BaseModel):
    ok: Literal[True] = True


class SyncHealth(BaseModel):
    provider: str
    last_success_at: datetime | None
    reason: str | None


class AIHealth(BaseModel):
    state: Literal['no_data', 'running', 'queued', 'idle', 'lease_expired']
    queued: int
    running: int
    last_activity_at: datetime | None
    reason: str | None


class Health(BaseModel):
    status: Literal['ok'] = 'ok'
    version: str
    marketplaces: list[SyncHealth]
    ai: AIHealth
