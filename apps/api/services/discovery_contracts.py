"""Bounded wire contracts; source excerpts are untrusted external data."""
import ipaddress
import re
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit, urlunsplit
from pydantic import BaseModel, ConfigDict, Field, field_validator


def public_url(value: str) -> str:
    value = value.strip()
    parts = urlsplit(value)
    host = (parts.hostname or '').lower().rstrip('.')
    if parts.scheme != 'https' or not host or parts.username or parts.password or parts.port not in (None, 443):
        raise ValueError('Нужен публичный HTTPS-адрес без пароля и нестандартного порта')
    if len(value) > 2000 or any(c.isspace() or ord(c) < 32 for c in value) or '%' in host or '\\' in value:
        raise ValueError('Некорректный адрес источника')
    if '.' not in host or host.endswith(('.local', '.internal', '.localhost', '.test', '.invalid')):
        raise ValueError('Локальный адрес недопустим')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(r'[a-z0-9\u0400-\u04ff.-]+', host):
            raise ValueError('Некорректное имя сайта') from None
    else:
        if not address.is_global:
            raise ValueError('Непубличный адрес недопустим')
    return urlunsplit(('https', parts.netloc.lower(), parts.path or '/', parts.query, ''))


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Brief(Strict):
    mode: Literal['manufacturers', 'opportunities'] = 'manufacturers'
    query: str = Field(min_length=5, max_length=1000)
    category: str = Field(default='', max_length=100)
    geography: str = Field(default='Россия и ЕАЭС', min_length=2, max_length=200)
    requirements: list[str] = Field(default_factory=list, max_length=12)
    basis_id: str | None = Field(default=None, max_length=64)
    @field_validator('requirements')
    @classmethod
    def bounded_requirements(cls, values):
        if any(not v.strip() or len(v) > 300 for v in values):
            raise ValueError('Каждое требование должно содержать 1–300 символов')
        return list(dict.fromkeys(v.strip() for v in values))


class SearchInput(Strict):
    request_key: str = Field(min_length=8, max_length=100)
    brief: Brief


class Fact(Strict):
    field: Literal['country', 'stm', 'technology', 'packaging', 'moq', 'lead_days', 'price', 'documents', 'product', 'contact', 'legal_id']
    value: str = Field(min_length=1, max_length=500)
    source_url: str = Field(max_length=2000)
    excerpt: str = Field(min_length=3, max_length=700)
    @field_validator('source_url')
    @classmethod
    def url(cls, value): return public_url(value)


class ExtractedCandidate(Strict):
    name: str = Field(min_length=3, max_length=200)
    source_url: str = Field(max_length=2000)
    summary: str = Field(default='', max_length=2000)
    facts: list[Fact] = Field(default_factory=list, max_length=15)
    unknowns: list[str] = Field(default_factory=list, max_length=15)
    @field_validator('source_url')
    @classmethod
    def url(cls, value): return public_url(value)
    @field_validator('unknowns')
    @classmethod
    def unknown_lengths(cls, values):
        if any(len(v) > 300 for v in values): raise ValueError('Слишком длинное описание')
        return values


class Extraction(Strict):
    candidates: list[ExtractedCandidate] = Field(max_length=20)


class PolicyInput(Strict):
    version: int = Field(ge=0)
    enabled: bool
    monthly_runs: int = Field(ge=1, le=10000)
    monthly_budget: Decimal = Field(gt=0, le=1000000, decimal_places=4)
    run_reserve: Decimal = Field(gt=0, le=10000, decimal_places=4)


class ProfileInput(Strict):
    version: int = Field(ge=0)
    role: Literal['manufacturer', 'trader', 'both'] = 'manufacturer'
    country: str = Field(min_length=2, max_length=100)
    legal_name: str = Field(default='', max_length=300)
    legal_id: str = Field(default='', max_length=80)
    website: str = Field(default='', max_length=2000)
    contacts: str = Field(default='', max_length=2000)
    capabilities: str = Field(default='', max_length=4000)
    factories: str = Field(default='', max_length=4000)
    terms: str = Field(default='', max_length=2000)
    source_note: str = Field(min_length=3, max_length=2000)
    @field_validator('website')
    @classmethod
    def url(cls, value): return public_url(value) if value else ''
