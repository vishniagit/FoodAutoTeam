"""Policy lifecycle and immutable decisions; all writes remain tenant scoped."""
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session
from ..models import SKU, now
from ..autopilot_models import AutopilotControl as Control, AutopilotPolicy as Policy, AutopilotAction as Action, AutopilotEvidence as Evidence, AutopilotEconomics as Economics
from ..autopilot_schemas import Settings
from ..security import permissions
from .audit import log
from .marketplace_work import digest, instant
from .lifecycle import permitted_actor
from .autopilot_planning import proposals

KINDS = {'price': 'Цены', 'ads': 'Реклама', 'reply': 'Ответы покупателям', 'content': 'Контент',
         'purchase': 'Пополнение', 'shipment': 'Поставки FBW/FBO', 'development': 'Продуктовая команда', 'finance': 'Финансовые операции'}
RIGHTS = {'price': 'sales.write', 'ads': 'sales.write', 'reply': 'reviews.write', 'content': 'content.write',
          'purchase': 'procurement.order.write', 'shipment': 'procurement.write', 'development': 'ideas.write', 'finance': 'finance.write'}
EXTERNAL = {'price', 'ads', 'reply', 'content'}
FINAL = {'succeeded', 'cancelled', 'superseded', 'failed'}


def can_operate(user, kind):
    if kind == 'ads_bid':
        return 'ads_bid.write' in permissions(user)
    required = {RIGHTS['price' if kind == 'promo' else kind]}
    if kind in ('price', 'promo', 'ads', 'purchase', 'finance'):
        required.add('finance.read')
    return required <= permissions(user)


def lease(db):
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(update(Policy).where(False).values(version=Policy.version))


def policy_data(row):
    return {'id': row.id, 'kind': row.kind, 'provider': row.provider, 'mode': row.mode, 'version': row.version,
            'settings': row.settings, 'configuration_version': row.configuration_version,
            'observed_since': row.observed_since, 'observation_days': row.observation_days,
            'last_run_at': row.last_run_at,
            'last_result': row.last_result, 'next_run_at': row.next_run_at}


def action_data(row):
    return {key: getattr(row, key) for key in ('id', 'kind', 'provider', 'title', 'status', 'reason', 'version',
        'sku_id', 'account_id', 'source_hash', 'source_snapshot', 'payload', 'result', 'approved_by',
        'reserved_amount', 'attempts', 'external_id', 'submitted_at', 'created_at', 'updated_at')}


def record(db, action, event, actor, **snapshot):
    db.add(Evidence(tenant_id=action.tenant_id, action_id=action.id, event=event,
                    actor=actor, snapshot={'version': action.version, 'status': action.status, 'reason': action.reason, **snapshot}))


def transition(db, action, status, reason, actor='system:autopilot', **snapshot):
    action.status, action.reason = status, reason
    action.version += 1
    action.updated_at = now()
    record(db, action, status, actor, **snapshot)


def configure(db, user, kind, provider, body, *, platform=False):
    if (kind not in (KINDS.keys() | {'promo', 'ads_bid'} if platform else KINDS)
            or provider not in (('wb', 'ozon', 'ym') if platform else ('wb', 'ozon'))
            or kind == 'ads_bid' and provider != 'wb'):
        raise HTTPException(422, 'Неизвестное направление')
    if 'automation.write' not in permissions(user) or not can_operate(user, kind):
        raise HTTPException(403, 'Нет права на настройку этого направления')
    lease(db)
    control = db.scalar(select(Control).where(Control.tenant_id == user['tenant_id']).with_for_update())
    if control is None:
        db.add(Control(tenant_id=user['tenant_id'], paused=False, daily_budget=0))
        db.flush()
    row = db.scalar(select(Policy).where(Policy.tenant_id == user['tenant_id'], Policy.kind == kind,
        Policy.provider == provider).with_for_update().execution_options(populate_existing=True))
    if (row.version if row else 0) != body.version:
        raise HTTPException(409, 'Настройки изменились, обновите страницу')
    platform_fields = {'price_mode', 'target_buyer_price', 'price_ceiling', 'reply_triggers', 'ads_bid'}
    if not platform and row and platform_fields & row.settings.keys():
        raise HTTPException(409, 'Это правило настраивается в Автопилоте новой платформы')
    if platform and body.mode not in ('disabled', 'drafts'):
        raise HTTPException(422, 'Режим платформы создаёт только черновики')
    settings = body.settings.model_dump(mode='json', exclude=platform_fields)
    for key, value in body.settings.model_dump(mode='json', exclude_defaults=True).items():
        if key in platform_fields:
            settings[key] = value
    if kind == 'finance' and settings['sku_ids']:
        raise HTTPException(422, 'Финансовая операция может относиться к нескольким товарам; настройте область по кабинетам')
    if kind in ('purchase', 'development') and settings['account_ids']:
        raise HTTPException(422, 'Закупка и разработка используют общий товар; задайте область по SKU')
    if settings['sku_ids']:
        ids = set(db.scalars(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(settings['sku_ids']))))
        if ids != set(settings['sku_ids']):
            raise HTTPException(422, 'В области есть недоступный товар')
    if settings['account_ids']:
        from ..marketplace_work_models import MarketplaceAccount
        ids = set(db.scalars(select(MarketplaceAccount.id).where(MarketplaceAccount.tenant_id == user['tenant_id'],
            MarketplaceAccount.provider == provider, MarketplaceAccount.id.in_(settings['account_ids']))))
        if ids != set(settings['account_ids']):
            raise HTTPException(422, 'В области есть недоступный кабинет')
    at = now()
    changed = row is None or row.settings != settings
    if body.mode == 'auto' and (row is None or changed or instant(row.observed_since) > at - timedelta(days=7) or len(set(row.observation_days or [])) < 7):
        raise HTTPException(409, 'Сначала сохраните правила и накопите 7 дней наблюдения с этими настройками')
    if settings.get('reply_triggers'):
        from .marketplace_reply_rules import validate_triggers
        validate_triggers(db, user['tenant_id'], body.settings.reply_triggers)
    if body.mode in ('auto', 'approval') and kind in ('purchase', 'ads') and body.settings.daily_budget <= 0:
        raise HTTPException(422, 'Укажите положительный дневной бюджет')
    if row is None:
        row = Policy(tenant_id=user['tenant_id'], kind=kind, provider=provider, observed_since=at)
        db.add(row)
    else:
        row.version += 1
        if changed:
            row.observed_since = at
            row.observation_days = []
            row.configuration_version += 1
        # Already submitted attempts retain their evidence and must be reconciled.
        for action in db.scalars(select(Action).where(Action.tenant_id == row.tenant_id,
            Action.policy_id == row.id, Action.status.in_(('queued', 'awaiting_approval', 'observed', 'blocked')))):
            transition(db, action, 'superseded', 'policy_changed', user['id'])
    row.mode, row.settings = body.mode, settings
    row.creator, row.actor_roles = user['id'], sorted(user['roles'])
    row.cursor, row.next_run_at = '', at
    db.flush()
    log(db, user, 'autopilot.policy_configured', {'kind': kind, 'provider': provider, 'version': row.version,
        'configuration_version': row.configuration_version, 'mode': row.mode, 'settings': row.settings})
    return row


def save_economics(db, user, sku_id, provider, body):
    lease(db)
    sku = db.scalar(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id == sku_id).with_for_update())
    if sku is None:
        raise HTTPException(404, 'Товар не найден')
    row = db.scalar(select(Economics).where(Economics.tenant_id == user['tenant_id'], Economics.sku_id == sku_id,
        Economics.provider == provider).with_for_update().execution_options(populate_existing=True))
    if (row.version if row else 0) != body.version:
        raise HTTPException(409, 'Экономика изменилась, обновите страницу')
    if row is None:
        row = Economics(tenant_id=user['tenant_id'], sku_id=sku_id, provider=provider)
        db.add(row)
    else:
        row.version += 1
    for key, value in body.model_dump(exclude={'version'}).items():
        setattr(row, key, value)
    row.confirmed_by = user['id']
    db.flush()
    from .autopilot_readiness import economics_data
    log(db, user, 'autopilot.economics_confirmed', {'sku_id': sku_id, 'provider': provider, **economics_data(row)})
    return economics_data(row)


def make_action(db, policy, proposal, at):
    snapshot = proposal['snapshot']
    source_hash = digest(snapshot)
    key = digest({'policy': policy.id, 'version': policy.version, 'target': proposal['target_ref'], 'source': source_hash,
                  'payload': proposal['payload'], 'reason': proposal['reason']})
    old = db.scalar(select(Action).where(Action.tenant_id == policy.tenant_id, Action.request_key == key))
    if old:
        return None
    active = db.scalar(select(Action).where(Action.tenant_id == policy.tenant_id, Action.kind == policy.kind,
        Action.target_ref == proposal['target_ref'], Action.status.in_(('queued', 'running', 'verifying', 'uncertain'))))
    if active:
        return None
    for old in db.scalars(select(Action).where(Action.tenant_id == policy.tenant_id, Action.policy_id == policy.id,
        Action.target_ref == proposal['target_ref'], Action.status.in_(('observed', 'blocked', 'awaiting_approval')))):
        transition(db, old, 'superseded', 'source_changed')
    status = 'blocked' if proposal['blocked'] else 'observed' if policy.mode == 'observe' or proposal['reason'] in ('price_unchanged', 'stock_sufficient', 'no_action_needed') else 'awaiting_approval' if policy.mode == 'approval' or proposal['approval'] else 'queued'
    row = Action(tenant_id=policy.tenant_id, policy_id=policy.id, policy_version=policy.version,
        kind=policy.kind, provider=policy.provider, target_ref=proposal['target_ref'],
        sku_id=snapshot.get('sku_id'), account_id=snapshot.get('account_id'), title=proposal['title'],
        status=status, reason=proposal['reason'], source_hash=source_hash, source_snapshot=snapshot,
        payload=proposal['payload'], request_key=key, next_attempt_at=at,
        reserved_amount=0, result={'requested_budget': proposal['amount']})
    db.add(row)
    db.flush()
    record(db, row, 'planned', policy.creator, source_hash=source_hash, payload=row.payload,
           policy_version=policy.version, policy_settings=policy.settings)
    return row


def run(db, policy, at=None):
    at = at or now()
    user = permitted_actor(db, policy)
    if user is None or not can_operate(user, policy.kind):
        return {'blocked': 'authority_revoked', 'scanned': 0, 'created': 0}
    if policy.mode == 'disabled':
        return {'scanned': 0, 'created': 0}
    if policy.mode == 'drafts':
        from .platform_autopilot import generate
        result = generate(db, user, policy, policy.cursor)
        return {'scanned': (policy.last_result or {}).get('scanned', 0), 'created': len(result['items'])}
    if policy.kind == 'finance':
        from .autopilot_finance import run as finance_run
        return finance_run(db, policy, at)
    items, cursor = proposals(db, policy, at)
    created = sum(make_action(db, policy, item, at) is not None for item in items)
    if policy.kind in ('price', 'ads', 'content', 'purchase', 'shipment'):
        targets = {}
        for item in items:
            sku_id = item['snapshot'].get('sku_id')
            if sku_id:
                targets.setdefault(sku_id, set()).add(item['target_ref'])
        for old in db.scalars(select(Action).where(Action.tenant_id == policy.tenant_id,
            Action.policy_id == policy.id, Action.sku_id.in_(list(targets)),
            Action.status.in_(('observed', 'blocked', 'awaiting_approval')))):
            if old.target_ref not in targets[old.sku_id]:
                transition(db, old, 'superseded', 'source_changed')
    for old in db.scalars(select(Action).where(Action.tenant_id == policy.tenant_id,
        Action.policy_id == policy.id, Action.sku_id.is_not(None),
        Action.status.in_(('observed', 'blocked', 'awaiting_approval')),
        ~select(SKU.id).where(SKU.tenant_id == policy.tenant_id, SKU.id == Action.sku_id, SKU.status == 'active').exists()).limit(100)):
        transition(db, old, 'superseded', 'source_changed')
    if items and any(not item['blocked'] for item in items):
        day = str(at.astimezone(ZoneInfo('Europe/Moscow')).date())
        policy.observation_days = sorted(set((policy.observation_days or []) + [day]))[-90:]
    policy.cursor = cursor
    return {'scanned': len(items), 'created': created, 'has_more': bool(cursor)}


def decide(db, user, identity, body, approve):
    lease(db)
    policy_id = db.scalar(select(Action.policy_id).where(Action.tenant_id == user['tenant_id'], Action.id == identity))
    policy = db.scalar(select(Policy).where(Policy.tenant_id == user['tenant_id'], Policy.id == policy_id).with_for_update()) if policy_id else None
    row = db.scalar(select(Action).where(Action.tenant_id == user['tenant_id'], Action.id == identity)
        .with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(404, 'Действие не найдено')
    if row.version != body.version:
        raise HTTPException(409, 'Действие изменилось, обновите страницу')
    if not policy or policy.version != row.policy_version or not can_operate(user, row.kind):
        raise HTTPException(409, 'Правило изменилось или полномочия недоступны')
    if approve:
        if row.status != 'awaiting_approval' or policy.mode not in ('approval', 'auto'):
            raise HTTPException(409, 'Сначала включите согласование и сформируйте актуальное решение')
        if db.scalar(select(Action.id).where(Action.tenant_id == row.tenant_id, Action.kind == row.kind,
            Action.target_ref == row.target_ref, Action.status.in_(('queued', 'running', 'verifying', 'uncertain')))):
            raise HTTPException(409, 'По объекту уже выполняется действие')
        row.approved_by = user['id']
        transition(db, row, 'queued', 'approved', user['id'], note=body.note)
    else:
        if row.status in FINAL or row.status in ('running', 'verifying', 'uncertain'):
            raise HTTPException(409, 'Начатую отправку нужно сверить с площадкой; отмена недоступна')
        transition(db, row, 'cancelled', 'cancelled_by_owner', user['id'], note=body.note)
    return row


def retry(db, user, identity, body):
    lease(db)
    policy_id = db.scalar(select(Action.policy_id).where(Action.tenant_id == user['tenant_id'], Action.id == identity))
    policy = db.scalar(select(Policy).where(Policy.tenant_id == user['tenant_id'], Policy.id == policy_id).with_for_update()) if policy_id else None
    row = db.scalar(select(Action).where(Action.tenant_id == user['tenant_id'], Action.id == identity).with_for_update())
    if not row:
        raise HTTPException(404, 'Действие не найдено')
    if not can_operate(user, row.kind):
        raise HTTPException(403, 'Нет права на исполнение этого направления')
    if row.version != body.version or row.submitted_at is not None or row.status != 'blocked':
        raise HTTPException(409, 'Повтор доступен только для неотправленного заблокированного действия текущей версии')
    if not policy or policy.version != row.policy_version or policy.mode not in ('auto', 'approval'):
        raise HTTPException(409, 'Обновите настройки и сформируйте новое решение')
    from .autopilot_worker import current_proposal
    if not current_proposal(db, policy, row, now()):
        raise HTTPException(409, 'Исходные данные изменились или ещё не готовы; выполните новую проверку')
    row.next_attempt_at = now()
    transition(db, row, 'awaiting_approval' if policy.mode == 'approval' else 'queued', 'retry_after_correction', user['id'], note=body.note)
    return row


def scan_tick(engine, at=None):
    at = at or now()
    result = {'scanned': 0, 'created': 0, 'failed': 0}
    with Session(engine) as db:
        ids = list(db.scalars(select(Policy.id).where(Policy.mode != 'disabled',
            (Policy.next_run_at.is_(None)) | (Policy.next_run_at <= at)).order_by(Policy.next_run_at, Policy.id).limit(25)))
    for identity in ids:
        with Session(engine) as db:
            try:
                lease(db)
                policy = db.scalar(select(Policy).where(Policy.id == identity).with_for_update())
                if not policy or policy.mode == 'disabled' or policy.next_run_at and instant(policy.next_run_at) > at:
                    continue
                policy.last_result = run(db, policy, at)
                policy.last_run_at, policy.next_run_at = at, at + timedelta(minutes=5)
                for key in ('scanned', 'created'):
                    result[key] += policy.last_result.get(key, 0)
                db.commit()
            except Exception:
                db.rollback()
                result['failed'] += 1
    return result
