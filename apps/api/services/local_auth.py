"""Personal account credentials. No passwords or setup secrets enter audit data."""
import hashlib
import hmac
import re
import secrets
from threading import BoundedSemaphore
from functools import wraps
from datetime import timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import delete, select, update
from ..local_account_models import LocalAccount
from ..models import DemoSession, OIDCSession, now
from .audit import log

ITERATIONS = 600_000
SESSION_TTL = 8 * 60 * 60
MAX_ACTIVE_SESSIONS = 8
_KDF_SLOTS = BoundedSemaphore(2)


def bounded_kdf(method):
    @wraps(method)
    def wrapped(*args, **kwargs):
        if not _KDF_SLOTS.acquire(blocking=False):
            raise HTTPException(429, 'Вход занят; повторите через несколько секунд', headers={'Retry-After': '2'})
        try:
            return method(*args, **kwargs)
        finally:
            _KDF_SLOTS.release()
    return wrapped


LOGIN_ERROR = 'Неверный логин или пароль'
SETUP_ERROR = 'Ссылка настройки недействительна или уже использована'


def normalize_login(login):
    value = login.strip().lower() if isinstance(login, str) else ''
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{2,79}', value):
        raise ValueError('Логин должен содержать 3–80 латинских букв, цифр, точек, дефисов или подчёркиваний')
    return value


@bounded_kdf
def hash_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise HTTPException(400, 'Пароль должен содержать от 12 до 256 символов')
    try:
        password_bytes = password.encode()
    except UnicodeEncodeError:
        raise HTTPException(400, 'Пароль содержит неподдерживаемые символы') from None
    salt = secrets.token_bytes(32)
    digest = hashlib.pbkdf2_hmac('sha256', password_bytes, salt, ITERATIONS)
    return f'pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}'


@bounded_kdf
def verify_password(password, encoded):
    # An unknown login spends the same bounded KDF work as a known account.
    dummy = f'pbkdf2_sha256${ITERATIONS}$' + '00' * 32 + '$' + '00' * 32
    try:
        method, count, salt, expected = (encoded or dummy).split('$')
        if method != 'pbkdf2_sha256' or int(count) != ITERATIONS or len(salt) != 64 or len(expected) != 64:
            encoded = None
            method, count, salt, expected = dummy.split('$')
        calculated = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), int(count)).hex()
        return hmac.compare_digest(calculated, expected) and encoded is not None
    except (ValueError, TypeError, UnicodeEncodeError):
        return False


def identity(account):
    return {'id': 'local:' + account.id, 'tenant_id': account.tenant_id, 'roles': list(account.roles), 'demo': False}


def issue_session(db, account, previous_cookie=None):
    if previous_cookie:
        previous = hashlib.sha256(previous_cookie.encode()).hexdigest()
        db.execute(delete(OIDCSession).where(OIDCSession.token_hash == previous))
        db.execute(delete(DemoSession).where(DemoSession.token_hash == previous))
    user = identity(account)
    # Callers hold the account/team lock through pruning and session commit.
    live = list(db.scalars(select(OIDCSession).where(
        OIDCSession.tenant_id == user['tenant_id'], OIDCSession.subject == user['id'],
        OIDCSession.expires_at > now()).order_by(OIDCSession.expires_at.desc(), OIDCSession.token_hash.desc())))
    for session in live[MAX_ACTIVE_SESSIONS-1:]:
        db.delete(session)
    db.execute(delete(OIDCSession).where(OIDCSession.tenant_id == user['tenant_id'],
        OIDCSession.subject == user['id'], OIDCSession.expires_at <= now()), execution_options={'synchronize_session': False})
    token = secrets.token_urlsafe(32)
    db.add(OIDCSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), subject=user['id'],
                       tenant_id=user['tenant_id'], roles=user['roles'], expires_at=now()+timedelta(seconds=SESSION_TTL)))
    log(db, user, 'auth.local.login', {})
    return token


def setup(db, token, password, previous_cookie=None):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,100}', token):
        raise HTTPException(400, SETUP_ERROR)
    fingerprint = hashlib.sha256(token.encode()).hexdigest()
    account = db.scalar(select(LocalAccount).where(LocalAccount.setup_token_hash == fingerprint, LocalAccount.active.is_(True)))
    if not account or account.password_hash is not None or account.setup_expires_at is None or account.setup_expires_at.replace(tzinfo=timezone.utc) <= now():
        raise HTTPException(400, SETUP_ERROR)
    encoded = hash_password(password)
    from .team_assignment import lock_team, assign_open
    lock_team(db, account.tenant_id)
    claimed = db.execute(update(LocalAccount).where(LocalAccount.id == account.id,
        LocalAccount.tenant_id == account.tenant_id, LocalAccount.version == account.version,
        LocalAccount.active.is_(True), LocalAccount.password_hash.is_(None),
        LocalAccount.setup_token_hash == fingerprint, LocalAccount.setup_expires_at > now()).values(
            password_hash=encoded, setup_token_hash=None, setup_expires_at=None,
            version=account.version+1, updated_at=now()), execution_options={'synchronize_session': False})
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(400, SETUP_ERROR)
    db.refresh(account)
    assign_open(db, identity(account))
    log(db, identity(account), 'auth.local.password_set', {})
    session = issue_session(db, account, previous_cookie)
    db.commit()
    return session


def login(db, username, password, previous_cookie=None):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise HTTPException(401, LOGIN_ERROR)
    try:
        username = normalize_login(username)
    except ValueError:
        username = ''
    account = db.scalar(select(LocalAccount).where(LocalAccount.login == username))
    valid = verify_password(password, account.password_hash if account else None)
    if not account or not account.active or not valid:
        raise HTTPException(401, LOGIN_ERROR)
    # Password resets, role edits and logins share the team lock. A slow KDF
    # must not issue a fresh session using credentials revoked in the meantime.
    encoded = account.password_hash
    from .team_assignment import lock_team
    lock_team(db, account.tenant_id)
    db.refresh(account, with_for_update=True)
    if not account.active or account.password_hash != encoded:
        raise HTTPException(401, LOGIN_ERROR)
    token = issue_session(db, account, previous_cookie)
    db.commit()
    return token
