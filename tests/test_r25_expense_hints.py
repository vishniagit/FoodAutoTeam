"""R25: «Расходы: разнести по статьям» sends the company's article words and cash rules to the AI."""
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.opex_models import CashRule
from test_ai_tables import client, login, no_external_calls, ROOT  # noqa: F401
from test_ai_tables_v2 import mock_codex, drain, enable, facts_of  # noqa: F401
from test_ai_tables_t24 import create, seed_expenses


def test_expense_template_prompt_carries_aliases_and_cash_rules(client, mock_codex):
    enable(client)
    tenant = seed_expenses(client)
    with Session(app.state.engine) as db:
        db.add(CashRule(tenant_id=tenant, match_text='Юр услуги', category_code='administration', kind='opex'))
        db.add(CashRule(tenant_id=tenant, match_text='Подписка 2026', category_code='subscriptions', kind='opex'))
        db.commit()
    table = create(client, 'expenses').json()
    assert next(c for c in table['columns'] if c['key'] == 'article')['config']['hints'] == 'cash_categories'
    run = client.post(f"{ROOT}/{table['id']}/ai-run", json={'column': 'article', 'scope': 'sample'})
    assert run.status_code == 202, run.text
    drain()
    sent = facts_of(mock_codex['calls'][0])
    hints = {h['article']: h['words'] for h in sent['hints']}
    assert 'юрист' in hints['Администрирование'] and 'юр услуги' in hints['Администрирование']
    assert 'hints' in sent['hints_rule']
    # No new numbers reach the prompt through hints; only offered articles get hints.
    assert all(not any(ch.isdigit() for w in words for ch in w) for words in hints.values())
    assert set(hints) <= set(sent['choices'])
