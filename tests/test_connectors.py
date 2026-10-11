import asyncio
import pytest
from apps.api.connectors.base import Change, ConnectorRegistry

def test_connector_preview_never_writes():
    class Fake:
        code='test'
        async def preview(self,change): return {'resource':change.resource}
        async def apply(self,change): raise AssertionError('External write attempted')
    registry=ConnectorRegistry()
    registry.register(Fake())
    change=Change('demo','price','update',{'price':'10.00'},'key-1')
    assert asyncio.run(registry.execute('test',change))['dry_run'] is True
    with pytest.raises(PermissionError):
        asyncio.run(registry.execute('test',change,dry_run=False))
