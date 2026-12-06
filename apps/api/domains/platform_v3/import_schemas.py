from datetime import date
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

from .parameter_schemas import ParameterToken

Target = Literal['products', 'costs', 'cash', 'warehouse', 'tables', 'procurement', 'bank_statement']
DictionaryKind = Literal['cash', 'brands', 'categories']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class ImportFile(Input):
    filename: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=14_000_000)
    sheet: str | None = Field(None, max_length=200)
    header_row: int | None = Field(None, ge=1, le=1000)


class ColumnTransform(Input):
    date_format: Literal['auto', '%d.%m.%Y', '%d/%m/%Y', '%Y-%m-%d', 'excel'] = 'auto'
    decimal: Literal[',', '.'] = ','
    multiplier: Literal[0.001, 1, 100, 1000, 1000000] = 1
    sign: Literal[1, -1] = 1


class ImportColumn(Input):
    column: str = Field(max_length=200)
    field: str | None = Field(None, max_length=100)
    transform: ColumnTransform = Field(default_factory=ColumnTransform)
    confidence: float = Field(0, ge=0, le=1)
    why: str = Field('', max_length=500)


class ImportMapping(Input):
    columns: list[ImportColumn] = Field(max_length=200)


class ImportInspect(ImportFile):
    target: Target | None = None


class ImportNormalize(ImportFile, ImportMapping):
    target: Target
    as_of: date | None = None
    resolutions: dict[str, dict[str, str]] = Field(default_factory=dict)


class ImportField(Input):
    key: str
    label: str
    type: str
    required: bool = False
    examples: list[str] = Field(default_factory=list)
    dictionary: DictionaryKind | None = None


class ImportTarget(Input):
    key: Target
    label: str
    permission: str
    fields: list[ImportField]


class ImportCatalog(Input):
    targets: list[ImportTarget]


class ImportSourceColumn(Input):
    column: str
    label: str
    samples: list[str]


class ImportInspection(Input):
    sheets: list[str]
    sheet: str
    header_row: int
    encoding: str
    delimiter: str | None
    signature: list[str]
    columns: list[ImportSourceColumn]
    suggested_target: Target | None
    mapping: list[ImportColumn]
    template: str | None
    row_count: int


class ImportReview(Input):
    target: Target
    filename: str
    content: str
    destination: dict[str, Any]
    preview: dict[str, Any]
    rows: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    dictionary_values: list[dict[str, Any]]
    can_apply: bool
    history: str


class TemplateCreate(Input):
    target: Target
    name: str = Field(min_length=1, max_length=160)
    header_signature: list[str] = Field(min_length=1, max_length=200)
    mapping: dict[str, str] = Field(max_length=200)
    transforms: dict[str, ColumnTransform] = Field(default_factory=dict, max_length=200)


class TemplateEdit(Input):
    version: int = Field(ge=1, strict=True)
    name: str | None = Field(None, min_length=1, max_length=160)
    archived: bool | None = None


class TemplateOut(TemplateCreate):
    id: str
    version: int
    archived: bool
    created_by: str


class TemplateList(Input):
    items: list[TemplateOut]


class MappingJob(ImportNormalize):
    idempotency_key: str = Field(min_length=3, max_length=100)


class MappingJobOut(Input):
    id: str
    status: str
    result: ImportMapping | None = None
    error: str | None = None


class DictionaryWrite(Input):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal['opex', 'other_income', 'financial_expense', 'cogs_payment'] = 'opex'


class DictionaryEdit(Input):
    version: int = Field(ge=0, strict=True)
    name: str | None = Field(None, min_length=1, max_length=120)
    archived: bool | None = None
    position: int | None = Field(None, ge=0, le=100000)


class DictionaryItem(Input):
    id: str
    key: str
    name: str
    version: int
    archived: bool
    position: int
    builtin: bool
    references: int


class DictionaryList(Input):
    items: list[DictionaryItem]
    can_write: bool


class DictionaryMerge(Input):
    destination: str = Field(min_length=1, max_length=100)
    preview_hash: str | None = Field(None, pattern='^[a-f0-9]{64}$')


class DictionaryImpact(Input):
    count: int
    tables: dict[str, int]
    preview_hash: str


class ProcurementImportApply(ImportNormalize):
    target: Literal['procurement']
    expected: list[ParameterToken] = Field(min_length=1, max_length=1000)
