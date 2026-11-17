import os, shlex, subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
base=Path('/tmp/codex-M6-work')
values={}
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        k,v=line.split('=',1); values[k]=shlex.split(v)[0] if v else ''
u=make_url(values['DATABASE_URL'])
assert (u.host,u.port,u.database)==('127.0.0.1',5441,'slimteam_stand')
p=Path('.tools/postgresql/runtime/usr/lib/postgresql/18/bin').resolve()
env=dict(os.environ, PGPASSWORD=u.password or "")
dump=subprocess.Popen([str(p/'pg_dump'),'-h',u.host,'-p',str(u.port),'-U',u.username or os.environ['USER'],'--no-owner','--no-acl',u.database],env=env,stdout=subprocess.PIPE,stderr=open(base/'dump.log','w'))
restore=subprocess.run([str(p/'psql'),'-h',str(base/'socket'),'-p','15476','-d','postgres','-v','ON_ERROR_STOP=1','-q'],stdin=dump.stdout,stdout=open(base/'restore.log','w'),stderr=subprocess.STDOUT)
assert restore.returncode==0 and dump.wait()==0
print('Disposable stand clone prepared')
