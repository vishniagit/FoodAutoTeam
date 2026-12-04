from datetime import datetime
from typing import Literal, get_args
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, field_validator
from ...services.attention_freshness import StaleSource
from .product_schemas import ProductPrefs
from .sales_schemas import SalesPrefs
from .feedback_schemas import FeedbackPrefs
from .experience_schemas import Layouts, HelpProgress, ObjectPaths, PinnedBlocks, PinnedBlock
from .table_schemas import TableSettings

PlatformRole = Literal['head', 'marketplace_manager', 'designer', 'admin', 'viewer']
Section = Literal['home', 'tasks', 'products', 'sales', 'feedback', 'supply', 'finance', 'settings', 'new-products', 'team', 'autopilot']


class ObjectTab(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['product', 'task', 'table', 'report', 'knowledge']
    id: str = Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9_:-]+$')
    title: str = Field(min_length=1, max_length=200)


class TaskPreferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    view: Literal['list', 'kanban', 'calendar'] = 'list'
    scope: Literal['mine', 'team'] = 'team'
    overdue: bool = False
    assignee_id: str = Field('', max_length=100)
    source: str = Field('', max_length=60)
    status: Literal['active', 'all', 'open', 'in_progress', 'waiting', 'done', 'cancelled'] = 'active'


class Prefs(BaseModel):
    # Independent UI packages share this document. Preserve JSON preferences
    # from newer sections while still validating every field owned here.
    model_config = ConfigDict(extra='allow')
    __pydantic_extra__: dict[str, JsonValue] = Field(init=False)
    theme: Literal['system', 'light', 'dark'] = 'system'
    density: Literal['compact', 'comfort', 'spacious'] = 'comfort'
    accent: Literal['green', 'blue', 'indigo', 'violet', 'pink', 'orange', 'teal', 'graphite'] = 'green'
    direction: Literal['a', 'b'] = 'a'
    collapsed: bool = False
    open_tabs: list[ObjectTab] = Field(default_factory=list, max_length=20)
    pinned_sections: list[Section] = Field(default_factory=list, max_length=10)
    tasks: TaskPreferences = Field(default_factory=TaskPreferences)
    products: ProductPrefs = Field(default_factory=ProductPrefs)
    sales: SalesPrefs = Field(default_factory=SalesPrefs)
    feedback: FeedbackPrefs = Field(default_factory=FeedbackPrefs)
    reduced_motion: bool = False
    screen_layouts: Layouts = Field(default_factory=dict)
    pinned_blocks: PinnedBlocks = Field(default_factory=list)
    help_progress: HelpProgress = Field(default_factory=dict)
    object_paths: ObjectPaths = Field(default_factory=dict)
    tables: TableSettings = Field(default_factory=dict)

    @field_validator('density', mode='before')
    @classmethod
    def legacy_density(cls, value):
        return 'comfort' if value == 'comfortable' else value


class SearchItem(BaseModel):
    kind: Literal['product', 'task', 'table', 'report', 'knowledge', 'supplier', 'purchase_order']
    id: str
    title: str
    subtitle: str | None = None


class SearchResults(BaseModel):
    items: list[SearchItem]


class Me(BaseModel):
    id: str
    tenant_id: str
    name: str | None
    roles: list[str]
    effective_roles: list[str] = Field(default_factory=list)
    permissions: list[str]
    can_read_chats: bool = False
    live_writes: bool = False
    sections: list[Section]
    domain_roles: dict[str, list[str]]
    available_roles: dict[str, str]
    prefs: Prefs
    display_settings: dict[str, str] = Field(default_factory=dict)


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
    roles: list[str] = Field(min_length=1, max_length=5)


class UpdateUser(BaseModel):
    model_config = ConfigDict(extra='forbid')
    roles: list[str] = Field(min_length=1, max_length=5)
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
    # V25: enabled streams whose last run failed, in plain words («заказов», «остатков»).
    failing: list[str] = Field(default_factory=list)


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
    stale_sources: list[StaleSource] = Field(default_factory=list)


def readable_prefs(stored):
    """Stored prefs for /v3/me. Writes stay strict (422); on read, tabs and pinned
    sections saved by a newer or rolled-back release are dropped instead of failing."""
    if not isinstance(stored, dict): return {}
    value = dict(stored)
    tabs = []
    for item in value.get('open_tabs') or [] if isinstance(value.get('open_tabs'), list) else []:
        try: tabs.append(ObjectTab.model_validate(item).model_dump())
        except ValidationError: continue
    value['open_tabs'] = tabs[:20]
    allowed = set(get_args(Section))
    pinned = value.get('pinned_sections')
    value['pinned_sections'] = [item for item in pinned if item in allowed][:10] if isinstance(pinned, list) else []
    # A malformed/retired widget must not prevent login or discard other pins.
    pins, seen = [], set()
    for item in value.get('pinned_blocks', []) if isinstance(value.get('pinned_blocks'), list) else []:
        try:
            pin = PinnedBlock.model_validate(item)
        except ValidationError:
            continue
        identity = (pin.block_id, pin.route, pin.tab)
        if identity not in seen:
            pins.append(pin.model_dump(mode='json'))
            seen.add(identity)
    value['pinned_blocks'] = pins[:12]
    for key in ('reduced_motion', 'screen_layouts', 'help_progress', 'object_paths', 'tables'):
        if key in value:
            try: value[key] = Prefs.model_validate({key: value[key]}).model_dump(mode='json')[key]
            except ValidationError: value.pop(key)
    return value
