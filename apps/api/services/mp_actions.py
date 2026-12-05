"""Tenant-scoped, human-confirmed immutable drafts. Mutations include audit."""
from ..security import effective_roles
import os
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import and_, or_, select, update, case, func
from sqlalchemy.orm import defer
from ..connectors.mp_actions import action_type, clean, has_secrets, has_editor_media, EDITOR_PUBLICATION_NOTICE
from ..models import now
from ..mp_action_models import MPAction
from ..security import DOMAIN_ROLES, permissions
from .audit import log
from . import pagination
from . import published_media
from . import ads_bid, mp_action_safety as safety, decision_duties

MANUAL_PROMO_EXIT = 'Выход требует ручной обработки в кабинете'


def live_writes_enabled():
    return os.getenv('AUTOPILOT_LIVE_WRITES', '').lower() == 'true'


def access(user, *, kind=None, confirm=False):
    allowed = set(DOMAIN_ROLES['mp_actions']) | {'head', 'admin'}
    if not effective_roles(user) & allowed or 'mp_actions.read' not in permissions(user):
        raise HTTPException(403, 'Нет доступа к действиям в кабинетах')
    if confirm and ('mp_actions.write' not in permissions(user) or not effective_roles(user) & {'head', 'admin', 'marketplace_manager'}):
        raise HTTPException(403, 'Подтверждать может руководитель или менеджер маркетплейсов')
    if kind == 'ads_minus' and 'ads_search.minus.write' not in permissions(user):
        raise HTTPException(403, 'Нет права изменять минус-фразы WB')
    if kind in ads_bid.ACTION_KINDS and 'ads_bid.write' not in permissions(user):
        raise HTTPException(403, 'Нет права изменять ставки и паузы WB')
    if kind is not None and 'mp_actions.write' not in permissions(user):
        raise HTTPException(403, 'Нет права создавать действия')
    if kind is not None and not effective_roles(user) & {'head', 'admin', 'marketplace_manager'} and not kind.startswith('card_'):
        raise HTTPException(403, 'Дизайнер может создавать только действия с карточками')


def visible(user):
    scope = MPAction.tenant_id == user['tenant_id']
    if not effective_roles(user) & {'head', 'admin', 'marketplace_manager'}:
        scope = and_(scope, MPAction.kind.in_(('card_create', 'card_update', 'card_media')))
    return scope


def owns_cancellation(user, row):
    return bool(effective_roles(user) & {'head', 'admin', 'marketplace_manager'} or row.created_by == user['id'])


def can_cancel(user, row, batch_leader):
    if user is None or row.tenant_id != user['tenant_id'] or batch_leader is not None:
        return False
    if row.status not in ('draft', 'confirmed') or not owns_cancellation(user, row):
        return False
    try:
        access(user, kind=row.kind if row.kind in ads_bid.ACTION_KINDS else None)
    except HTTPException:
        return False
    return True


def output(row, db=None, *, user=None):
    value = {key: getattr(row, key) for key in ('id', 'tenant_id', 'provider', 'kind', 'subject', 'payload', 'preview', 'request',
        'status', 'response', 'error', 'batch_id', 'created_by', 'confirmed_by', 'created_at', 'updated_at', 'confirmed_at', 'finished_at', 'version',
        'deferred_until', 'returned_at')}
    value['can_cancel'] = can_cancel(user, row, row.response.get('bid_batch_leader'))
    if db is not None:
        value['preview'] = {**row.preview, 'product': None if row.kind == 'ads_campaign_pause' else
            safety.display_product(db, row.tenant_id, row.subject, row.payload, row.provider, row.kind),
            'created_by_name':safety.actor_name(db,row.tenant_id,row.created_by),
            'confirmed_by_name':safety.actor_name(db,row.tenant_id,row.confirmed_by)}
        if row.kind in ('ads_minus', 'review_reply', 'question_answer', *ads_bid.ACTION_KINDS):
            from ..connectors.autopilot import enabled
            value['preview']['live_execution'] = enabled(row.provider, row.kind, row.tenant_id)
    value['preview'] = {key: data for key, data in value['preview'].items()
                        if key not in ('calculated_economics_token', 'calculated_economics_margin')}
    if user is not None and 'price_economics.read' not in permissions(user):
        value['preview'].pop('economics_source', None)
    if row.kind in ads_bid.ACTION_KINDS and user is not None:
        value['preview'] = {**value['preview'], 'can_confirm': 'ads_bid.write' in permissions(user)}
    if 'bid_evidence' in row.payload and user is not None and 'finance.read' not in permissions(user):
        value['payload'] = {**value['payload'], 'explanation': row.payload['public_explanation']}
        value['payload'].pop('bid_evidence', None)
        value['preview'] = {**value['preview'], 'explanation': row.payload['public_explanation']}
    return value


def get(db, user, identity):
    access(user)
    row = db.scalar(select(MPAction).where(visible(user), MPAction.id == identity))
    if row is None:
        raise HTTPException(404, 'Действие не найдено')
    return row


def create(db, user, bodies, *, commit=True, bidder=False):
    # Check all ACLs before writing any part of a batch.
    for body in bodies:
        access(user, kind=body.kind)
        if body.kind in ads_bid.ACTION_KINDS and not bidder:
            raise HTTPException(422, 'Создайте черновик из пробного прогона правила биддера WB')
        if has_secrets(body.payload):
            raise HTTPException(422, 'Секреты запрещены в payload')
    batch = str(uuid4()) if len(bodies) > 1 else None
    result = []
    for body in bodies:
        if has_secrets(body.payload):
            raise HTTPException(422, 'Секреты запрещены в payload')
        if body.kind == 'ads_minus' and not bidder:
            body = safety.prepare_ads_minus(db, user, body)
        adapter = action_type(body.provider, body.kind, body.payload)
        errors = adapter.validate()
        sku, warnings = None, []
        if not errors:
            sku, price_errors, warnings = safety.validate_price(db, user, body.provider, body.kind, body.subject, body.payload)
            errors.extend(price_errors)
        if 'factory' in body.payload:
            from .platform_factory import check_action
            errors.extend(check_action(db, user, body.provider, body.kind, body.subject, body.payload))
        payload = clean(body.payload)
        request = adapter.build_request().dump() if not errors else {}
        preview = {'before': payload.get('before'), 'after': clean(adapter.desired()) if not errors else None,
                   'validation_errors': errors, 'validation_warnings': adapter.warnings() + warnings, 'source': 'local_snapshot',
                   'notice': 'Снимок из локальных данных. Перед живой записью площадка читается повторно.'}
        if getattr(body, 'economics_source', None):
            preview['economics_source'] = body.economics_source
        if getattr(body, 'price_source', None):
            preview['price_source'] = body.price_source
        if getattr(body, 'economics_token', None):
            preview.update(calculated_economics_token=body.economics_token,
                           calculated_economics_margin=str(body.economics_margin))
            preview['validation_warnings'].append(safety.FACT_RATES_WARNING)
        if bidder:
            if issue := ads_bid.confirmation_issue(db, user['tenant_id'], body.kind, body.payload):
                raise HTTPException(409, issue)
            preview['explanation'] = payload['explanation']
        if adapter.manual_promo_exit() and len(errors) == 1:
            preview['validation_warnings'].append(MANUAL_PROMO_EXIT)
        if body.kind == 'promo_join' and sku is not None:
            amount, _ = safety.price_values(body.provider, body.kind, payload)
            preview.update(display_before={**(payload.get('price_before') or {}),**(payload.get('before') or {})},
                           display_after={**(preview['after'] or {}),'action_price':str(amount)})
        if has_editor_media(payload):
            plan = published_media.prepare_action(db, user, payload) if not errors else {}
            preview.update(media_plan=plan, media_links=list(dict.fromkeys(p['url'] for p in plan.values())),
                           publication_blocked=not bool(published_media.base_url()))
            preview['after'] = published_media.replace_refs(preview['after'], {ref: p['url'] for ref, p in plan.items()})
            preview['validation_warnings'].append(published_media.PENDING if published_media.base_url() else EDITOR_PUBLICATION_NOTICE)
        row = MPAction(id=str(uuid4()), tenant_id=user['tenant_id'], provider=body.provider, kind=body.kind,
            subject=body.subject, payload=payload, preview=preview, request=request, status='draft',
            created_by=user['id'], response={}, version=1, batch_id=batch)
        db.add(row)
        db.flush()
        if sku and not errors:
            row.preview = {**row.preview, **safety.create_review(db, user, row, sku)}
        log(db, user, 'mp_action.draft', {'id': row.id, 'provider': row.provider, 'kind': row.kind,
            'created_by': row.created_by, 'confirmed_by': None, 'version': 1})
        result.append(row)
    if commit: db.commit()
    return {'items': [output(row, db, user=user) for row in result], 'batch_id': batch}



def transition(db, row, status, actor, *, error=None, **detail):
    previous = row.status
    row.status, row.updated_at, row.error = status, now(), error
    row.version += 1
    if status in ('done', 'failed', 'verify_failed', 'cancelled', 'dry_run_ok', 'obsolete'):
        row.finished_at = now()
    log(db, {'id': actor, 'tenant_id': row.tenant_id}, 'mp_action.' + status,
        {'id': row.id, 'from': previous, 'status': status, 'created_by': row.created_by,
         'confirmed_by': row.confirmed_by, 'version': row.version, 'error': error, **detail})
    db.flush()


def mutate(db, user, row, version, target, reason=''):
    access(user, confirm=target == 'confirmed')
    if row.kind in ads_bid.ACTION_KINDS or target == 'confirmed' and row.kind == 'ads_minus':
        access(user, kind=row.kind)
    if target == 'confirmed' and 'factory' in row.payload:
        from .platform_factory import check_action
        errors = check_action(db, user, row.provider, row.kind, row.subject, row.payload)
        if errors: raise HTTPException(422, {'message': 'Повторите проверку карточки', 'errors': errors})
    if target == 'cancelled' and not owns_cancellation(user, row):
        raise HTTPException(403, 'Можно отменять только свои черновики')
    if target == 'confirmed' and row.preview.get('validation_errors'):
        raise HTTPException(422, {'message': 'Исправьте ошибки новым черновиком', 'errors': row.preview['validation_errors']})
    statuses = ('draft',) if target == 'confirmed' else ('draft', 'confirmed')
    # Atomic CAS works on SQLite too; a stale UI cannot confirm/cancel new data.
    previous = row.status
    changed = db.execute(update(MPAction).where(MPAction.id == row.id, MPAction.tenant_id == user['tenant_id'],
        MPAction.version == version, MPAction.status.in_(statuses),
        MPAction.response['bid_batch_leader'].as_string().is_(None)).values(version=MPAction.version + 1),
        execution_options={'synchronize_session': False}).rowcount
    if changed != 1:
        raise HTTPException(409, 'Действие уже изменилось или завершено. Повтор — новым черновиком.')
    db.refresh(row)
    # transition increments version, so restore the CAS increment in the identity map.
    row.version -= 1
    row.status = previous
    if target == 'confirmed':
        if row.kind in ads_bid.ACTION_KINDS or row.kind == 'ads_minus' and 'bid_evidence' in row.payload:
            if issue := ads_bid.confirmation_issue(db, row.tenant_id, row.kind, row.payload):
                raise HTTPException(409, issue)
        safety.confirm_price(db, user, row)
        decision_duties.check(db, user, 'price_change' if row.kind in ('price', 'promo_join', 'promo_leave') else row.kind,
                              row.created_by, reason, row.id)
        published_media.publish_action(db, user, row)
        row.confirmed_by, row.confirmed_at = user['id'], now()
    transition(db, row, target, user['id'])
    return row


def confirm(db, user, identity, version, reason=''):
    row = mutate(db, user, get(db, user, identity), version, 'confirmed', reason)
    db.commit()
    return output(row, db, user=user)


def cancel(db, user, identity, version):
    row = mutate(db, user, get(db, user, identity), version, 'cancelled')
    db.commit()
    return output(row, user=user)


def confirm_batch(db, user, batch, versions, reason='', *, bid_subset=False):
    access(user, confirm=True)
    rows = list(db.scalars(select(MPAction).where(visible(user), MPAction.batch_id == batch).order_by(MPAction.id)))
    if not rows:
        raise HTTPException(404, 'Пакет не найден')
    if bid_subset:
        rows = [row for row in rows if row.id in versions and row.kind == 'ads_cluster_bid']
    if {r.id for r in rows} != set(versions):
        raise HTTPException(409, 'Состав пакета изменился; передайте версии всех действий')
    try:
        for row in rows:
            mutate(db, user, row, versions[row.id], 'confirmed', reason)
        bid_rows = [row for row in rows if row.kind == 'ads_cluster_bid']
        if len(bid_rows) > 1:
            group = str(uuid4())
            for row in bid_rows:
                row.response = {**row.response, 'bid_confirm_group': group}
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {'items': [output(row, db, user=user) for row in rows], 'batch_id': batch}


def list_projection(query):
    # Keep existing small feedback preview fields for batch confirmation.
    # Card bodies, built requests, responses and before/after blobs live at /{id}.
    feedback = MPAction.kind.in_(('review_reply', 'question_answer'))
    price = MPAction.kind == 'price'
    bid = MPAction.kind == 'ads_cluster_bid'
    return query.options(*(defer(getattr(MPAction, f)) for f in ('payload', 'preview', 'request', 'response'))).add_columns(
        MPAction.payload['autopilot'], MPAction.preview['validation_errors'],
        case((feedback, MPAction.payload['text']), else_=None),
        case((feedback, MPAction.payload['before']), else_=None),
        MPAction.payload['sku_id'].as_string(), MPAction.payload['external_sku'].as_string(),
        MPAction.payload['offer_id'].as_string(), MPAction.payload['account_id'].as_string(),
        MPAction.payload['source_id'].as_string(), MPAction.payload['factory']['sku_id'].as_string(),
        func.coalesce(MPAction.payload['card']['title'].as_string(), MPAction.payload['card']['name'].as_string()),
        MPAction.preview['calculated_economics_token'].as_string().is_not(None),
        MPAction.response['bid_batch_leader'].as_string(),
        case((price, MPAction.preview['before']['price'].as_string()),
             (bid, MPAction.preview['before']['bid'].as_string())),
        case((price, MPAction.preview['after']['price'].as_string()),
             (bid, MPAction.preview['after']['bid'].as_string())),
        case((price, MPAction.preview['before']['discount'].as_string())),
        case((price, MPAction.preview['after']['discount'].as_string())))


def list_output(result, db=None, *, user=None):
    (row, autopilot, errors, text, before, sku_id, external_sku, offer_id, account_id,
     source_id, factory_id, card_title, calculated, batch_leader, before_amount, after_amount,
     before_discount, after_discount) = result
    ids = (sku_id or factory_id, external_sku, offer_id, account_id, source_id)
    keys = {k: v for k, v in zip(('sku_id', 'external_sku', 'offer_id', 'account_id', 'source_id'), ids) if v not in (None, '')}
    fields = ('id', 'tenant_id', 'provider', 'kind', 'subject', 'status', 'error', 'batch_id',
              'created_by', 'confirmed_by', 'created_at', 'updated_at', 'confirmed_at', 'finished_at', 'version',
              'deferred_until', 'returned_at')
    payload = {'autopilot': autopilot} if autopilot else {}
    if text is not None:
        payload.update(text=text, before=before)
    preview = {'validation_errors': errors or []}
    if row.kind in ('review_reply', 'question_answer'):
        from ..connectors.autopilot import enabled
        preview['live_execution'] = enabled(row.provider, row.kind, row.tenant_id)
    if row.kind in ('price', 'ads_cluster_bid'):
        key = 'price' if row.kind == 'price' else 'bid'
        for side, amount, discount in (('before', before_amount, before_discount),
                                       ('after', after_amount, after_discount)):
            preview[side] = {field: value for field, value in ((key, amount), ('discount', discount))
                             if value is not None}
    if calculated:
        preview['calculated_economics'] = True
    if row.kind in ads_bid.ACTION_KINDS and user is not None:
        preview['can_confirm'] = 'ads_bid.write' in permissions(user)
    if db is not None:
        # Lean list rows still carry the readable product and people names (F3) without heavy blobs (F4).
        preview.update(product=None if row.kind == 'ads_campaign_pause' else
                       safety.display_product(db, row.tenant_id, row.subject, keys, row.provider, row.kind,
                                              card_title=card_title),
                       created_by_name=safety.actor_name(db, row.tenant_id, row.created_by),
                       confirmed_by_name=safety.actor_name(db, row.tenant_id, row.confirmed_by))
    return {**{k: getattr(row, k) for k in fields}, 'payload': payload,
            'preview': preview, 'request': {}, 'response': {}, 'can_cancel': can_cancel(user, row, batch_leader)}


def listing(db, user, *, limit=50, cursor=None, **filters):
    access(user)
    digest = pagination.fingerprint('mp_actions', user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), filters)
    query = list_projection(select(MPAction).where(visible(user)))
    for key, value in filters.items():
        if value is not None:
            query = query.where(getattr(MPAction, key) == value)
    at = now()
    if cursor:
        try:
            bookmark = pagination.decode(cursor, digest)
        except pagination.CursorError:
            raise HTTPException(422, 'Недействительный курсор') from None
        at = bookmark.as_of
        query = query.where(or_(MPAction.created_at < bookmark.created_at,
                                and_(MPAction.created_at == bookmark.created_at, MPAction.id < bookmark.identity)))
    rows = list(db.execute(query.where(MPAction.created_at <= at).order_by(MPAction.created_at.desc(), MPAction.id.desc()).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = pagination.encode(pagination.Cursor(rows[-1][0].created_at, rows[-1][0].id, at, digest)) if more else None
    return {'items': [list_output(row, db, user=user) for row in rows], 'next_cursor': next_cursor}
