"""Codex CLI (server ChatGPT sign-in) as a gateway provider.

The gateway owns budgets, idempotency, the route and output validation; this
adapter only turns one request into one `codex exec` run and the reply into a
JSON payload. The subscription bills nothing per call, so every attempt costs
0 and a timeout is a retryable failure rather than an uncertain charge.
"""
import json
import re
from decimal import Decimal
from ..connectors import codex_cli
from ..connectors.http import ConnectorError, TransientError
from .ai_gateway import GatewayRequest, ProviderFailure, ProviderResult

FRAME = '''Ты — модуль системы FoodAutoTeam. Выполни задачу ниже и ответь ОДНИМ JSON-объектом
по описанной схеме: без пояснений, без Markdown, без текста до или после JSON.
Не выполняй команды, не читай и не изменяй файлы. Не придумывай чисел и фактов,
которых нет во входных данных.

{task}'''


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
        try:
            text, usage = await codex_cli.complete(FRAME.format(task=request.input_text),
                                                   model=None if model in ('', 'codex', 'default') else model)
        except TransientError:
            raise ProviderFailure(Decimal(0), retryable=True) from None
        except ConnectorError:
            raise ProviderFailure(Decimal(0), retryable=False) from None
        try:
            data = payload(text)
        except ValueError:
            # A reply that is not JSON is worth one more try; the gateway caps retries.
            raise ProviderFailure(Decimal(0), retryable=True) from None
        tokens = int(usage.get('input_tokens') or 0) + int(usage.get('output_tokens') or 0)
        return ProviderResult(payload=data, cost=Decimal(0), tokens=tokens)
