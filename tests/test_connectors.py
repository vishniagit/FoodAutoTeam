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


def test_successful_wb_response_preserves_only_safe_pacing_and_context():
    import httpx
    from apps.api.connectors.http import SafeHTTPClient, LocalLimiter, Method, capture_pacing, safe_rate_headers
    assert safe_rate_headers({'X-Ratelimit-Reset':'NaN', 'X-Ratelimit-Retry':'-1', 'Authorization':'private'}) == {}
    async def run():
        events=[]
        async def metadata(event): events.append(event)
        client=SafeHTTPClient(account_key='synthetic',base_url='https://example.test',headers={},
            limiter=LocalLimiter(0),metadata_hook=metadata,attempts=1,
            transport=httpx.MockTransport(lambda _:httpx.Response(200,json=[],headers={
                'X-Ratelimit-Remaining':'0','X-Ratelimit-Reset':'7200','Authorization':'private'})))
        try:
            with capture_pacing() as budget:
                await client.request(Method('wb.finance','POST','/synthetic','finance'))
            assert budget == {'wait_seconds':7200}
            with capture_pacing() as other:
                assert other == {}
            assert 'private' not in str(events)
        finally: await client.close()
    asyncio.run(run())


@pytest.mark.parametrize('seconds', [61, 6661, 43140])
def test_wb_retry_header_is_seconds_not_minutes(seconds):
    import httpx
    from apps.api.connectors.http import SafeHTTPClient, LocalLimiter, Method, RateLimitError
    async def run():
        async def metadata(_): pass
        client = SafeHTTPClient(account_key='synthetic', base_url='https://example.test', headers={},
            limiter=LocalLimiter(0), metadata_hook=metadata, attempts=1,
            transport=httpx.MockTransport(lambda _: httpx.Response(429, headers={'X-Ratelimit-Retry': str(seconds)})))
        try:
            with pytest.raises(RateLimitError) as failure:
                await client.request(Method('wb.finance', 'POST', '/synthetic', 'finance'))
            assert failure.value.retry_after == seconds
        finally: await client.close()
    asyncio.run(run())
