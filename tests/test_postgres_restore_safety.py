"""No real PostgreSQL connections: prove destructive cleanup guards and retry bounds."""
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import NullPool
from scripts import check_postgres_restore as check

BASE='postgresql+psycopg://fixture:synthetic@127.0.0.1:55432/postgres'
NAME='backup_source_'+'a'*32
OWNED={NAME:123}


def failure(code):
    error=RuntimeError('must-not-log-sensitive-driver-text')
    error.sqlstate=code
    return DatabaseError('must-not-log-SQL',{},error)


class Connection:
    def __init__(self,oids,error=None,error_stage='drop'):
        self.oids=iter(oids);self.error=error;self.error_stage=error_stage;self.operations=[]
    def __enter__(self):return self
    def __exit__(self,*_args):return False
    def scalar(self,sql,params):
        self.operations.append(('query',str(sql),params));return next(self.oids)
    def execute(self,sql,params=None):
        sql=str(sql);stage='drop' if sql.startswith('DROP') else 'terminate'
        self.operations.append((stage,sql,params))
        if stage==self.error_stage and self.error:raise self.error


class Engine:
    def __init__(self,connection):self.connection=connection;self.disposed=False
    def connect(self):return self.connection
    def dispose(self):self.disposed=True


class Factory:
    def __init__(self,*connections):self.connections=list(connections);self.engines=[];self.calls=[]
    def __call__(self,url,**kwargs):
        self.calls.append((url,kwargs));engine=Engine(self.connections[len(self.engines)]);self.engines.append(engine);return engine


@pytest.mark.parametrize('code',['57014','55P03'])
@pytest.mark.parametrize('stage',['drop','terminate'])
def test_timeout_retries_fresh_autocommit_connection_and_rechecks_each_statement(code,stage):
    first=Connection([123,123],failure(code),stage);second=Connection([123,123]);factory=Factory(first,second)
    result=check.cleanup_database(BASE,NAME,OWNED,factory)
    assert result['status']=='dropped_verified_oid'
    assert [row['error_code'] for row in result['attempts'] if 'error_code' in row]==[code]
    assert [row['statement_timeout_ms'] for row in result['attempts']]==[30000,60000]
    assert all(engine.disposed for engine in factory.engines)
    assert len({id(engine.connection) for engine in factory.engines})==2
    for index,(_url,options) in enumerate(factory.calls):
        assert options['isolation_level']=='AUTOCOMMIT' and options['poolclass'] is NullPool
        assert options['connect_args']=={'connect_timeout':5,'options':f'-c statement_timeout={(30000,60000)[index]} -c lock_timeout=5000'}
    for connection in (first,second):
        assert [row[0] for row in connection.operations]==(['query','terminate'] if connection is first and stage=='terminate' else ['query','terminate','query','drop'])
        assert connection.operations[1][2]=={'oid':123,'name':NAME}
        assert 'pid<>pg_backend_pid()' in connection.operations[1][1]
        if connection is second or stage=='drop':assert connection.operations[-1][1]==f'DROP DATABASE "{NAME}"'


def test_oid_changed_on_retry_refuses_new_database_before_terminating_it():
    first=Connection([123,123],failure('57014'));replacement=Connection([456]);factory=Factory(first,replacement)
    result=check.cleanup_database(BASE,NAME,OWNED,factory)
    assert result['status']=='failed_RuntimeError' and len(result['attempts'])==2
    assert [row[0] for row in replacement.operations]==['query']


def test_oid_rechecked_between_terminate_and_drop():
    connection=Connection([123,456]);factory=Factory(connection)
    result=check.cleanup_database(BASE,NAME,OWNED,factory)
    assert result['status']=='failed_RuntimeError' and len(factory.calls)==1
    assert [row[0] for row in connection.operations]==['query','terminate','query']
    assert connection.operations[1][2]=={'oid':123,'name':NAME}


@pytest.mark.parametrize('error',[failure('42501'),failure('55006'),RuntimeError('sensitive'),failure('sensitive-state')])
def test_unexpected_errors_do_not_retry_and_never_emit_raw_text(error):
    factory=Factory(Connection([123,123],error))
    result=check.cleanup_database(BASE,NAME,OWNED,factory)
    assert result['status'].startswith('failed_') and len(factory.calls)==1
    assert 'sensitive' not in json.dumps(result) and 'must-not-log' not in json.dumps(result)


@pytest.mark.parametrize('oids',[[None],[123,None]])
def test_absent_database_is_success_without_drop(oids):
    connection=Connection(oids);factory=Factory(connection)
    result=check.cleanup_database(BASE,NAME,OWNED,factory)
    assert result['status']=='already_absent' and not any(row[0]=='drop' for row in connection.operations)
    assert factory.engines[0].disposed


def test_database_vanished_after_timeout_is_success_on_new_connection():
    factory=Factory(Connection([123,123],failure('57014')),Connection([None]))
    result=check.cleanup_database(BASE,NAME,OWNED,factory)
    assert result['status']=='already_absent' and len(result['attempts'])==2
    assert [row[0] for row in factory.connections[1].operations]==['query']


def test_retry_exhaustion_stays_failed_and_never_attempts_third_connection():
    factory=Factory(Connection([123,123],failure('57014')),Connection([123,123],failure('55P03')))
    result=check.cleanup_database(BASE,NAME,OWNED,factory)
    assert result['status']=='failed_DatabaseError'
    assert [row['error_code'] for row in result['attempts']]==['57014','55P03']
    assert len(factory.calls)==2 and all(engine.disposed for engine in factory.engines)


@pytest.mark.parametrize(('url','name','owned'),[
    (BASE.replace('127.0.0.1','example.com'),NAME,OWNED),
    (BASE.replace('/postgres','/business'),NAME,OWNED),
    (BASE+'?options=-c%20statement_timeout=0',NAME,OWNED),
    (BASE,'postgres',{'postgres':123}),
    (BASE,'backup_restore_'+'b'*32,OWNED),
    (BASE,NAME,{NAME:True}),
])
def test_arbitrary_targets_and_unknown_ownership_never_create_engine(url,name,owned):
    factory=Factory()
    with pytest.raises(ValueError):check.cleanup_database(url,name,owned,factory)
    assert factory.calls==[]


def test_report_records_cleanup_attempts_and_failure_even_if_restore_verified(monkeypatch,tmp_path,capsys):
    bin_path=tmp_path/'bin';bin_path.mkdir()
    for name in (('pg_dump.exe','pg_restore.exe') if check.os.name=='nt' else ('pg_dump','pg_restore')):(bin_path/name).write_bytes(b'fake')
    monkeypatch.setattr(check,'ROOT',tmp_path)
    oids={};engines=[]
    class Admin(Connection):
        def scalar(self,sql,params=None):
            if str(sql)=='SHOW server_version':return 'synthetic'
            return oids.get(params['name'])
        def execute(self,sql,params=None):
            sql=str(sql)
            if sql.startswith('CREATE'):oids[sql.split('"')[1]]=len(oids)+1
            elif sql.startswith('DROP'):raise failure('57014')
    def factory(_url,**kwargs):
        engine=Engine(Admin([]));engines.append((engine,kwargs));return engine
    monkeypatch.setattr(check,'create_engine',factory)
    monkeypatch.setattr(check,'migrate',lambda _engine:None)
    monkeypatch.setattr(check,'fixtures',lambda _engine:None)
    monkeypatch.setattr(check,'snapshot',lambda _engine:('synthetic-head',{'skus':[
        {'tenant_id':'restore_fixture','code':'RESTORE-002','price':Decimal('490.00')},
        {'tenant_id':'restore_fixture','code':'RESTORE-001','price':Decimal('999999999999.99')}]}))
    monkeypatch.setattr(check,'verify_guards',lambda _engine:20)
    monkeypatch.setattr(check,'inspect',lambda _conn:SimpleNamespace(get_table_names=lambda:[]))
    def cli(_exe,args,_env):
        if args==['--version']:return 'pg_dump (PostgreSQL) 18.0'
        if '--file' in args:check.Path(args[args.index('--file')+1]).write_bytes(b'synthetic dump')
        return ''
    monkeypatch.setattr(check,'run_cli',cli)
    assert check.execute_check(BASE,bin_path)==1
    report=json.loads(next((tmp_path/'artifacts/backups').glob('*.json')).read_text(encoding='utf-8'))
    assert report['status']=='failed' and report['decimal_verified'] and report['head']=='synthetic-head'
    assert len(report['cleanup_attempts'])==2
    for name,attempts in report['cleanup_attempts'].items():
        assert report['cleanup'][name]=='failed_DatabaseError'
        assert [row['error_code'] for row in attempts]==['57014','57014']
        assert [row['statement_timeout_ms'] for row in attempts]==[30000,60000]
    assert 'must-not-log' not in json.dumps(report) and 'must-not-log' not in capsys.readouterr().out
    assert all(engine.disposed for engine,_kwargs in engines)
