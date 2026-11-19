"""Codex CLI (server ChatGPT sign-in) as a gateway provider.

The gateway owns budgets, idempotency, the route and output validation; this
adapter only turns one request into one `codex exec` run and the reply into a
JSON payload. The subscription bills nothing per call, so every attempt costs
0 and a timeout is a retryable failure rather than an uncertain charge.
"""
import asyncio
import json
import os
import re
from decimal import Decimal
from ..connectors import codex_cli
from ..connectors.http import ConnectorError, TransientError
from .ai_gateway import ATTEMPT_TIMEOUT, GatewayRequest, ProviderFailure, ProviderResult
from .supplier_research_contracts import TASK as SUPPLIER_TASK

FRAME = '''Ты — модуль системы FoodAutoTeam. Выполни задачу ниже и ответь ОДНИМ JSON-объектом
по описанной схеме: без пояснений, без Markdown, без текста до или после JSON.
Не выполняй команды, не читай и не изменяй файлы. Не придумывай чисел и фактов,
которых нет во входных данных.

{task}'''


RESEARCH_FRAME = '''Ты — модуль исследования рынка системы FoodAutoTeam. Ищи в интернете встроенным веб-поиском
и открывай страницы; не выполняй команды, не читай и не изменяй файлы. Ответь ОДНИМ JSON-объектом по
описанной схеме: без пояснений, без Markdown, без текста до или после JSON.

{task}'''

# One web research at a time in this process, outside the two shared assistant slots.
_research = asyncio.Semaphore(1)


def research_timeout():
    """Stop Codex a little before the route timeout, so a slow run is a retryable timeout."""
    route = ATTEMPT_TIMEOUT.get()
    ceiling = float(os.getenv('IDEA_MARKET_RESEARCH_CODEX_TIMEOUT', '900'))
    return max(30.0, min(ceiling, route - 15)) if route else ceiling


async def research(request, model):
    """Codex with live web search: the report plus the pages the search actually returned."""
    from .idea_market_research import normalize, page_key
    try:
        async with _research:
            text, usage, found = await codex_cli.run(RESEARCH_FRAME.format(task=request.input_text), timeout=research_timeout(),
                                                     model=None if model in ('', 'codex', 'default') else model,
                                                     search=True, limited=False, effort=os.getenv('IDEA_MARKET_RESEARCH_EFFORT', 'medium'))
    except TransientError:
        raise ProviderFailure(Decimal(0), retryable=True) from None  # timeout: the only retry
    except ConnectorError:
        raise ProviderFailure(Decimal(0), retryable=False) from None
    try:
        data = normalize(payload(text))
    except ValueError:
        raise ProviderFailure(Decimal(0), retryable=False) from None  # minutes of search are not repeated for a format slip
    pages, seen = [], set()
    for page in found:
        key = page_key(page.get('url'))
        if not key or key in seen: continue
        seen.add(key)
        pages.append({'url': str(page['url'])[:1000], 'title': (str(page.get('title') or '') or key)[:300]})
    data['opened_pages'] = pages[:600]  # all returned pages count for grounding; the report keeps the cited ones
    tokens = int(usage.get('input_tokens') or 0) + int(usage.get('output_tokens') or 0)
    return ProviderResult(payload=data, cost=Decimal(0), tokens=tokens)


def payload(text):
    """The first JSON object in the reply; a fenced block is accepted."""
    fenced = re.search(r'```(?:json)?\s*(\{.*\})\s*```', text, re.S)
    candidate = fenced.group(1) if fenced else text[text.find('{'):text.rfind('}') + 1]
    value = json.loads(candidate)
    if not isinstance(value, dict): raise ValueError('not an object')
    return value


class CodexProvider:
    name = 'codex'
    region = 'foreign'

    async def invoke(self, request: GatewayRequest, model: str) -> ProviderResult:
        if request.task_code == SUPPLIER_TASK:
            from .supplier_research_provider import research as supplier_research
            return await supplier_research(request, model)
        if request.task_code == 'idea_market_research':
            return await research(request, model)
        try:
            frame = FRAME.replace('ОДНИМ JSON-объектом', 'ОДНИМ JSON-массивом') if request.task_code == 'table_ai_cell' else FRAME
            text, usage = await codex_cli.complete(frame.format(task=request.input_text),
                                                   model=None if model in ('', 'codex', 'default') else model)
        except TransientError:
            raise ProviderFailure(Decimal(0), retryable=True) from None
        except ConnectorError:
            raise ProviderFailure(Decimal(0), retryable=False) from None
        try:
            if request.task_code == 'table_ai_cell':
                candidate = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', text.strip())
                rows = json.loads(candidate)
                if not isinstance(rows, list): raise ValueError('not an array')
                data = {'items': rows}
            else:
                data = payload(text)
        except ValueError:
            # A reply that is not JSON is worth one more try; the gateway caps retries.
            raise ProviderFailure(Decimal(0), retryable=True) from None
        tokens = int(usage.get('input_tokens') or 0) + int(usage.get('output_tokens') or 0)
        return ProviderResult(payload=data, cost=Decimal(0), tokens=tokens)
