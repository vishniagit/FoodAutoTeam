#!/usr/bin/env python3
"""Offline only: create a pending admin and write its setup link to a 0600 file.

DATABASE_URL must be supplied by the deployment operator. Nothing is changed
without --apply. No token or password is printed. Existing passwords cannot be
reset by this command. A rerun may rotate an unused pending setup invitation.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
from datetime import timedelta
from urllib.parse import urlsplit
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.database import require_current_schema
from apps.api.local_account_models import LocalAccount
from apps.api.models import now
from apps.api.opex_models import CashPayrollGrant
from apps.api.services.audit import log
from apps.api.services.local_auth import identity, normalize_login


def provision(db, *, login, tenant, hours, payroll=False):
    """Return the raw invitation only to the offline caller, before commit."""
    login = normalize_login(login)
    account = db.scalar(select(LocalAccount).where(LocalAccount.login == login).with_for_update())
    if account and (account.tenant_id != tenant or account.password_hash is not None or not account.active or 'admin' not in account.roles):
        raise ValueError('Существующую настроенную или отключённую учётную запись эта команда не изменяет')
    if not account:
        account = LocalAccount(tenant_id=tenant, login=login, roles=['admin'])
        db.add(account)
        db.flush()
    token = secrets.token_urlsafe(32)
    expires = now() + timedelta(hours=hours)
    account.setup_token_hash = hashlib.sha256(token.encode()).hexdigest()
    account.setup_expires_at = expires
    account.version += 1
    user = identity(account)
    if payroll:
        fingerprint = hashlib.sha256(user['id'].encode()).hexdigest()
        exists = db.scalar(select(CashPayrollGrant).where(CashPayrollGrant.tenant_id == tenant, CashPayrollGrant.subject_hash == fingerprint))
        if not exists:
            db.add(CashPayrollGrant(tenant_id=tenant, subject_hash=fingerprint, source_ref='offline personal administrator provisioning'))
    log(db, {'id': 'system:local-provision', 'tenant_id': tenant}, 'auth.local.provisioned',
        {'account_id': account.id, 'login': login, 'expires_at': expires.isoformat(), 'payroll_grant': payroll})
    return {'token': token, 'expires_at': expires.isoformat(), 'login': login, 'subject': user['id']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--login', default='administrator')
    parser.add_argument('--tenant', default='demo')
    parser.add_argument('--hours', type=int, default=24)
    parser.add_argument('--web-origin', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--grant-payroll', action='store_true')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        login = normalize_login(args.login)
        origin = urlsplit(args.web_origin)
        if origin.scheme not in ('https', 'http') or not origin.netloc or origin.username or origin.password or origin.query or origin.fragment or origin.path not in ('', '/'):
            raise ValueError('Укажите адрес сайта без пути и параметров')
        if origin.scheme != 'https' and origin.hostname not in ('127.0.0.1', 'localhost'):
            raise ValueError('Для публичного сайта требуется HTTPS')
        if not 1 <= args.hours <= 72 or not args.tenant.strip() or len(args.tenant) > 100:
            raise ValueError('Срок ссылки — 1–72 часа; укажите организацию')
        if not args.apply:
            print(json.dumps({'apply': False, 'login': login, 'tenant': args.tenant, 'payroll_grant': args.grant_payroll, 'setup_link_written': False}))
            return
        database_url = os.environ.get('DATABASE_URL')
        if not database_url:
            raise ValueError('Для применения задайте DATABASE_URL в окружении')
        engine = create_engine(database_url)
        require_current_schema(engine)
        # Exclusive creation prevents replacing a secret file or following a symlink.
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'w') as output, Session(engine) as db:
                invitation = provision(db, login=login, tenant=args.tenant, hours=args.hours, payroll=args.grant_payroll)
                payload = {key: invitation[key] for key in ('login', 'expires_at', 'subject')}
                payload['url'] = args.web_origin.rstrip('/') + '/login#setup=' + invitation['token']
                output.write(json.dumps(payload, ensure_ascii=False) + '\n')
                output.flush()
                os.fsync(output.fileno())
                db.commit()
        except BaseException:
            args.output.unlink(missing_ok=True)
            raise
        print(json.dumps({'apply': True, 'login': login, 'setup_link_written': True, 'output': str(args.output)}))
    except (ValueError, FileExistsError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
