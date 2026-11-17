import os,sys,secrets,shlex
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
os.environ['DATABASE_URL']='postgresql+psycopg://vishnia@/postgres?host=/tmp/codex-M6-work/socket&port=15476'
from apps.api.main import app
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.services import local_auth
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
engine=create_engine(os.environ['DATABASE_URL'])
lines=[]
with Session(engine) as db:
    head=db.scalar(select(LocalAccount).where(LocalAccount.login=='stand-head'))
    for role in ['head','admin','marketplace_manager']:
        name='m6-'+role; password=secrets.token_urlsafe(20)
        row=LocalAccount(tenant_id=head.tenant_id,login=name,roles=[role],active=True,version=1,password_hash=local_auth.hash_password(password))
        db.add(row); db.flush()
        db.add(Employee(tenant_id=head.tenant_id,name='Проверка M6',subject='local:'+row.id,roles=[role],active=True))
        lines += [f'export {role.upper()}_LOGIN={name}', f'export {role.upper()}_PASSWORD={shlex.quote(password)}']
    db.commit()
p=Path('/tmp/codex-M6-work/accounts.sh');p.write_text('\n'.join(lines)+'\n');p.chmod(0o600)
print('M6 private role accounts ready')
