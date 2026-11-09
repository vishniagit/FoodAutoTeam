"""Native concurrency and 52-bit Telegram identities on an owned test schema."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_postgres import postgres
from test_telegram_report_bot import message, click, button

from apps.api.calculation_models import CalculationRecord as Record
from apps.api.workspace_models import Employee
from apps.api.services import telegram_report_bot as bot, telegram_report_settings as config

USER={'id':'native-owner','tenant_id':'one','roles':['head'],'demo':False}
SENDER=5_000_000_123


@pytest.fixture
def native(postgres,monkeypatch):
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','true');monkeypatch.setenv('MARKETPLACE_TENANT_ID','one')
    monkeypatch.setattr(config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':'123456:'+('s'*35),'TELEGRAM_REPORT_CHAT_IDS':str(SENDER)})
    instant=datetime(2026,11,4,12,tzinfo=timezone.utc)
    monkeypatch.setattr(bot,'now',lambda:instant);monkeypatch.setattr(config,'now',lambda:instant)
    with Session(postgres) as db:
        db.add(Employee(tenant_id='one',subject=USER['id'],name='Native bot owner',roles=['head'],active=True));db.commit()
    return postgres


def issue(native):
    with Session(native) as db:
        value=bot.issue_link(db,USER);db.commit();return value


def test_competing_consumers_cannot_share_one_link_and_52bit_identity_survives(native):
    value=issue(native)
    def consume(pair):
        update_id,sender=pair
        return bot.handle_update(native,'one',message(update_id,value['command'],sender))
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(consume,[(1,SENDER),(2,2**52-1)]))
    assert sum(bool(result and result[-1]['payload'].get('reply_markup')) for result in replies)==1
    with Session(native) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==bot.BINDING))==1
        binding=bot.latest(db,'one',bot.BINDING)
        actor,current=bot.bound_actor(db,'one',binding.snapshot['sender'])
        assert current.id==binding.id and actor['id']==USER['id']
        assert binding.snapshot['sender']>2**31


def test_competing_poll_leases_have_one_owner(native):
    with ThreadPoolExecutor(max_workers=2) as pool:
        leases=list(pool.map(lambda _:bot.acquire_lease(native,'one'),range(2)))
    assert sum(value is not None for value in leases)==1
    lease=next(value for value in leases if value)
    bot.release_lease(native,'one',lease)
    assert bot.acquire_lease(native,'one') is not None


def test_competing_final_buttons_and_update_replay_create_one_shared_configuration(native):
    value=issue(native)
    reply=bot.handle_update(native,'one',message(1,value['command'],SENDER))[-1]
    confirmation=bot.handle_update(native,'one',click(2,button(reply,'Сохранить…'),SENDER))[-1]
    data=button(confirmation,'Подтвердить сохранение')
    def save(update_id):return bot.handle_update(native,'one',click(update_id,data,SENDER))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(save,[3,4]))
    assert sum('Настройки сохранены' in row[-1]['payload']['text'] for row in results)==1
    assert bot.handle_update(native,'one',click(3,data,SENDER))==[]
    with Session(native) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==config.KIND))==1
        options=config.options(config.latest(db,'one'))
        assert options.enabled and len(options.targets)==1
