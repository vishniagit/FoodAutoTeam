"""Credentials stay in the server transport; all responses are synthetic."""
import asyncio
from datetime import date

import httpx
import pytest

from apps.api.connectors import marketplace_work as connector
from apps.api.connectors.http import AuthError, ResponseError


@pytest.mark.parametrize('kind', ['sales', 'reviews', 'questions', 'catalog', 'stocks', 'prices', 'ads', 'funnel', 'promos'])
def test_finance_token_never_changes_other_wb_streams(monkeypatch, kind):
    monkeypatch.setenv('WB_API_TOKEN', 'general-test-secret')
    monkeypatch.setenv('WB_FINANCE_API_TOKEN', 'finance-test-secret')

    async def check():
        client = connector.client_for('wb', kind)
        try:
            assert client.client.headers['Authorization'] == 'general-test-secret'
        finally:
            await client.close()

    asyncio.run(check())


@pytest.mark.parametrize('finance', [None, '', '   ', 'finance-test-secret'])
def test_finance_selects_explicit_key_or_existing_general_key(monkeypatch, finance):
    monkeypatch.setenv('WB_API_TOKEN', 'general-test-secret')
    if finance is None:
        monkeypatch.delenv('WB_FINANCE_API_TOKEN', raising=False)
    else:
        monkeypatch.setenv('WB_FINANCE_API_TOKEN', finance)

    async def check():
        client = connector.client_for('wb', 'finance')
        try:
            assert client.client.headers['Authorization'] == ('finance-test-secret' if finance and finance.strip() else 'general-test-secret')
        finally:
            await client.close()

    asyncio.run(check())


def test_finance_unauthorized_does_not_retry_with_general_key(monkeypatch):
    monkeypatch.setenv('WB_API_TOKEN', 'general-test-secret')
    monkeypatch.setenv('WB_FINANCE_API_TOKEN', 'rejected-finance-test-secret')
    calls = []

    async def check():
        client = connector.client_for('wb', 'finance')
        await client.client.aclose()

        def response(request):
            calls.append(request.headers['Authorization'])
            return httpx.Response(403, json={'detail': 'SYNTHETIC_PRIVATE_SOURCE'})

        client.client = httpx.AsyncClient(base_url='https://finance-api.wildberries.ru/',
            headers={'Authorization': connector.wb_token('finance')}, transport=httpx.MockTransport(response))
        try:
            with pytest.raises(AuthError) as error:
                await connector.fetch_page('wb', 'finance', date(2026, 10, 1), date(2026, 10, 1), {}, client=client)
            assert error.value.status == 403
            assert 'secret' not in str(error.value) and 'PRIVATE' not in str(error.value)
        finally:
            await client.close()

    asyncio.run(check())
    assert calls == ['rejected-finance-test-secret']


def test_finance_missing_credentials_fail_before_any_request(monkeypatch):
    monkeypatch.delenv('WB_API_TOKEN', raising=False)
    monkeypatch.delenv('WB_FINANCE_API_TOKEN', raising=False)
    with pytest.raises(ResponseError, match='credentials_missing'):
        connector.client_for('wb', 'finance')
