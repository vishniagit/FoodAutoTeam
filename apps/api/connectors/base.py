from dataclasses import dataclass
from typing import Protocol

@dataclass(frozen=True)
class Change:
    tenant_id: str
    resource: str
    operation: str
    payload: dict
    idempotency_key: str

class Connector(Protocol):
    code: str
    async def preview(self, change: Change) -> dict: ...
    async def apply(self, change: Change) -> dict: ...

class ConnectorRegistry:
    """One instance per deployment; credentials resolved per tenant by adapters.

    Live writes are intentionally disabled in this iteration. Adding an adapter
    does not silently grant it permission to change an external system.
    """
    def __init__(self):
        self._providers: dict[str, Connector] = {}

    def register(self, provider: Connector):
        if provider.code in self._providers:
            raise ValueError('Connector already registered')
        self._providers[provider.code] = provider

    async def execute(self, code: str, change: Change, *, dry_run: bool = True) -> dict:
        if not dry_run:
            raise PermissionError('Live external writes are not enabled')
        if not change.tenant_id or not change.idempotency_key:
            raise ValueError('Tenant and idempotency key are required')
        provider = self._providers[code]
        return {'dry_run': True, 'provider': code, 'preview': await provider.preview(change)}
