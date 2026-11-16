"""P13a projections; opaque core records remain owned by their original domain."""
from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field

Kind = Literal['idea', 'dossier']
Data = dict[str, Any]

class NewProductStage(BaseModel):
    key: str
    label: str
    count: int = 0

class NewProductItem(BaseModel):
    id: str
    kind: Kind
    title: str
    stage: str
    version: int
    owner: str | None = None
    due_on: str | None = None
    sku_id: str | None = None
    updated_at: datetime

class NewProductPage(BaseModel):
    items: list[NewProductItem]
    stages: list[NewProductStage]
    total: int
    has_more: bool
    reason: str | None = None

class NewProductCheck(BaseModel):
    key: str
    label: str
    ok: bool | None
    reason: str
    href: str | None = None

class NewProductDetail(BaseModel):
    item: NewProductItem
    data: Data
    source: str
    history: list[Data]
    actions: list[str]
    samples: list[Data]
    suppliers: list[Data]
    rfqs: list[Data]
    quotes: list[Data]
    launches: list[Data]
    checks: list[NewProductCheck]
    related_reason: str | None = None

class NewProductResearch(BaseModel):
    assortments: list[Data] = Field(default_factory=list)
    candidates: list[Data]
    searches: list[Data]
    radar: list[Data]
    competitors: list[Data]
    source: str
    reason: str | None
    has_more: bool

class NewProductRecord(BaseModel):
    data: Data

class NewProductResearchRequest(BaseModel):
    request_key: UUID

class NewProductResearchJob(BaseModel):
    id: str
    task_code: str
    subject_id: str
    status: str
    result: Data | None
    error: str | None
    decision: str | None
    rating: int | None
    created_at: str
    finished_at: str | None
