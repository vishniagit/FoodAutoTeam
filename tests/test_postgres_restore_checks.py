import subprocess
from pathlib import Path
import pytest
from scripts.check_postgres_restore import test_url as validated_url,checked_database,checked_database_oid,cli_environment,run_cli

BASE='postgresql+psycopg://fixture:synthetic@127.0.0.1:55432/postgres'

@pytest.mark.parametrize('value',[None,BASE.replace('127.0.0.1','example.com'),BASE.replace('127.0.0.1','localhost'),BASE.replace('/postgres','/business'),BASE+'?host=example.com',BASE.replace('55432','543'),BASE.replace('postgresql+psycopg','sqlite')])
def test_refuses_remote_existing_business_and_query_overrides(value):
    with pytest.raises(Exception):validated_url(value)

def test_control_url_requires_explicit_literal_loopback():
    url=validated_url(BASE)
    assert url.host=='127.0.0.1' and url.database=='postgres'

def test_cleanup_names_must_be_generated_and_owned_by_this_run():
    name='backup_source_'+'a'*32
    assert checked_database(name,{name:123})==name
    for wrong in ['postgres','slimteam','backup_source_bad','backup_restore_'+'b'*32]:
        with pytest.raises(ValueError):checked_database(wrong,{name:123})

def test_cleanup_refuses_same_name_replaced_with_new_database_oid():
    name='backup_restore_'+'b'*32
    checked_database_oid(name,{name:123},123)
    with pytest.raises(RuntimeError):checked_database_oid(name,{name:123},456)

def test_cli_environment_excludes_inherited_connection_overrides(monkeypatch):
    for key in ('PGHOST','PGSERVICE','PGOPTIONS','DATABASE_URL','REAL_SECRET'):monkeypatch.setenv(key,'untrusted')
    env=cli_environment('synthetic')
    assert env['PGPASSWORD']=='synthetic' and env['PGCONNECT_TIMEOUT']=='5'
    assert not {'PGHOST','PGSERVICE','PGOPTIONS','DATABASE_URL','REAL_SECRET'}&set(env)

def test_cli_no_password_in_args_and_no_failure_stderr_exposure(monkeypatch):
    secret='fixture-'+str(123456789)
    captured={}
    def mock(args,**options):
        captured.update(args=args,options=options)
        return subprocess.CompletedProcess(args,1,stdout=secret,stderr=secret)
    monkeypatch.setattr(subprocess,'run',mock)
    with pytest.raises(RuntimeError) as error:run_cli(Path('synthetic-pg-dump.exe'),['--dbname','owned'],cli_environment(secret))
    assert secret not in str(error.value) and secret not in str(captured['args'])
    assert captured['options']['env']['PGPASSWORD']==secret and captured['options']['timeout']==60
