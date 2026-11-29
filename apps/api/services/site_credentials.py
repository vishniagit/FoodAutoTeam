"""Authentication, cache, and buffered usage for the site API."""
import hashlib
import hmac
import logging
import re
import secrets
import string
import time
from collections import OrderedDict, defaultdict
from ipaddress import ip_address, ip_network
from threading import Lock
from urllib.parse import urlsplit

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..models import now
from ..site_models import ApiClient, ApiClientUsage
from .marketplace_work import instant
from .published_media import PublicMediaLimiter
from .site_api import BROWSER_SCOPES, SCOPES, SiteError

LOGGER = logging.getLogger(__name__)
DEFAULT_ORIGINS = ('https://slimteam.ru', 'https://www.slimteam.ru', 'https://*.tilda.ws')
DEFAULT_RATES = {'browser': 600, 'server': 120, 'feed': 30}
PREFIXES = {'browser': 'stp_', 'server': 'sts_', 'feed': 'stf_'}
KEY = re.compile(r'st[psf]_[0-9a-zA-Z]{40}')
FEED_SCOPES = {'nomenclature', 'prices', 'fulfillment'}
ORIGIN_HOST = re.compile(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?')


def option_origin(value, *, wildcard=False):
    if wildcard and value == DEFAULT_ORIGINS[-1]:
        return value
    if not value or len(value) > 250 or any(c.isspace() for c in value):
        return ''
    try:
        part = urlsplit(value)
        host = part.hostname
        local = host in ('127.0.0.1', 'localhost')
        valid = (host and ORIGIN_HOST.fullmatch(host) and '..' not in host and
                 (part.scheme == 'https' or part.scheme == 'http' and local) and not (part.path or part.query or part.fragment))
        expected = host + (f':{part.port}' if part.port is not None else '') if valid else ''
        if valid and part.netloc == expected and value == f'{part.scheme}://{expected}':
            return value
    except ValueError:
        pass
    return ''


def origin_allowed(value, allowed):
    origin = option_origin(value)
    if not origin:
        return False
    if origin in allowed:
        return True
    part = urlsplit(origin)
    return bool(DEFAULT_ORIGINS[-1] in allowed and part.scheme == 'https' and part.port is None and
                part.hostname.endswith('.tilda.ws') and all(label and not label.startswith('-') and not label.endswith('-')
                    for label in part.hostname.split('.')))


def hash_key(secret):
    return hashlib.sha256(secret.encode('ascii')).hexdigest()


def new_key(kind):
    return PREFIXES[kind] + ''.join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(40))


def config(kind, scopes, origins, rate, allowed_ips=()):
    if any(scope not in SCOPES for scope in scopes) or kind == 'browser' and set(scopes) - BROWSER_SCOPES:
        raise SiteError(422, 'invalid_scope', 'Номенклатура и точные остатки недоступны ключу для сайта')
    if kind == 'feed' and set(scopes) - FEED_SCOPES:
        raise SiteError(422, 'invalid_scope', 'Ключу фида доступны номенклатура, цены и остатки фулфилмента')
    origins = DEFAULT_ORIGINS if origins is None and kind == 'browser' else origins or ()
    if kind != 'browser' and origins:
        raise SiteError(422, 'invalid_origin', 'Адреса сайтов задаются только для браузерного ключа')
    if any(not option_origin(origin, wildcard=True) for origin in origins):
        raise SiteError(422, 'invalid_origin', 'Введите адрес сайта со схемой, без пути, например https://slimteam.ru')
    if kind == 'browser' and allowed_ips:
        raise SiteError(422, 'invalid_ip', 'Ограничение по IP доступно для серверных ключей и фидов')
    try:
        ips = []
        for raw in allowed_ips:
            value = raw.strip()
            if '%' in value:
                raise ValueError
            ips.append(str(ip_network(value, strict=False) if '/' in value else ip_address(value)))
    except ValueError:
        raise SiteError(422, 'invalid_ip', 'Укажите IP-адрес или подсеть CIDR') from None
    return {'scopes': list(dict.fromkeys(scopes)), 'origins': list(dict.fromkeys(origins)),
            'allowed_ips': list(dict.fromkeys(ips)),
            'rate_per_minute': rate if rate is not None else DEFAULT_RATES[kind]}


def peer(request):
    # ASGI's peer already reflects proxy headers from Uvicorn's trusted proxies.
    return request.client.host if request.client else 'unknown'


def authorize(client, *, scope, feed, address):
    if client.kind == 'feed' and not feed:
        raise SiteError(403, 'feed_only', 'Этот ключ работает только для фидов')
    if feed and client.kind == 'browser':
        raise SiteError(403, 'scope_required', 'Для фидов нужен ключ выгрузки или серверный ключ')
    if client.kind in ('server', 'feed') and client.allowed_ips:
        try:
            ip = ip_address(address)
            mapped = getattr(ip, 'ipv4_mapped', None)
            networks = [ip_network(value) for value in client.allowed_ips]
            allowed = any(ip in network or mapped is not None and mapped in network for network in networks)
        except ValueError:
            allowed = False
        if not allowed:
            raise SiteError(403, 'ip_denied', 'Адрес не разрешён для этого ключа')
    valid_scopes = BROWSER_SCOPES if client.kind == 'browser' else FEED_SCOPES if client.kind == 'feed' else SCOPES
    if scope not in client.scopes or scope not in valid_scopes:
        raise SiteError(403, 'scope_required', f'Ключу не выдан раздел «{SCOPES[scope]}»')


def unauthorized():
    return SiteError(401, 'unauthorized', 'Нужен действующий ключ API')


def authenticate(db, *, header=None, query=None, tenant=None, at=None):
    at = at or now()
    if query and query.startswith('sts_'):
        LOGGER.warning('Секретный ключ передан в адресе')
        raise unauthorized()
    if header and query or not KEY.fullmatch(secret := header or query or ''):
        raise unauthorized()
    digest = hash_key(secret)
    matches = select(ApiClient).where(ApiClient.key_prefix == secret[:12])
    if tenant is not None:
        matches = matches.where(ApiClient.tenant_id == tenant)
    client = None
    for row in db.scalars(matches):
        if hmac.compare_digest(row.key_hash, digest):
            client = row
    if client is None or client.revoked_at or (client.expires_at and instant(client.expires_at) <= at):
        raise unauthorized()
    prefix = PREFIXES.get(client.kind)
    if prefix is None or not secret.startswith(prefix):
        raise unauthorized()
    return client


def preflight_allowed(db, origin):
    return any(origin_allowed(origin, origins) for origins in db.scalars(select(ApiClient.origins).where(
        ApiClient.kind == 'browser', ApiClient.revoked_at.is_(None),
        or_(ApiClient.expires_at.is_(None), ApiClient.expires_at > now()))))


class ResponseCache:
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = Lock()
        self.generation = 0

    def invalidate(self, tenant):
        with self.lock:
            self.generation += 1
            self.entries = OrderedDict((k, v) for k, v in self.entries.items() if k[0] != tenant)

    def get(self, key):
        with self.lock:
            cached = self.entries.pop(key, None)
            if cached and cached[0] > now():
                self.entries[key] = cached
                return self.generation, cached[1]
            return self.generation, None

    def put(self, key, generation, deadline, value):
        with self.lock:
            if self.generation == generation and deadline > now() and len(value[0]) <= 1_000_000:
                self.entries[key] = (deadline, value)
                self.entries.move_to_end(key)
                if len(self.entries) > 128:
                    self.entries.popitem(last=False)


CACHE = ResponseCache()


class Usage:
    def __init__(self):
        self.pending = {}
        self.lock = Lock()

    def record(self, identity, status):
        current = now()
        with self.lock:
            start, _, days = self.pending.setdefault(identity, (time.monotonic(), current, defaultdict(lambda: [0, 0, 0])))
            self.pending[identity] = start, current, days
            counts = days[current.date()]
            counts[0] += 1
            counts[1] += status >= 400
            counts[2] += status in (401, 403, 405, 429)

    def flush(self, engine, *, final=False):
        at = time.monotonic()
        with self.lock:
            due = {k: self.pending.pop(k) for k in list(self.pending) if final or at - self.pending[k][0] >= 60}
        if not due:
            return
        try:
            with Session(engine) as db, db.begin():
                insert = sqlite_insert if engine.dialect.name == 'sqlite' else pg_insert
                for client_id, (_, last, days) in sorted(due.items()):
                    db.execute(update(ApiClient).where(ApiClient.id == client_id,
                        or_(ApiClient.last_used_at.is_(None), ApiClient.last_used_at < last)).values(
                            last_used_at=last, updated_at=ApiClient.updated_at))
                    for day, (requests, errors, rejected) in sorted(days.items()):
                        usage = ApiClientUsage
                        stmt = insert(usage).values(client_id=client_id, day=day, requests=requests,
                                                    errors=errors, rejected=rejected)
                        db.execute(stmt.on_conflict_do_update(index_elements=[usage.client_id, usage.day], set_={
                            field: getattr(usage, field) + getattr(stmt.excluded, field)
                            for field in ('requests', 'errors', 'rejected')}))
        except Exception:
            LOGGER.warning('Не удалось записать статистику сайта')
            with self.lock:
                for client_id, (_, last, days) in due.items():
                    _, latest, current = self.pending.setdefault(client_id, (at, last, defaultdict(lambda: [0, 0, 0])))
                    for day, counts in days.items():
                        for index, count in enumerate(counts):
                            current[day][index] += count
                    self.pending[client_id] = at, max(latest, last), current


class PublicSiteState:
    def __init__(self):
        self.ip = PublicMediaLimiter(limit=1200)
        self.clients = PublicMediaLimiter()
        self.usage = Usage()
