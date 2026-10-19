"""Weekly sales report to Telegram: numbers, rich message, fallback and one send per week."""
import io
import json
import urllib.error
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client
from test_workspace_v2 import sources
from apps.api.main import app
from apps.api.models import Audit, now
from apps.api.marketplace_work_models import MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.services.assortment import import_assortment
from apps.api.services import telegram_report as tg
from apps.worker import telegram_report as worker

SUNDAY = date(2026, 10, 11)


def seed(wb=1000, ozon=500, october=None):
    """WB 123 and Ozon 456 (one product, Гранола) sell every day from August; in October WB sells `october`."""
    a, b, o1, o2 = sources()
    with Session(app.state.engine) as db:
        import_assortment(db, 'demo'); db.flush()
        for account in (a, b):
            db.add(Job(tenant_id='demo', account_id=account, stream_id='synthetic', kind='sales', since=date(2026, 7, 1), until=SUNDAY,
                       status='done', next_attempt_at=now()))
        d, n = date(2026, 8, 1), 0
        while d <= SUNDAY:
            for account, sku, amount in ((a, '123', october if october and d.month == 10 else wb), (b, '456', ozon)):
                n += 1
                db.add(Fact(tenant_id='demo', account_id=account, kind='sales', source_id=f's{n}', external_sku=sku, day=d, category='sale',
                            amount=Decimal(amount), quantity=1, raw={}, payload_hash='0'*64, job_id='synthetic'))
            d += timedelta(days=1)
        db.commit()


def build(until=SUNDAY):
    with Session(app.state.engine) as db: return tg.report(db, 'demo', until)


def test_week_month_and_forecast(client):
    seed(october=800)
    r = build()
    assert (r['since'], r['until'], r['complete']) == ('2026-10-05', '2026-10-11', True)
    assert [(p['provider'], p['now'], p['before'], p['units']) for p in r['week']] == [('wb', 5600, 6200, 7), ('ozon', 3500, 3500, 7)]
    # October so far: WB 800 a day against 1000 in September, Ozon unchanged.
    m = r['month']
    assert (m['since'], m['until'], m['previous_since'], m['previous_until']) == ('2026-10-01', '2026-10-11', '2026-09-01', '2026-09-11')
    assert tg.change(*m['channels']['wb']) == -20.0 and tg.change(*m['channels']['ozon']) == 0 and tg.change(*m['channels']['total']) == -13.3
    assert m['last_week'] == -13.3  # 01.10–04.10 against 01.09–04.09
    # The rest of October at the last 14 days' pace (WB ≈ (3×1000+11×800)/14 a day, Ozon 500), shaped by weekdays.
    assert r['forecast']['value'] == Decimal(41167) and r['forecast']['days'] == 31 and r['closed'] is None
    assert [v for _, v in r['notable']['wb']['down']] == [-20.0] and r['notable']['ozon'] == {'down': [], 'up': []}
    lines = tg.summary_lines(r)
    assert lines[1:4] == ['⬇️ WB −20 %', '➖ Ozon 0 %', 'Общее: −13,3 % (на прошлой неделе было −13,3 %)']
    assert lines[-1] == 'По прогнозу за 31 день октября выходим на 41\u202f167 ₽ (−8,5 % к сентябрю)'


def test_first_week_of_a_month_also_closes_the_previous_one(client):
    seed()
    r = build(date(2026, 10, 4))
    assert r['closed'] == {'month': 'сентябрь', 'value': Decimal(1500*30), 'vs_previous_month': -3.2}
    assert 'Итог за сентябрь: 45\u202f000 ₽ (−3,2 % к месяцу до него)' in tg.summary_lines(r)


def test_rich_message_escapes_names_and_has_no_links(client):
    seed()
    r = build()
    r['leaders'][0]['name'] = 'Зефир <ваниль> & «ягоды»'
    html = tg.rich_html(r)
    assert '<table bordered striped compact>' in html and '<details><summary>Категории с начала месяца</summary>' in html
    assert 'Зефир &lt;ваниль&gt; &amp; «ягоды»' in html and '<ваниль>' not in html
    assert '<a ' not in html and 'tg-button' not in html and '<a ' not in tg.plain_html(r)
    assert len(html) < 32768
    assert tg.plain_html(r).startswith('<b>📊 Продажи за неделю 05.10–11.10</b>')


def test_money_and_percent_format():
    assert [tg.money(v) for v in (Decimal('12100000'), Decimal('845300'), Decimal('7566'), Decimal('-2500'))] == ['12,1 млн ₽', '845 тыс. ₽', '7 566 ₽', '−2 500 ₽']
    assert [tg.percent(v) for v in (-37.7, 143.0, 0, None)] == ['⬇️ −37,7 %', '⬆️ +143 %', '➖ 0 %', 'нет данных']


class Bot:
    """A fake Bot API: records calls, answers with the given errors per method."""
    def __init__(self, errors=None):
        self.calls, self.errors = [], errors or {}

    def __call__(self, request, timeout):
        method = request.full_url.rsplit('/', 1)[1]
        self.calls.append((method, json.loads(request.data)))
        if method in self.errors:
            code = self.errors[method]
            raise urllib.error.HTTPError(request.full_url, code, 'error', {}, io.BytesIO(json.dumps({'ok': False, 'error_code': code, 'description': 'refused'}).encode()))
        return io.BytesIO(json.dumps({'ok': True, 'result': {'message_id': 1}}).encode())


def test_send_falls_back_to_plain_message_but_not_on_access_errors(client, monkeypatch):
    seed()
    r = build()
    bot = Bot({'sendRichMessage': 400})
    monkeypatch.setattr(tg.urllib.request, 'urlopen', bot)
    assert tg.send('1:x', '42', r) == 'sendMessage'
    assert [c[0] for c in bot.calls] == ['sendRichMessage', 'sendMessage']
    assert bot.calls[0][1]['rich_message']['html'].startswith('<h3>') and bot.calls[1][1]['parse_mode'] == 'HTML'
    monkeypatch.setattr(tg.urllib.request, 'urlopen', Bot({'sendRichMessage': 403}))
    try: tg.send('1:x', '42', r)
    except tg.TelegramError as error: assert error.status == 403
    else: raise AssertionError('403 must not fall back')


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
    assert [(m, c['chat_id'], c.get('message_thread_id')) for m, c in bot.calls] == [('sendRichMessage', '42', None), ('sendRichMessage', '-1001', 7)]
    assert run(monkeypatch, bot, 'send') == 0 and len(bot.calls) == 2
    assert 'already_sent' in capsys.readouterr().out
    assert run(monkeypatch, bot, 'send', '--force') == 0 and len(bot.calls) == 4
    with Session(app.state.engine) as db:
        assert sorted(d['chat_id'] for d in db.scalars(select(Audit.detail).where(Audit.action == worker.ACTION))) == ['-1001:7', '-1001:7', '42', '42']
        # Next week's sales are not loaded: wait, unless it is the last run of the morning.
        db.query(Job).update({'until': SUNDAY+timedelta(days=3)}); db.commit()
    later = SUNDAY+timedelta(days=7)
    monkeypatch.setattr(tg, 'last_sunday', lambda today=None: later)
    assert run(monkeypatch, bot, 'send') == 0 and len(bot.calls) == 4
    assert 'waiting_for_sales' in capsys.readouterr().out
    assert run(monkeypatch, bot, 'send', '--final') == 0 and len(bot.calls) == 6
    assert 'загружены' in bot.calls[-1][1]['rich_message']['html']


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
