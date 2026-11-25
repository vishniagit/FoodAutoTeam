from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from ...report_schemas import ReportPeriod

AuditProvider = Literal['wb', 'ozon', 'ym']
AuditGroup = Literal['content', 'search', 'feedback', 'economics', 'stock', 'funnel', 'ads']


class AuditEvidence(BaseModel):
    source: str
    label: str
    value: str
    since: date
    until: date


class AuditFix(BaseModel):
    href: str
    can_create_task: bool
    hint_link: str | None = None


class AuditCheck(BaseModel):
    code: str
    provider: AuditProvider
    group: AuditGroup
    status: Literal['ok', 'warning', 'error', 'no_data', 'not_configured']
    title: str
    detail: str
    evidence: list[AuditEvidence]
    impact_rub: Decimal | None
    fix: AuditFix


class AuditSummary(BaseModel):
    score: int | None
    errors: int
    warnings: int
    checked: int
    no_data: int
    not_configured: int
    low_coverage: bool
    impact_rub: Decimal | None
    penalties: dict[AuditGroup, int]


class CardAudit(BaseModel):
    sku_id: str
    period: ReportPeriod
    finance_visible: bool
    items: list[AuditCheck]
    providers: list[AuditProvider]
    summary: AuditSummary
    score_formula: str
    money_formula: str
    reason: str | None


class AuditRegistryRow(BaseModel):
    sku_id: str
    sku_code: str
    name: str
    provider: AuditProvider
    category: str | None
    summary: AuditSummary
    main_issue: str | None


class AuditRegistry(BaseModel):
    period: ReportPeriod
    finance_visible: bool
    items: list[AuditRegistryRow]
    categories: list[str]
    total: int
    attention_total: int
    next_offset: int | None


class AuditTaskInput(BaseModel):
    provider: AuditProvider
    code: str = Field(min_length=1, max_length=160)
    days: int | None = Field(None, ge=1, le=90)


class AuditTaskResult(BaseModel):
    id: str
    created: bool
    can_open: bool
