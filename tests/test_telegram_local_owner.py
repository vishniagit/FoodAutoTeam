"""Personal administrators can link without creating unrelated staff records."""
import pytest
from fastapi import HTTPException
from sqlalchemy import select,func
from sqlalchemy.orm import Session

from test_telegram_report_bot import ROOT,menu as menu,link,run,button,click,message
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.services import telegram_report_settings as config


def personal(menu):
    api,engine,actor,_=menu
    actor['id']='local:personal-admin'
    with Session(engine) as db:
        db.add(LocalAccount(id='personal-admin',tenant_id='one',login='personal-admin',roles=['head'],
            password_hash='synthetic-existing-credential',active=True));db.commit()
    _,home=link(menu)
    confirm=run(engine,click(2,button(home,'Сохранить…')))
    saved=run(engine,click(3,button(confirm,'Подтвердить сохранение')))
    assert 'Настройки сохранены' in saved['payload']['text']
    return api,engine


def test_personal_owner_without_team_card_links_and_delegates_without_creating_staff(menu):
    api,engine=personal(menu)
    assert api.get(ROOT).status_code==200 and api.get(ROOT).json()['linked']
    with Session(engine) as db:
        row=config.latest(db,'one')
        assert row.snapshot['settings']['enabled'] is True
        assert config.owner_actor(db,row)['id']=='local:personal-admin'
        assert db.scalar(select(func.count()).select_from(Employee).where(Employee.subject=='local:personal-admin'))==0


@pytest.mark.parametrize('change',['account_disabled','account_role_removed','employee_disabled','employee_role_removed'])
def test_personal_owner_is_rechecked_before_bot_and_scheduled_delivery(menu,change):
    api,engine=personal(menu)
    with Session(engine) as db:
        account=db.get(LocalAccount,'personal-admin')
        if change=='account_disabled':account.active=False
        elif change=='account_role_removed':account.roles=['finance']
        else:db.add(Employee(tenant_id='one',subject='local:personal-admin',name='Synthetic',
            active=change!='employee_disabled',roles=['finance'] if change=='employee_role_removed' else ['head']))
        db.commit()
    assert api.get(ROOT).status_code==403
    response=run(engine,message(10,'/reports'))
    assert 'reply_markup' not in response['payload']
    with Session(engine) as db:
        with pytest.raises(HTTPException):config.owner_actor(db,config.latest(db,'one'))
