"""Catalog maintenance contracts; all storage belongs to the existing core."""
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, JsonValue
from ..catalog import ProductInput
from ..food_specs import SpecInput
from ..marketplace_work import Mapping


class Choice(BaseModel):
    id: str
    code: str
    name: str
    version: int


class Choices(BaseModel):
    items: list[Choice]
    has_more: bool = False


class CatalogOffer(BaseModel):
    id: str
    external_sku: str
    article: str
    name: str
    provider: str
    account: str
    barcodes: list[str]
    sku_id: str | None
    sku_name: str | None
    unit_factor: int | None
    packaging: str | None
    version: int
    suggestions: list[Choice]


class Offers(BaseModel):
    items: list[CatalogOffer]
    has_more: bool


class MapItem(Mapping):
    offer_id: str


class BatchMapping(BaseModel):
    items: list[MapItem] = Field(min_length=1, max_length=100)


class Unlink(BaseModel):
    version: int = Field(ge=1)


class UnlinkItem(Unlink):
    offer_id: str


class BatchUnlink(BaseModel):
    items: list[UnlinkItem] = Field(min_length=1, max_length=100)


class CatalogAccount(BaseModel):
    id: str
    system: Literal['onec', 'wb', 'ozon']
    name: str


class CreateOffer(Unlink):
    product: ProductInput
    packaging: Literal['product', 'pack', 'multipack', 'bundle'] = 'product'
    unit_factor: int = Field(default=1, ge=1, le=10000)


class HistoryItem(BaseModel):
    at: datetime
    actor: str
    action: str
    detail: dict[str, JsonValue]
    sku_label: str | None = None


class History(BaseModel):
    items: list[HistoryItem]
    has_more: bool = False


class Core(Choice):
    brand: str
    category: str
    ean: str | None
    status: str
    is_bundle: bool


class Provenance(BaseModel):
    field_key: str
    label: str
    source: str | None
    reference: str | None
    current: bool | None


class OperationalAttribute(BaseModel):
    key: str
    label: str
    value_type: str
    owner_role: str
    version: int
    value: str | int | bool | None
    may_write: bool
    source_kind: str | None
    source_ref: str | None
    effective_on: date | None
    source_current: bool | None


class CatalogData(BaseModel):
    core: Core
    spec: SpecInput
    provenance: list[Provenance]
    attributes: list[OperationalAttribute]


class Document(BaseModel):
    id: str
    sku_id: str
    sku_name: str
    kind: str
    number: str
    valid_from: date
    valid_until: date
    file_ref: str
    revision: str
    days_remaining: int


class Documents(BaseModel):
    items: list[Document]
    has_more: bool


class ExtendedExport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ids: list[str] = Field(default_factory=list, max_length=500)
    include_cost: bool = False


class ImportEntry(BaseModel):
    id: str
    at: datetime
    rows: int
    result: dict[str, JsonValue]


class ImportHistory(BaseModel):
    items: list[ImportEntry]
    has_more: bool


class ImportCandidate(BaseModel):
    sku_id: str
    sku_version: int
    code: str
    name: str
    reasons: list[str]
    changes: list[dict[str, JsonValue]] = Field(default_factory=list)


class ImportRow(BaseModel):
    row: int
    facts: dict[str, str]
    candidates: list[ImportCandidate]
    defects: list[dict[str, JsonValue]]
    new_product_errors: list[dict[str, JsonValue]]
    links: list[dict[str, JsonValue]]


class ImportPreview(BaseModel):
    source_sha256: str
    catalog_hash: str
    sheet_name: str
    headers: list[str]
    rows: list[ImportRow]
    dry_run: bool


class ImportApplyRow(BaseModel):
    row: int
    sku_id: str | None = None
    mode: str | None = None
    status: str | None = None
    message: str | None = None


class CatalogImportResult(BaseModel):
    created: int
    existing: int
    updated: int = 0
    suggested: int
    skipped: int
    failed: int = 0
    rows: list[ImportApplyRow]
    unchanged: bool


class ImportInspect(BaseModel):
    sheets: list[str]
    headers: list[str]
    source_sha256: str


class TemplateColumn(BaseModel):
    key: str
    label: str


class CatalogTemplate(BaseModel):
    columns: list[TemplateColumn]


class ExpiryPolicy(BaseModel):
    enabled: bool
    version: int
    routes: dict[str, str]


class Expiry(BaseModel):
    policy: ExpiryPolicy
    documents: list[dict[str, JsonValue]]
    has_more: bool


class Defect(BaseModel):
    id: str
    version: int
    kind: str
    status: str
    row_number: int | None = None
    field_key: str | None = None
    title: str = ''
    reason: str = ''
    kind_title: str = ''
    can_decide: bool = False


class Defects(BaseModel):
    items: list[Defect]
    next_cursor: str | None = None


class DocumentChange(BaseModel):
    at: datetime
    before: dict[str, str] | None
    after: dict[str, str]


class DocumentHistory(BaseModel):
    items: list[DocumentChange]
