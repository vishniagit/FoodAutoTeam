"""Short links resolve only to marketplace offers already recorded locally."""
import ipaddress
import logging
import os
import re
import secrets
from datetime import timedelta, timezone
from hashlib import sha256
from threading import Lock
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..marketing_models import ShortLink, ShortLinkClick, ShortLinkDay
from ..marketplace_work_models import MarketplaceAccount, MarketplaceOffer
from ..models import SKU, now
from .audit import log
from .cash_ledger import ledger_lock
from .marketplace_work import account_key

MOSCOW = ZoneInfo('Europe/Moscow')
PROVIDERS = ('wb', 'ozon')
PROVIDER_NAMES = {'wb': 'WB', 'ozon': 'Ozon'}
ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'
CODE = re.compile(f'[{ALPHABET}]{{6,8}}')
CARD_ID = re.compile(r'[0-9]{1,120}')
BOT = re.compile(r'bot|crawl|spider|preview|telegram|whatsapp|vkontakte|vkshare|^vk[/ ]|slack|facebook|facebot|twitter|google|yandex|curl', re.I)
MOBILE = re.compile(r'mobile|iphone|android|windows phone', re.I)
TABLET = re.compile(r'ipad|tablet|android(?!.*mobile)', re.I)
LOGGER = logging.getLogger(__name__)
_salt_lock = Lock()
_salt_day = None
_salt_value = b''


def today():
    return now().astimezone(MOSCOW).date()


def local_day(dt):
    return dt.replace(tzinfo=dt.tzinfo or timezone.utc).astimezone(MOSCOW).date()


def sku_query(tenant):
    return select(SKU).where(SKU.tenant_id == tenant, SKU.is_component.is_(False))


def link_base(fallback):
    for candidate in (os.getenv('PUBLIC_SHORT_BASE_URL'), os.getenv('PUBLIC_MEDIA_BASE_URL'), fallback):
        if not candidate:
            continue
        try:
            parsed = urlsplit(candidate.strip())
        except ValueError:
            continue
        if parsed.scheme in ('http', 'https') and parsed.hostname and parsed.username is None and parsed.password is None:
            return f'{parsed.scheme}://{parsed.netloc}'
    return ''


def link_url(base, row):
    return f'{base}/go/{row.code}'


def targets(db, tenant, sku_ids=None):
    accounts = select(MarketplaceAccount).where(MarketplaceAccount.tenant_id == tenant,
        MarketplaceAccount.provider.in_(PROVIDERS)).order_by(MarketplaceAccount.id)
    by_provider = {}
    for account in db.scalars(accounts):
        by_provider.setdefault(account.provider, []).append(account)
    selected = {}
    for provider, options in by_provider.items():
        active = next((a for a in options if a.account_key == account_key(provider)), None)
        if active is None and len(options) == 1:
            active = options[0]
        if active:
            selected[active.id] = provider
    offer = MarketplaceOffer
    query = select(offer.sku_id, offer.account_id, offer.external_sku).where(
        offer.tenant_id == tenant, offer.account_id.in_(selected), offer.sku_id.is_not(None)).order_by(
            offer.confirmed_by.is_not(None).desc(), offer.external_sku, offer.id)
    if sku_ids is not None:
        query = query.where(offer.sku_id.in_(sku_ids))
    result = {}
    for sku_id, account_id, external in db.execute(query):
        if not CARD_ID.fullmatch(external):
            continue
        provider = selected[account_id]
        url = (f'https://www.wildberries.ru/catalog/{external}/detail.aspx' if provider == 'wb'
               else f'https://www.ozon.ru/product/{external}/')
        result.setdefault((sku_id, provider), (external, url))
    return result


def missing_reason(provider):
    return f'нет связи с карточкой {PROVIDER_NAMES[provider]}'


def transaction_lock(db, tenant):
    if db.get_bind().dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'), {'key': 'marketing:'+tenant})
    else:
        ledger_lock(db, tenant)


def create(db, user, sku_id, provider, target, *, placement_id=None, label='', auto=False):
    external, url = target
    for _ in range(8):
        code = ''.join(secrets.choice(ALPHABET) for _ in range(8))
        try:
            with db.begin_nested():
                row = ShortLink(tenant_id=user['tenant_id'], sku_id=sku_id, provider=provider, external_sku=external,
                    target_url=url, placement_id=placement_id, label=label, auto=auto, active=True, created_by=user['id'],
                    code=code)
                db.add(row)
                db.flush()
            break
        except IntegrityError:
            if not db.scalar(select(ShortLink.id).where(ShortLink.code == code)):
                raise
    else:
        raise HTTPException(503, 'Не удалось выделить код ссылки')
    log(db, user, 'marketing.link_created', {'id': row.id, 'auto': auto, 'placement_id': placement_id})
    return row


def set_active(db, user, row, active):
    if row.active != active:
        row.active = active
        row.version += 1
        log(db, user, 'marketing.link_activated' if active else 'marketing.link_deactivated',
            {'id': row.id, 'version': row.version})


def sync_placement(db, user, placement, items):
    tenant = user['tenant_id']
    rows = {(r.sku_id, r.provider): r for r in db.scalars(select(ShortLink).where(
        ShortLink.tenant_id == tenant, ShortLink.placement_id == placement.id, ShortLink.auto.is_(True)))}
    wanted = {(item.sku_id, provider) for item in items for provider in item.providers} if placement.status != 'cancelled' else set()
    for key, row in rows.items():
        set_active(db, user, row, key in wanted and not row.deactivated_by_user)
    missing = wanted - rows.keys()
    for (sku_id, provider), target in targets(db, tenant, {key[0] for key in missing}).items() if missing else ():
        if (sku_id, provider) in missing:
            create(db, user, sku_id, provider, target, placement_id=placement.id, auto=True)


def generate_catalog(db, user):
    tenant = user['tenant_id']
    active = set(db.scalars(sku_query(tenant).with_only_columns(SKU.id).where(SKU.status == 'active')))
    targets_by_sku = targets(db, tenant)
    existing = set(db.execute(select(ShortLink.sku_id, ShortLink.provider).where(
        ShortLink.tenant_id == tenant, ShortLink.placement_id.is_(None), ShortLink.auto.is_(True))))
    created = 0
    for (sku_id, provider), target in targets_by_sku.items():
        if sku_id in active and (sku_id, provider) not in existing:
            create(db, user, sku_id, provider, target, auto=True)
            created += 1
    return {'created': created, 'missing': [{'sku_id': sku, 'provider': provider, 'reason': missing_reason(provider)}
        for sku in sorted(active) for provider in PROVIDERS if (sku, provider) not in targets_by_sku]}


def query_links(tenant):
    return select(ShortLink).where(ShortLink.tenant_id == tenant)


def stats(db, ids, day):
    month = day - timedelta(days=29)
    week = day - timedelta(days=6)
    d = ShortLinkDay
    result = {}
    rows = db.execute(select(d.link_id, func.sum(d.clicks), func.sum(d.unique_visitors), func.max(d.last_click_at),
        func.sum(d.clicks).filter(d.day >= month), func.sum(d.clicks).filter(d.day >= week),
        func.sum(d.unique_visitors).filter(d.day >= month)).where(d.link_id.in_(ids), d.day <= day).group_by(d.link_id))
    for identity, total, unique, last, clicks30, clicks7, unique30 in rows:
        result[identity] = {'clicks': total, 'unique_visitors': unique, 'last_click_at': last,
                            'clicks_30': clicks30 or 0, 'clicks_7': clicks7 or 0, 'unique_30': unique30 or 0}
    return result


def views(db, rows, base):
    if not rows:
        return []
    tenant = rows[0].tenant_id
    metrics = stats(db, [row.id for row in rows], today())
    skus = dict(db.execute(sku_query(tenant).with_only_columns(SKU.id, SKU.name).where(
        SKU.id.in_({row.sku_id for row in rows}))).all())
    return [{**{key: getattr(row, key) for key in (
                'id', 'code', 'provider', 'sku_id', 'placement_id', 'label', 'auto', 'active', 'version', 'created_at')},
             'url': link_url(base, row), 'sku_name': skus.get(row.sku_id),
             'clicks': 0, 'unique_visitors': 0, 'last_click_at': None, 'clicks_30': 0, 'clicks_7': 0,
             'unique_30': 0, **metrics.get(row.id, {})} for row in rows]


def daily(db, query, since, until):
    link_ids = query.with_only_columns(ShortLink.id)
    d = ShortLinkDay
    return [{'day': day, 'clicks': clicks, 'unique_visitors': unique, 'bot_clicks': bots}
        for day, clicks, unique, bots in db.execute(select(d.day, func.sum(d.clicks), func.sum(d.unique_visitors),
            func.sum(d.bot_clicks)).where(d.link_id.in_(link_ids), d.day.between(since, until)).group_by(d.day).order_by(d.day))]


def public_target(db, code):
    if not CODE.fullmatch(code):
        return None
    return db.execute(select(ShortLink.id, ShortLink.tenant_id, ShortLink.target_url).where(
        ShortLink.code == code, ShortLink.active.is_(True))).one_or_none()


def visitor_hash(day, peer, agent):
    global _salt_day, _salt_value
    with _salt_lock:
        if _salt_day != day:
            _salt_day, _salt_value = day, secrets.token_bytes(32)
        salt = _salt_value
    return sha256(salt + peer.encode() + b'\0' + agent.encode()).hexdigest()


def referrer_host(value):
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        if parsed.scheme not in ('http', 'https') or not host:
            return None
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return host[:253] if re.fullmatch(r'[\w.-]+', host) else None
    except ValueError:
        pass
    return None


def record_click(engine, link_id, tenant, at, visitor, host, device, is_bot):
    day = local_day(at)
    with Session(engine) as db, db.begin():
        if engine.dialect.name == 'sqlite':
            ledger_lock(db, tenant)
        # Serialize the aggregate and the uniqueness check for the same link.
        db.execute(select(ShortLink.id).where(and_(ShortLink.id == link_id, ShortLink.tenant_id == tenant)).with_for_update()).one()
        aggregate = db.get(ShortLinkDay, (link_id, day))
        if aggregate is None:
            aggregate = ShortLinkDay(link_id=link_id, day=day, clicks=0, unique_visitors=0, bot_clicks=0)
            db.add(aggregate)
        if is_bot:
            aggregate.bot_clicks += 1
        else:
            prior = db.scalar(select(ShortLinkClick.id).where(ShortLinkClick.link_id == link_id, ShortLinkClick.day == day,
                ShortLinkClick.visitor_hash == visitor, ShortLinkClick.is_bot.is_(False)).limit(1))
            aggregate.clicks += 1
            aggregate.unique_visitors += int(prior is None)
            if aggregate.last_click_at is None or aggregate.last_click_at.replace(tzinfo=timezone.utc) < at:
                aggregate.last_click_at = at
        db.add(ShortLinkClick(link_id=link_id, tenant_id=tenant, at=at, day=day,
                              referrer_host=host, device=device, visitor_hash=visitor, is_bot=is_bot))


def click_event(peer, agent, referrer, method):
    at = now()
    is_bot = method == 'HEAD' or not agent.strip() or bool(BOT.search(agent))
    if is_bot:
        device = 'bot'
    elif TABLET.search(agent):
        device = 'tablet'
    elif MOBILE.search(agent):
        device = 'mobile'
    else:
        device = 'desktop' if re.search(r'windows|macintosh|linux|chrome|firefox|safari', agent, re.I) else 'unknown'
    return at, visitor_hash(local_day(at), peer, agent), referrer_host(referrer), device, is_bot


def background_click(engine, identity, tenant, event):
    try:
        record_click(engine, identity, tenant, *event)
    except Exception:
        LOGGER.warning('Short link click could not be recorded')
