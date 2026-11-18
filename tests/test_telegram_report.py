"""Compact monthly comparison, real SKU changes, availability and Monday delivery."""
import io
import json
import urllib.error
from datetime import date, timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client
from test_workspace_v2 import sources
from apps.api.main import app
from apps.api.models import Audit, SKU, now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.services.assortment import import_assortment
from apps.api.services import telegram_report as tg
from apps.worker import telegram_report as worker

SUNDAY = date(2026, 10, 11)


def sale(db, account, external, day, amount, source, category='sale'):
    db.add(Fact(tenant_id='demo', account_id=account, kind='sales', source_id=source, external_sku=external, day=day,
                category=category, amount=Decimal(amount), quantity=1, raw={}, payload_hash='0'*64, job_id='synthetic'))


def seed(wb=1000, ozon=500, october=None):
    a, b, o1, o2 = sources()
    with Session(app.state.engine) as db:
        import_assortment(db, 'demo'); db.flush()
        for account in (a, b):
            db.add(Job(tenant_id='demo', account_id=account, stream_id='synthetic', kind='sales', since=date(2026, 7, 1), until=SUNDAY,
                       status='done', next_attempt_at=now()))
        d, n = date(2026, 8, 1), 0
        while d <= SUNDAY:
            for account, sku, amount in ((a, '123', october if october is not None and d.month == 10 else wb), (b, '456', ozon)):
                n += 1
                sale(db, account, sku, d, amount, f's{n}')
            d += timedelta(days=1)
        db.commit()
    return a, b, o1, o2


def build(until=SUNDAY):
    with Session(app.state.engine) as db: return tg.report(db, 'demo', until)


def test_month_compares_same_calendar_dates_not_preceding_interval(client):
    a, *_ = seed(october=800)
    with Session(app.state.engine) as db:
        # Sep 20 belongs to money_v2.previous, but not to Sep 1–11.
        sale(db, a, '123', date(2026, 9, 20), 90000, 'outside-comparison')
        db.commit()
    r = build()
    assert (r['since'], r['until'], r['previous_since'], r['previous_until'], r['complete']) == (
        '2026-10-01', '2026-10-11', '2026-09-01', '2026-09-11', True)
    assert [(p['provider'], p['now'], p['before'], p['change']) for p in r['channels']] == [('wb', 8800, 11000, -20.0), ('ozon', 5500, 5500, 0)]
    assert r['total'] == {'name': 'WB + Ozon', 'now': 14300, 'before': 16500, 'change': -13.3}
    assert r['channels'][0]['leaders'][0]['change'] == -20
    assert r['channels'][1]['leaders'][0]['change'] == 0
    html = tg.plain_html(r)
    assert html.startswith('📊 <b>Продажи · 1–11 октября</b>\nСравнение с 1–11 сентября')
    assert '<b>WB + Ozon — 14 300 ₽ ↓ 13,3%</b>' in html
    assert 'WB — 8 800 ₽ ↓ 20%' in html and 'Ozon — 5 500 ₽ → 0%' in html
    assert not any(v in html for v in ('Прогноз', 'Требует внимания', '<table', '<details', '<a ', 'Неделя к прошлой'))


@pytest.mark.parametrize(('until', 'previous_until'), [(date(2026, 3, 31), '2026-02-28'), (date(2028, 3, 31), '2028-02-29'),
                                                      (date(2026, 1, 4), '2025-12-04'), (date(2026, 11, 1), '2026-10-01')])
def test_previous_month_clips_dates_and_crosses_year(monkeypatch, until, previous_until):
    calls = []
    def sales(db, user, since, end):
        calls.append((since, end))
        return {'since': str(since), 'until': str(end), 'providers': [], 'products': []}
    monkeypatch.setattr(tg.money_v2, 'sales', sales)
    r = tg.report(None, 'demo', until)
    assert calls == [(until.replace(day=1), until), (date.fromisoformat(previous_until).replace(day=1), date.fromisoformat(previous_until))]
    assert r['previous_until'] == previous_until
    assert r['total']['now'] is None and r['complete'] is False
    assert 'Итого — нет данных.' in tg.plain_html(r)


def test_default_is_last_closed_sunday():
    assert tg.last_sunday(date(2026, 10, 26)) == date(2026, 10, 25)
    assert tg.last_sunday(date(2026, 10, 27)) == date(2026, 10, 25)
    assert tg.last_sunday(date(2026, 10, 25)) == date(2026, 10, 18)


def test_top_sku_is_ranked_and_compared_per_marketplace(client):
    a, b, *_ = seed()
    with Session(app.state.engine) as db:
        sku = SKU(tenant_id='demo', code='1201010215', name='Ассорти мармелада 4 упаковки', category='Еда', stock=0, price=1, cost=0, status='active')
        db.add(sku); db.flush()
        for account, external in ((a, 'second-wb'), (b, 'second-ozon')):
            db.add(Offer(tenant_id='demo', account_id=account, external_sku=external, article=sku.code, name=sku.name, sku_id=sku.id))
        sale(db, a, 'second-wb', date(2026, 10, 1), 15000, 'wb-new')
        sale(db, a, 'second-wb', date(2026, 9, 1), 1000, 'wb-old')
        sale(db, b, 'second-ozon', date(2026, 10, 1), 100, 'ozon-new')
        sale(db, b, 'second-ozon', date(2026, 9, 1), 200, 'ozon-old')
        db.commit()
    wb, ozon = build()['channels']
    assert [p['code'] for p in wb['leaders']] == ['1201010215', '120100']
    assert [p['code'] for p in ozon['leaders']] == ['120100', '1201010215']
    assert wb['leaders'][0] == {'name': 'Мармелад ×4', 'code': '1201010215', 'now': 15000, 'before': 1000, 'change': 1400}
    assert ozon['leaders'][1]['change'] == -50
    assert '• Мармелад ×4 ↑ 1400%' in tg.plain_html(build())


def test_net_revenue_subtracts_returns_and_zero_base_has_no_percent(client):
    a, *_ = seed()
    with Session(app.state.engine) as db:
        sale(db, a, '123', date(2026, 10, 3), 200, 'returned', 'return')
        sale(db, a, 'new-sku', date(2026, 10, 1), 300, 'first-sale')
        db.commit()
    wb = build()['channels'][0]
    assert wb['now'] == 11100 and wb['before'] == 11000 and wb['change'] == 0.9
    assert wb['leaders'][0]['now'] == 10800 and wb['leaders'][0]['change'] == -1.8
    assert wb['leaders'][1]['before'] == 0 and wb['leaders'][1]['change'] is None
    assert 'нет сравнения' in tg.plain_html(build())


def test_loaded_zero_sales_is_a_real_zero(client):
    seed(october=0)
    wb = build()['channels'][0]
    assert wb['complete'] and wb['now'] == 0 and wb['change'] == -100 and wb['leaders'] == []
    assert 'WB — 0 ₽ ↓ 100%' in tg.plain_html(build())


def test_yandex_partial_data_is_not_zero_and_joins_when_covered(client):
    seed()
    with Session(app.state.engine) as db:
        account = Account(tenant_id='demo', provider='ym', account_key='test-ym', label='Яндекс Маркет', secret_ref='env:synthetic')
        db.add(account); db.flush(); ym = account.id
        sale(db, ym, 'ym-sku', date(2026, 10, 1), 100, 'ym-new')
        sale(db, ym, 'ym-sku', date(2026, 9, 1), 50, 'ym-old')
        db.commit()
    r = build()
    assert r['complete'] is False
    assert r['channels'][2]['now'] is None and r['channels'][2]['leaders'] == []
    assert r['total'] == {'name': 'WB + Ozon', 'now': 16500, 'before': 16500, 'change': 0}
    assert 'Яндекс Маркет — отчёт продаж пока недоступен.' in tg.plain_html(r)
    with Session(app.state.engine) as db:
        db.add(Job(tenant_id='demo', account_id=ym, stream_id='synthetic', kind='sales', since=date(2026, 7, 1), until=SUNDAY, status='done', next_attempt_at=now()))
        db.commit()
    r = build()
    assert r['complete'] is True
    assert r['channels'][2]['now'] == 100 and r['channels'][2]['change'] == 100
    assert r['channels'][2]['leaders'][0]['change'] == 100
    assert r['total']['name'] == 'WB + Ozon + Яндекс Маркет' and r['total']['now'] == 16600
    assert '<b>Топ SKU Яндекс Маркет</b>' in tg.plain_html(r)


def test_missing_comparison_does_not_create_a_percentage(client):
    seed()
    with Session(app.state.engine) as db:
        db.query(Job).update({'since': date(2026, 10, 1)}); db.commit()
    r = build()
    assert r['total']['now'] == 16500 and r['total']['before'] is None and r['total']['change'] is None
    assert all(p['change'] is None and p['leaders'][0]['change'] is None for p in r['channels'])
    assert '↑' not in tg.plain_html(r) and '↓' not in tg.plain_html(r)


def test_ambiguous_unlinked_articles_are_not_compared_as_one_sku(client):
    a, *_ = seed()
    with Session(app.state.engine) as db:
        for external, new, old in (('unlinked-1', 8000, 1000), ('unlinked-2', 5000, 2000)):
            db.add(Offer(tenant_id='demo', account_id=a, external_sku=external, article='ambiguous', name=external))
            sale(db, a, external, date(2026, 10, 1), new, external+'-new')
            sale(db, a, external, date(2026, 9, 1), old, external+'-old')
        db.commit()
    leaders = [p for p in build()['channels'][0]['leaders'] if p['code'] == 'ambiguous']
    assert len(leaders) == 2 and all(p['change'] is None for p in leaders)


def test_display_aliases_and_html_escaping(client):
    assert tg.short_name({'id': 'id', 'code': '1206010216', 'name': 'Полное название'}) == 'Сгущёнка'
    assert tg.short_name({'id': 'id', 'code': '1201010214', 'name': 'Мармелад 2 упаковки'}) == 'Мармелад'
    assert tg.short_name({'id': None, 'code': '1206010216', 'name': 'Несопоставленный товар'}) == 'Несопоставленный товар'
    seed()
    r = build()
    r['channels'][0]['leaders'][0]['name'] = 'Зефир <ваниль> & «ягоды»'
    html = tg.plain_html(r)
    assert 'Зефир &lt;ваниль&gt; &amp; «ягоды»' in html and '<ваниль>' not in html and '<a ' not in html
    assert len(html) < 4096


def test_top_is_limited_to_five_per_marketplace(client):
    a, *_ = seed()
    with Session(app.state.engine) as db:
        for n in range(7):
            sale(db, a, 'extra-'+str(n), date(2026, 10, 1), 20000+n, 'extra-'+str(n))
        db.commit()
    r = build()
    assert len(r['channels'][0]['leaders']) == 5 and len(r['channels'][1]['leaders']) == 1
    assert [p['now'] for p in r['channels'][0]['leaders']] == [20006, 20005, 20004, 20003, 20002]


def test_money_and_percent_format():
    assert [tg.money(v) for v in ('7610279.13', '3982901.13', '845300', '7566', '-2500')] == ['7,61 млн ₽', '3,98 млн ₽', '845 тыс. ₽', '7 566 ₽', '−2 500 ₽']
    assert [tg.percent(v) for v in (-37.7, 49.0, 0, None)] == ['↓ 37,7%', '↑ 49%', '→ 0%', 'нет сравнения']
    assert tg.change(100, 0) is None and tg.change(100, -100) is None


class Bot:
    """Fake Telegram API. Never uses the network."""
    def __init__(self, errors=None):
        self.calls, self.errors = [], errors or {}

    def __call__(self, request, timeout):
        method = request.full_url.rsplit('/', 1)[1]
        payload = json.loads(request.data)
        self.calls.append((method, payload))
        code = self.errors.get(payload.get('chat_id'))
        if code:
            raise urllib.error.HTTPError(request.full_url, code, 'error', {}, io.BytesIO(json.dumps({'ok': False, 'error_code': code, 'description': 'refused'}).encode()))
        return io.BytesIO(json.dumps({'ok': True, 'result': {'message_id': 1}}).encode())


@pytest.mark.parametrize('error', [None, 400, 403])
def test_send_makes_only_one_request_and_preserves_topic(client, monkeypatch, error):
    seed()
    bot = Bot({'-1001': error} if error else None)
    monkeypatch.setattr(tg.urllib.request, 'urlopen', bot)
    if error:
        with pytest.raises(tg.TelegramError): tg.send('1:x', '-1001:7', build())
    else:
        assert tg.send('1:x', '-1001:7', build()) == 'sendMessage'
    assert len(bot.calls) == 1
    method, payload = bot.calls[0]
    assert method == 'sendMessage' and payload['message_thread_id'] == 7 and payload['parse_mode'] == 'HTML'
    assert payload['text'] == tg.plain_html(build())


def run(monkeypatch, bot, *args):
    monkeypatch.setattr(tg.urllib.request, 'urlopen', bot)
    monkeypatch.setattr(tg, 'moscow_today', lambda: SUNDAY+timedelta(days=1))
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', '123456:' + 'a'*35)
    monkeypatch.setenv('TELEGRAM_REPORT_CHAT_IDS', '42, -1001:7')
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'demo')
    monkeypatch.setattr('sys.argv', ['telegram_report', *args])
    return worker.main()


def test_worker_sends_once_per_week_and_waits_for_sales(client, monkeypatch, capsys):
    seed()
    bot = Bot()
    assert run(monkeypatch, bot, 'send') == 0
    assert [(m, c['chat_id'], c.get('message_thread_id')) for m, c in bot.calls] == [('sendMessage', '42', None), ('sendMessage', '-1001', 7)]
    assert run(monkeypatch, bot, 'send') == 0 and len(bot.calls) == 2
    assert 'already_sent' in capsys.readouterr().out
    assert run(monkeypatch, bot, 'send', '--force') == 0 and len(bot.calls) == 4
    with Session(app.state.engine) as db:
        assert sorted(d['chat_id'] for d in db.scalars(select(Audit.detail).where(Audit.action == worker.ACTION))) == ['-1001:7', '-1001:7', '42', '42']
        db.query(Job).update({'until': SUNDAY+timedelta(days=3)}); db.commit()
    later = SUNDAY+timedelta(days=7)
    monkeypatch.setattr(tg, 'last_sunday', lambda today=None: later)
    assert run(monkeypatch, bot, 'send') == 0 and len(bot.calls) == 4
    assert 'waiting_for_sales' in capsys.readouterr().out
    assert run(monkeypatch, bot, 'send', '--final') == 0 and len(bot.calls) == 6
    assert 'отчёт продаж пока недоступен' in bot.calls[-1][1]['text']


def test_worker_retries_only_failed_destinations(client, monkeypatch):
    seed()
    bot = Bot({'42': 403})
    assert run(monkeypatch, bot, 'send') == 1
    bot.errors.clear()
    assert run(monkeypatch, bot, 'send') == 0
    assert [c['chat_id'] for _, c in bot.calls] == ['42', '-1001', '42']
    assert run(monkeypatch, bot, 'send') == 0 and len(bot.calls) == 3


def test_preview_matches_sent_format_without_sending(client, monkeypatch, capsys):
    seed()
    bot = Bot()
    assert run(monkeypatch, bot, 'preview') == 0
    assert capsys.readouterr().out.strip() == tg.plain_html(build())
    assert run(monkeypatch, bot, 'preview', '--plain') == 0
    assert capsys.readouterr().out.strip() == tg.plain_html(build())
    assert bot.calls == []


def test_chats_lists_groups_and_topics(monkeypatch):
    updates = [{'update_id': 1, 'my_chat_member': {'chat': {'id': -1001, 'title': 'Продажи', 'type': 'supergroup'}, 'new_chat_member': {'status': 'member'}}},
               {'update_id': 2, 'message': {'chat': {'id': -1001, 'title': 'Продажи', 'type': 'supergroup'}, 'is_topic_message': True, 'message_thread_id': 7,
                                            'reply_to_message': {'forum_topic_created': {'name': 'Отчёты'}}, 'text': '/start'}}]
    monkeypatch.setattr(tg, 'call', lambda token, method, payload, base: updates)
    assert tg.chats('1:x') == [{'target': '-1001', 'type': 'supergroup', 'title': 'Продажи', 'bot_status': 'member'},
                               {'target': '-1001:7', 'type': 'topic', 'title': 'Продажи / Отчёты'}]


def test_pending_migration_does_not_stop_the_report(client, monkeypatch, capsys):
    seed()
    bot = Bot()
    def pending(engine): raise RuntimeError('Сначала выполните python -m alembic upgrade head')
    monkeypatch.setattr(worker, 'require_current_schema', pending)
    assert run(monkeypatch, bot, 'send') == 0 and len(bot.calls) == 2
    assert 'alembic upgrade head' in capsys.readouterr().err


@pytest.fixture
def codex(monkeypatch):
    from apps.api.connectors import codex_cli
    state = {'comment': 'Продажи на обеих площадках держатся на уровне прошлого месяца, данные загружены полностью.', 'prompts': []}
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    async def complete(prompt, *, timeout=150.0, model=None):
        state['prompts'].append(prompt)
        return json.dumps({'comment': state['comment']}, ensure_ascii=False), {'input_tokens': 10, 'output_tokens': 5}
    monkeypatch.setattr(codex_cli, 'complete', complete)
    return state


def turn_on_comment(client):
    from test_api import login
    login(client, 'admin')
    assert client.put('/v2/ai/tasks/weekly_comment', json={'enabled': True, 'version': 0}).status_code == 200


def test_ai_comment_only_when_turned_on_and_asked_once_per_week(client, monkeypatch, codex):
    seed()
    bot = Bot()
    assert run(monkeypatch, bot, 'send') == 0 and '🤖' not in bot.calls[0][1]['text'] and codex['prompts'] == []
    turn_on_comment(client)
    assert run(monkeypatch, bot, 'send', '--force') == 0
    assert '🤖 <i>Продажи на обеих площадках' in bot.calls[-1][1]['text'] and bot.calls[-2][1]['text'] == bot.calls[-1][1]['text']
    assert len(codex['prompts']) == 1 and 'Итого' in codex['prompts'][0]
    assert run(monkeypatch, bot, 'send', '--force') == 0 and len(codex['prompts']) == 1  # the retry reuses the comment
    with Session(app.state.engine) as db:
        details = list(db.scalars(select(Audit.detail).where(Audit.action == worker.ACTION)))
    assert [d['ai_comment'] for d in details] == [False, False, True, True, True, True]


def test_a_comment_with_an_invented_figure_is_dropped_and_the_report_still_goes(client, monkeypatch, codex):
    seed()
    turn_on_comment(client)
    codex['comment'] = 'Продажи выросли на 37 % благодаря новой рекламе на обеих площадках за неделю.'
    bot = Bot()
    assert run(monkeypatch, bot, 'send') == 0 and len(bot.calls) == 2
    # One corrective retry (R21b) names the invented figure; the second answer repeats it, so the comment is dropped.
    assert all('🤖' not in call['text'] for _, call in bot.calls) and len(codex['prompts']) == 2
    assert 'которых нет в фактах: 37' in codex['prompts'][1]
