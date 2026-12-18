"""Offline T15 stand. Own SQLite, synthetic accounts and mock Telegram only."""
from datetime import timedelta
import os
from pathlib import Path
import socket
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def create_app():
    target=Path(os.environ['T15_BROWSER_DATABASE'])
    assert str(target).startswith('/tmp/codex-T15-')
    os.environ.update(DATABASE_URL='sqlite:///'+str(target),DEMO_MODE='false',PLATFORM_MODE='true',
        AUTO_MIGRATE='false',TELEGRAM_REPORT_MENU_ENABLED='false',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',
        WEB_ORIGIN='http://127.0.0.1:13202',COOKIE_SECURE='false',MARKETPLACE_TENANT_ID='t15')
    from apps.api.main import app
    from apps.api.database import migrate
    from apps.api.models import SKU, Task, now
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee
    from apps.api.services.local_auth import hash_password
    from apps.api.services import telegram_report as tg, telegram_report_settings as config, telegram_report_bot as bot
    from apps.api.services import task_telegram
    config.secret_values=lambda:{'TELEGRAM_BOT_TOKEN':'12345:'+'x'*25}
    config.bot_tenant=lambda:'t15'
    bot.menu_enabled=lambda:True
    app.state.t15_telegram=[]
    tg.call=lambda *args,**kwargs:app.state.t15_telegram.append((args[1],args[2])) or {'message_id':1}
    engine=create_engine(os.environ['DATABASE_URL'])
    migrate(engine)
    with Session(engine) as db:
        encoded=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])
        for short,role,name in [('head','head','Руководитель'),('manager','marketplace_manager','Мария Менеджер'),('designer','designer','Дарья Дизайнер'),('admin','admin','Администратор')]:
            identity='t15-'+short
            db.add(LocalAccount(id=identity,tenant_id='t15',login=identity,roles=[role],password_hash=encoded,active=True))
            db.add(Employee(id=identity,tenant_id='t15',subject='local:'+identity,name=name,roles=[role],active=True))
        db.add(SKU(id='t15-sku',tenant_id='t15',code='T15-001',name='Гранола',category='Завтраки',brand='SlimTeam',stock=10,price=300,cost=100,status='active'))
        for identity,title,offset in [('t15-parent','Запуск карточки',1),('t15-blocker','Проверка макета',0),('t15-overdue','Проверить остатки',-2),('t15-next','Обновить описание',8)]:
            db.add(Task(id=identity,tenant_id='t15',title=title,role='marketplace_manager',assignee_id='t15-manager',due_at=now()+timedelta(days=offset),source='manual',checklist=[{'key':'step1','label':'Подготовить обложку','done':False}] if identity=='t15-parent' else []))
        task_telegram.put(db,'t15','global',{'version':1,'enabled':False})
        for short in ('head','manager'):
            bot.write(db,'t15',bot.BINDING,{'subject':'local:t15-'+short,'active':True,'sender':123456 if short=='manager' else 123457,'chat':123456 if short=='manager' else 123457,'roles':['marketplace_manager'] if short=='manager' else ['head'],'expires_at':(now()+timedelta(days=30)).isoformat()})
        db.commit()
    engine.dispose()
    original=socket.socket.connect
    def local_only(sock,address):
        if isinstance(address,tuple) and address[0] not in ('127.0.0.1','127.0.0.2','localhost','::1'):
            raise AssertionError('T15 forbids external network')
        return original(sock,address)
    socket.socket.connect=local_only
    return app
