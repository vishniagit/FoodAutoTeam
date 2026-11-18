from datetime import datetime
from pydantic import BaseModel, JsonValue


class RolePerson(BaseModel):
    id: str
    name: str
    active: bool


class RoleDetail(BaseModel):
    code: str
    label: str
    base_role: str
    base_label: str
    builtin: bool
    grants: list[str]
    denies: list[str]
    permissions: list[str]
    base_permissions: list[str]
    archived: bool
    changed: bool
    version: int
    people_count: int
    people: list[RolePerson]


class RoleArea(BaseModel):
    key: str
    label: str
    read: str | None
    write: str | None


class PermissionLabel(BaseModel):
    code: str
    label: str


class RoleCatalog(BaseModel):
    roles: list[RoleDetail]
    areas: list[RoleArea]
    extra_permissions: list[PermissionLabel]
    can_write: bool
    organization_version: int


class PersonDiff(RolePerson):
    added: list[str]
    removed: list[str]
    opened_sections: list[str]
    closed_sections: list[str]


class RolePreview(BaseModel):
    preview_hash: str
    people: list[PersonDiff]
    added: list[str]
    removed: list[str]


class RoleHistoryEntry(BaseModel):
    id: str
    actor: str
    actor_name: str
    at: datetime
    code: str
    label: str
    operation: str
    before: dict[str, JsonValue] | None
    after: dict[str, JsonValue]
    added: list[str]
    removed: list[str]


class RoleHistory(BaseModel):
    items: list[RoleHistoryEntry]
