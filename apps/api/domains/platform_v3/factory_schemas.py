"""P10a: editable cards use a provider-neutral form; P7 receives native payloads."""
from ...services.attention_rules import AttentionSignal
from typing import Literal
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field
from .actions import Draft

Provider = Literal['wb', 'ozon', 'ym']


class Photo(BaseModel):
    model_config = ConfigDict(extra='forbid')
    url: str = Field(min_length=1, max_length=2000)
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    bytes: int | None = Field(None, gt=0)


class CardForm(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    provider: Provider
    mode: Literal['create', 'update'] = 'create'
    external_id: str | None = Field(None, max_length=120)
    category_id: str = Field('', max_length=100)
    title: str = Field('', max_length=1000)
    description: str = Field('', max_length=10000)
    brand: str = Field('', max_length=120)
    attributes: dict[str, str] = Field(default_factory=dict, max_length=200)
    photos: list[Photo] = Field(default_factory=list, max_length=30)
    price: Decimal | None = Field(None, gt=0, le=1000000000, decimal_places=2)
    length_cm: Decimal | None = Field(None, gt=0, le=100000)
    width_cm: Decimal | None = Field(None, gt=0, le=100000)
    height_cm: Decimal | None = Field(None, gt=0, le=100000)
    weight_g: Decimal | None = Field(None, gt=0, le=100000000)


class CategoryRef(BaseModel):
    id: str
    name: str
    source: str


class CategoryPage(BaseModel):
    items: list[CategoryRef]
    reason: str | None = None


class DictionaryValue(BaseModel):
    id: str
    value: str


class Attribute(BaseModel):
    id: str
    name: str
    required: bool
    type: str
    dictionary: bool
    values_loaded: bool
    values: list[DictionaryValue]


class CategoryDetail(CategoryRef):
    complete: bool
    reason: str | None
    loading: bool = False
    can_load: bool = False
    attributes: list[Attribute]


class ProductRef(BaseModel):
    id: str
    code: str
    name: str
    photo_url: str | None


class FactoryProducts(BaseModel):
    items: list[ProductRef]
    reason: str | None


class Listing(BaseModel):
    provider: Provider
    external_id: str
    article: str
    loaded: bool
    category_id: str | None
    form: CardForm
    reason: str | None


class FactoryProduct(ProductRef):
    brand: str
    listings: list[Listing]
    photos: list[Photo]
    source_facts: dict[str, str] = Field(default_factory=dict)


class FieldError(BaseModel):
    field: str
    message: str


class Validation(BaseModel):
    valid: bool
    complete: bool
    source: str
    errors: list[FieldError]
    warnings: list[str]
    before: dict | None
    after: dict
    draft: Draft | None
    media_draft: Draft | None = None


class AIRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider: Provider
    category_id: str = Field('', max_length=100)
    request_key: str = Field(min_length=8, max_length=120)


class FactoryJob(BaseModel):
    id: str
    task_code: str
    subject_id: str
    status: str
    result: dict | None = None
    error: str | None = None


Stage = Literal['content', 'photos', 'validation', 'confirmation', 'status']


class QueueIssue(BaseModel):
    code: str
    text: str
    severity: Literal['error', 'warning', 'info']


class QueueItem(BaseModel):
    attention: AttentionSignal | None = None
    id: str
    sku_id: str | None
    sku_code: str | None = None
    photo_url: str | None = None
    title: str
    provider: str | None
    stage: Stage
    status: str
    action_id: str | None = None
    task_id: str | None = None
    version: int | None = None
    issues: list[QueueIssue] = Field(default_factory=list)
    rating: float | None = None
    assignee_id: str | None = None
    assignee_name: str | None = None
    due_at: str | None = None
    updated_at: str | None = None
    next_step: Literal['content', 'photos', 'validation', 'confirmation', 'status'] = 'content'


class QueueAssignee(BaseModel):
    id: str
    name: str


class FactoryQueue(BaseModel):
    items: list[QueueItem]
    reason: str | None
    next_cursor: str | None = None
    total: int = 0
    attention_total: int
    stage_counts: dict[str, int] = Field(default_factory=dict)
    provider_counts: dict[str, int] = Field(default_factory=dict)
    assignees: list[QueueAssignee] = Field(default_factory=list)
