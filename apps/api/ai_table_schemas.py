"""Public P8 contracts shared by HTTP handlers and services."""
from .services.attention_rules import AttentionSignal
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .security import ROLES

ColumnType = Literal['text', 'number', 'money', 'percent', 'date', 'select', 'multiselect', 'checkbox', 'link', 'lookup', 'formula', 'ai']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class ACL(Input):
    read: list[str] = Field(default_factory=list, max_length=20)
    write: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def roles_known(self):
        if (set(self.read) | set(self.write)) - ROLES.keys(): raise ValueError('Неизвестная роль')
        return self


class TableCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=4000)
    acl: ACL = Field(default_factory=ACL)


class TableEdit(TableCreate):
    version: int = Field(ge=1, strict=True)


class SourceCopy(Input):
    name: str = Field(min_length=1, max_length=200)
    # T24: true — a working table that refreshes from the source (all six sources); false — a one-off snapshot.
    refresh: bool = False


class SourceSettings(Input):
    """T24: how a refreshing table follows its source."""
    version: int = Field(ge=1, strict=True)
    schedule: Literal['manual', 'daily'] | None = None
    auto_run: bool | None = None
    since_days: int | None = Field(default=None, ge=1, le=367, strict=True)


class SyncOut(Input):
    added: int
    updated: int
    total: int
    synced_at: str
    change_id: str | None = None
    auto_jobs: int = 0
    gone: int = 0
    version: int


class TableTemplatePreview(Input):
    input: str
    result: str


class TableTemplateColumn(Input):
    title: str
    kind: str
    rule: str


class TableTemplateOut(Input):
    id: str
    title: str
    outcome: str
    source: str
    source_title: str
    columns: list[TableTemplateColumn]
    preview: list[TableTemplatePreview]
    needs_file: bool = False
    refresh: Literal['daily', 'manual', 'none'] = 'daily'


class TableTemplatesOut(Input):
    items: list[TableTemplateOut]




class Version(Input):
    version: int = Field(ge=1, strict=True)


class ColumnCreate(Input):
    key: str = Field(pattern=r'^[a-zA-Z][a-zA-Z0-9_]{0,63}$')
    title: str = Field(min_length=1, max_length=200)
    type: ColumnType = 'text'
    config: dict[str, Any] = Field(default_factory=dict)
    position: int = Field(default=0, ge=0, le=10000, strict=True)
    width: int = Field(default=160, ge=40, le=2000, strict=True)
    hidden: bool = False


class ColumnEdit(ColumnCreate):
    version: int = Field(ge=1, strict=True)


class Filter(Input):
    key: str = Field(max_length=64)
    op: Literal['eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'contains', 'in', 'empty', 'not_empty'] = 'eq'
    value: Any = None


class Sort(Input):
    key: str = Field(max_length=64)
    direction: Literal['asc', 'desc'] = 'asc'


class ViewLayout(Input):
    column_order: list[str] = Field(default_factory=list, max_length=200)
    wrap_columns: list[str] = Field(default_factory=list, max_length=200)
    row_density: Literal['shell', 'compact', 'normal', 'high'] = 'shell'
    freeze_columns: int = Field(default=1, ge=0, le=200, strict=True)
    summary: Literal['none', 'sum', 'avg', 'count'] = 'none'
    zoom: int = Field(default=100, ge=80, le=125, strict=True)
    width_mode: Literal['manual', 'fit', 'content'] = 'manual'
    narrow_kind: Literal['cards', 'list', 'grid'] = 'cards'
    collapsed_groups: list[str] = Field(default_factory=list, max_length=12000)
    photo_column: str | None = Field(default=None, max_length=64)


class ViewCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal['grid', 'kanban', 'gallery', 'chart'] = 'grid'
    filters: list[Filter] = Field(default_factory=list, max_length=20)
    sorts: list[Sort] = Field(default_factory=list, max_length=5)
    group_by: str | None = Field(default=None, max_length=64)
    hidden_columns: list[str] = Field(default_factory=list, max_length=200)
    column_widths: dict[str, int] = Field(default_factory=dict, max_length=200)
    layout: ViewLayout = Field(default_factory=ViewLayout)


class ViewEdit(ViewCreate):
    version: int = Field(ge=1, strict=True)


class RowCreate(Input):
    cells: dict[str, Any] = Field(default_factory=dict, max_length=200)


class RowsCreate(Input):
    rows: list[RowCreate] = Field(min_length=1, max_length=500)


class CellEdit(Input):
    row_id: str = Field(max_length=64)
    key: str = Field(max_length=64)
    value: Any
    version: int = Field(ge=1, strict=True)


class CellsEdit(Input):
    edits: list[CellEdit] = Field(min_length=1, max_length=2000)


class AIRun(Input):
    column: str = Field(max_length=64)
    row_ids: list[str] | None = Field(default=None, min_length=1, max_length=10000)
    all_empty: bool = False
    # empty — пустые ячейки; stale — ИИ-значения с изменившимся входом; selected — row_ids; sample — 5 пустых строк.
    scope: Literal['empty', 'stale', 'selected', 'sample'] | None = None
    filters: list[Filter] = Field(default_factory=list, max_length=20)
    # The view's sort: «Проба на 5 строках» takes the first rows the person sees, not the table's insertion order.
    sorts: list[Sort] = Field(default_factory=list, max_length=10)
    max_jobs: int | None = Field(default=None, ge=1, le=100, strict=True)

    @model_validator(mode='after')
    def selection(self):
        if self.scope is None:
            if bool(self.row_ids) == self.all_empty: raise ValueError('Выберите строки или все пустые')
            self.scope = 'selected' if self.row_ids else 'empty'
        elif (self.scope == 'selected') != bool(self.row_ids): raise ValueError('Строки передаются только для выбранных')
        if self.row_ids and len(set(self.row_ids)) != len(self.row_ids): raise ValueError('Повтор строки')
        return self


class AIDecisionFilter(Input):
    column: str | None = Field(default=None, max_length=64)
    confidence: Literal['high', 'medium', 'low'] | None = None
    batch_id: str | None = Field(default=None, max_length=36)


class AIDecision(Input):
    run_ids: list[str] | None = Field(default=None, min_length=1, max_length=2000)
    filter: AIDecisionFilter | None = None
    decision: Literal['accepted', 'rejected'] = 'accepted'

    @model_validator(mode='after')
    def target(self):
        if (self.run_ids is None) == (self.filter is None): raise ValueError('Передайте предложения или фильтр')
        return self


class Undo(Input):
    change_id: str = Field(min_length=1, max_length=36)


class ImportData(Input):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)
    filename: str = Field(max_length=200)
    sheet: str = Field(max_length=200)
    sheets: list[str] = Field(max_length=200)
    header_row: int = Field(ge=1)
    columns: list[ColumnCreate] = Field(min_length=1, max_length=200)
    rows: list[RowCreate] = Field(min_length=1, max_length=12000)
    errors: list[dict] = Field(default_factory=list)
    rounding: list[dict] = Field(default_factory=list)
    source_formulas: list[dict] = Field(default_factory=list)
    formulas_evaluated: Literal[False] = False
    money_unit: Literal['kopecks'] = 'kopecks'


class ImportPreviewOut(Input):
    preview: ImportData
    preview_hash: str
    row_count: int


class ImportApply(Input):
    name: str = Field(min_length=1, max_length=200)
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    preview: ImportData
    acl: ACL = Field(default_factory=ACL)


class CostBinding(Input):
    version: int = Field(ge=1, strict=True)
    target: Literal['product_costs'] = 'product_costs'
    columns: dict[Literal['sku', 'purchase', 'delivery', 'packaging', 'confirmed'], str]


class CostPreview(Input):
    effective_on: date


class CostApply(CostPreview):
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: UUID
    codes: list[str] = Field(min_length=1, max_length=5000)
    note: str = Field(default='', max_length=1000)


class ColumnOut(ColumnCreate):
    id: str
    version: int


class ViewOut(ViewCreate):
    id: str
    version: int


class TableOut(TableCreate):
    id: str
    owner: str
    source_kind: Literal['user', 'system']
    version: int
    binding: dict | None = None


class TableDetail(TableOut):
    columns: list[ColumnOut]
    views: list[ViewOut]


class TablesOut(Input):
    items: list[TableOut]


class ColumnsOut(Input):
    items: list[ColumnOut]


class ViewsOut(Input):
    items: list[ViewOut]


class RowOut(Input):
    attention: AttentionSignal | None = None
    id: str
    cells: dict[str, Any]
    version: int
    position: int
    missing: dict[str, str] = Field(default_factory=dict)
    # T24: AI columns whose accepted value was made from inputs that have changed since («устарело»).
    stale: list[str] = Field(default_factory=list)
    # T24 follow-up: the refreshing source no longer has this row (ISO date it was first missed).
    gone_on: str | None = None


class RowsOut(Input):
    items: list[RowOut]
    next_cursor: str | None = None
    version: int
    reason: str | None = None
    change_id: str | None = None


class RowsPage(RowsOut):
    attention_total: int


class NumericSummary(Input):
    count: int
    sum: str | None
    avg: str | None


class GroupSummary(Input):
    attention: AttentionSignal | None = None
    key: str
    value: Any = None
    count: int
    columns: dict[str, NumericSummary]


class TableSummary(Input):
    attention: AttentionSignal | None = None
    count: int
    columns: dict[str, NumericSummary]
    groups: list[GroupSummary] = Field(default_factory=list)
    version: int
    reason: str | None = None


class RunOut(Input):
    row_name: str | None = None
    id: str
    row_id: str
    column_id: str
    status: str
    output: dict | None
    error: str | None
    job_id: str | None
    prompt_hash: str
    created_at: datetime
    finished_at: datetime | None
    batch_id: str | None = None
    launch_id: str | None = None


class RunsOut(Input):
    items: list[RunOut]
    next_cursor: str | None = None
    deferred: int = 0


class Ok(Input):
    ok: bool = True
    change_id: str | None = None


class Conflict(Input):
    run_id: str | None = None
    row_id: str
    column_key: str | None = None
    reason: str


class DecisionOut(Input):
    items: list[RunOut]
    conflicts: list[Conflict] = Field(default_factory=list)
    change_id: str | None = None


class UndoOut(Input):
    reverted: int
    restored_rows: int
    removed_rows: int
    conflicts: list[Conflict] = Field(default_factory=list)
    change_id: str


class TableAIEstimate(Input):
    rows: int
    batches: int
    estimated_cost: str
    budget_remaining: str
    ready: bool
    reason: str | None = None
    jobs_now: int = 0
    jobs_deferred: int = 0
    skipped_empty: int = 0
    skipped_manual: int = 0
    daily_share_left: int = 0
    eta_seconds: int | None = None


class HistoryItem(Input):
    id: str
    row_id: str
    column_key: str
    actor: str
    before: dict
    after: dict
    row_version: int
    created_at: datetime
    change_id: str | None = None


class HistoryOut(Input):
    items: list[HistoryItem]


class CostPreviewOut(Input):
    effective_on: date
    items: list[dict]
    proposals: list[dict] = Field(default_factory=list)
    summary: dict[str, int]
    skipped: list[dict]
    table_version: int
    fingerprint: str
    history_start: date | None = None
    today: date | None = None


class CostApplyOut(Input):
    import_id: str
    applied: int
    effective_on: date
    unchanged: bool


class TableTemplateCreate(Input):
    template: str = Field(min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    # Retrying the same click returns the table created the first time.
    request_key: UUID
    # «Прайс поставщика»: the checked import preview of the supplier's file and its name column.
    preview: ImportData | None = None
    preview_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    input_column: str | None = Field(default=None, max_length=64)
