"""Seed P26 browser acceptance on a verified disposable PostgreSQL copy only.

P26_TEST_DATABASE_URL must point to slimteam_p26 in /tmp/codex-P26-*/pgdata.
Apply migrations and copy stand local_accounts first. Never use the shared stand.
"""
from pathlib import Path
import os, sys
sys.path.insert(0, str(Path.cwd()))
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.local_account_models import LocalAccount
from apps.api.ai_table_models import AITable, AITableColumn, AITableRow, AITableView
from apps.api import ai_table_schemas as s
from apps.api.services.ai_tables import changed
url = os.environ['P26_TEST_DATABASE_URL']
parsed = make_url(url)
assert parsed.host in (None, '127.0.0.1', 'localhost'), 'Only a local disposable cluster is allowed'
assert parsed.database == 'slimteam_p26', 'Only the disposable P26 database is allowed'
engine = create_engine(url)
with engine.connect() as connection:
    directory = Path(connection.scalar(text('SHOW data_directory'))).resolve()
    assert directory.name == 'pgdata' and directory.parent.parent == Path('/tmp') and directory.parent.name.startswith('codex-P26-'), 'Only a P26-owned temporary cluster is allowed'

with Session(engine) as db:
    if db.get(AITable, 'p26-adaptive') is not None:
        raise SystemExit('P26 fixture already exists; reuse it or create a fresh disposable database')
    account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
    user = {'id': 'local:' + account.id, 'tenant_id': account.tenant_id, 'roles': account.roles}
    obj = AITable(id='p26-adaptive', tenant_id=account.tenant_id, owner=user['id'], name='P26 · Адаптивная ИИ-таблица',
                  description='Приёмка на отдельной копии стенда: 10 000 строк × 30 колонок',
                  acl={'read': ['head','marketplace_manager','designer'], 'write': ['head','marketplace_manager','designer']}, source_kind='user', version=1)
    db.add(obj); db.flush()
    definitions = [('code','SKU','text'), ('name','Название','text'), ('status','Статус','select'), ('price','Цена','money'), ('quantity','Количество','number'), ('day','Дата','date')]
    definitions += [(f'field{i}', f'Показатель {i}', 'number' if i % 2 else 'text') for i in range(6,30)]
    for i, (key,title,kind) in enumerate(definitions):
        db.add(AITableColumn(tenant_id=obj.tenant_id, table_id=obj.id, key=key, title=title, type=kind,
                            config={'choices': ['Активен','Черновик','Проверка']} if kind == 'select' else {}, position=i, width=180, hidden=False))
    view = AITableView(tenant_id=obj.tenant_id, table_id=obj.id, **s.ViewCreate(name='Рабочий вид', hidden_columns=[k for k,_,_ in definitions[6:]]).model_dump())
    db.add(view); db.flush()
    batch = []
    for i in range(10000):
        cells={'code':f'ST-P26-{i:05}', 'name':f'Гранола с ягодами · {i+1}', 'status':['Активен','Черновик','Проверка'][i%3], 'price':10000+i, 'quantity':str(i%99), 'day':'2026-11-15'}
        cells.update({f'field{n}': str((i+n)%100) if n%2 else f'Заметка к товару {i+1}' for n in range(6,30)})
        batch.append({'id':f'p26-row-{i}', 'tenant_id':obj.tenant_id, 'table_id':obj.id, 'cells':cells, 'position':i,
                      'created_by':user['id'], 'updated_by':user['id'], 'version':1})
    db.execute(AITableRow.__table__.insert(), batch)
    changed(db,user,obj,kind='p26_acceptance_fixture'); db.commit()
    print('Created p26-adaptive: 10000 x 30, ACL preserves three stand roles')
engine.dispose()
