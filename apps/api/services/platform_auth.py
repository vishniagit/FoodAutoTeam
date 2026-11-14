"""Failed-login budgets shared by all API processes, without plaintext login/IP."""
from datetime import timedelta
from hashlib import sha256
from ipaddress import ip_address
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from ..platform_models import PlatformLoginAttempt as Attempt
from ..models import now
from .audit import log
from . import local_auth

WINDOW = timedelta(minutes=15)
LOGIN_LIMIT = 5
IP_LIMIT = 30


def buckets(login, ip):
    try:
        normalized = local_auth.normalize_login(login)
    except ValueError:
        normalized = ''
    try:
        address = ip_address(ip)
        address = getattr(address, 'ipv4_mapped', None) or address
        ip, loopback = str(address), address.is_loopback
    except ValueError:
        loopback = False
    return (sha256(('login:' + normalized).encode()).hexdigest(),
            sha256(('ip:' + ip).encode()).hexdigest(), loopback)


def lock_buckets(db, login_hash, ip_hash, loopback):
    # Keep the locks from the budget check through password verification and
    # failure recording (or successful session commit). Loopback is a proxy,
    # so unrelated logins do not share an IP lock or an IP failure budget.
    if db.bind.dialect.name == 'postgresql':
        keys = [login_hash] if loopback else [login_hash, ip_hash]
        for key in sorted(keys):
            db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': int.from_bytes(bytes.fromhex(key)[:8], 'big', signed=True)})
    elif db.bind.dialect.name == 'sqlite' and not db.in_transaction():
        db.execute(text('BEGIN IMMEDIATE'))


def bucket_full(db, column, key, limit):
    count = db.scalar(select(func.count()).select_from(Attempt).where(column == key, Attempt.created_at > now() - WINDOW))
    return count >= limit


def limit_error():
    return HTTPException(429, 'Слишком много неудачных попыток входа; повторите через 15 минут', headers={'Retry-After': '900'})


def check_bucket(db, column, key, limit):
    if bucket_full(db, column, key, limit):
        db.rollback()
        raise limit_error()


def record_failure(db, login_hash, ip_hash, loopback):
    """Called only after a 401, with the applicable bucket locks still held."""
    check_bucket(db, Attempt.login_hash, login_hash, LOGIN_LIMIT)
    ip_limited = not loopback and bucket_full(db, Attempt.ip_hash, ip_hash, IP_LIMIT)
    instant = now()
    db.execute(delete(Attempt).where(Attempt.created_at < instant - WINDOW))
    db.add(Attempt(id=str(uuid4()), login_hash=login_hash, ip_hash=ip_hash, created_at=instant))
    log(db, {'tenant_id': '__auth__', 'id': 'anonymous'}, 'auth.local.attempt', {})
    # A rejected HTTP request must not roll back its failure budget or audit.
    db.commit()
    if ip_limited:
        # The password was checked to allow valid logins past a full IP bucket.
        # Still charge this failure to its login, preventing unlimited guesses
        # against the same account once the shared IP budget is exhausted.
        raise limit_error()


def record_attempt(db, login, ip):
    """Record a known failed authentication; successful logins must not call this."""
    keys = buckets(login, ip)
    lock_buckets(db, *keys)
    record_failure(db, *keys)


def login(db, username, password, ip, previous_cookie=None):
    keys = buckets(username, ip)
    lock_buckets(db, *keys)
    # A locked login remains locked even with a correct password. The shared
    # external IP budget is checked only on failure: other people's mistakes
    # must not prevent a valid, otherwise unlocked account from signing in.
    check_bucket(db, Attempt.login_hash, keys[0], LOGIN_LIMIT)
    try:
        return local_auth.login(db, username, password, previous_cookie)
    except HTTPException as error:
        if error.status_code == 401:
            record_failure(db, *keys)
        else:
            db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
