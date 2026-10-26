"""OpenAI Responses API transport for the system assistant.

POST https://api.openai.com/v1/responses, request with ``store: false`` so the
provider keeps no conversation state. The key stays in the API server
environment (OPENAI_API_KEY); it is never stored in the database, sent to the
browser or logged. No automatic retry: an ambiguous timeout may already be billed.
"""
import os

import httpx

from .http import AuthError, ConnectorError, RateLimitError, ResponseError, TransientError

URL = 'https://api.openai.com/v1/responses'


def configured():
    return bool(os.getenv('OPENAI_API_KEY', '').strip())


async def create_response(payload, *, timeout=60.0, transport=None):
    if not configured():
        raise AuthError('openai_key_missing')
    headers = {'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'].strip()}
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            response = await client.post(URL, headers=headers, json={**payload, 'store': False})
    except httpx.TimeoutException:
        raise TransientError('openai_timeout') from None
    except httpx.HTTPError:
        raise TransientError('openai_unreachable') from None
    if response.status_code in (401, 403):
        raise AuthError('openai_auth', response.status_code)
    if response.status_code == 429:
        raise RateLimitError('openai_rate_limit', 429)
    if response.status_code >= 500:
        raise TransientError('openai_unavailable', response.status_code)
    if not response.is_success:
        raise ResponseError('openai_rejected', response.status_code)
    try:
        body = response.json()
    except ValueError:
        raise ResponseError('openai_invalid_json', response.status_code) from None
    if not isinstance(body, dict):
        raise ResponseError('openai_invalid_json', response.status_code)
    if body.get('status') == 'failed':
        raise ConnectorError('openai_failed', response.status_code)
    return body
