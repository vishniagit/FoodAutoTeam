"""Policy and validation boundary; providers are not configured by default."""
from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Any, Literal, Mapping, Protocol
from pydantic import BaseModel


class Provider(Protocol):
    async def complete(self, prompt: str) -> str: ...
    async def extract(self, prompt: str, schema: type[BaseModel]) -> BaseModel: ...
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
    async def image(self, prompt: str) -> bytes: ...


@dataclass(frozen=True)
class Route:
    provider: str
    region: Literal['ru', 'local', 'foreign']
    enabled: bool = False


def permitted_route(route: Route, data_class: str) -> str:
    if data_class not in {'public', 'internal', 'pd'}: raise ValueError('Unknown data classification')
    if data_class == 'pd' and route.region == 'foreign': raise PermissionError('Personal data cannot leave the approved region')
    if not route.enabled: raise PermissionError('AI provider has not been configured')
    return route.provider


def numbers_from_source(text: str, allowed: set[Decimal]) -> bool:
    for number in re.findall(r'(?<!\w)-?\d+(?:[.,]\d+)?', text):
        if Decimal(number.replace(',', '.')) not in allowed:
            raise ValueError('Generated number is absent from source data')
    return True


def review_for_model(review: Mapping[str, Any]) -> dict[str, Any]:
    # Field allowlist removes names/phones/order metadata rather than relying
    # solely on regex. Free text still requires NER or stays classified as PD.
    from ..domains.growth import scrub
    return {'text': scrub(review.get('text', '')), 'rating': review.get('rating'), 'sku_code': review.get('sku_code'), 'data_class': 'pd'}
