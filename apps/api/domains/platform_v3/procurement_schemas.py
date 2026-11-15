"""P20 writes retain the existing purchasing validation contracts."""
from pydantic import BaseModel, ConfigDict, Field, JsonValue
from ..supply import SupplierInput

Data = dict[str, JsonValue]


class SupplierCreate(SupplierInput):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class SupplierEdit(SupplierCreate):
    version: int = Field(ge=1)


class ProcurementExport(BaseModel):
    filename: str
    content_base64: str
    media_type: str = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
