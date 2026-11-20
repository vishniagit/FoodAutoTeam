"""One request per provider per tick. Writes are never retried, even after a crash.

A PostgreSQL session advisory lock fences workers across commits and the unique
running-provider index fences the durable queue. Reads/polls can be resumed;
`submitting` is committed before transport and is never submitted again.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta
from threading import Lock
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import Session
from ..connectors.autopilot import ExecutionError, MarketplaceExecutor, enabled
from ..connectors.marketplace_work import request_interval, basic_wb_token
from ..connectors.mp_actions import ReadPending, action_type, clean, contains, has_editor_media, EDITOR_PUBLICATION_NOTICE
from ..models import now
from ..mp_action_models import MPAction, MPActionLane
from ..marketplace_work_models import MarketplaceAccount, MarketplaceStream, MarketplaceJob
from .mp_actions import transition
from .pagination import utc

_LOCKS = {provider: Lock() for provider in ('wb', 'ozon', 'ym')}
ERRORS = {
    'external_state_changed': 'на площадке уже другое значение',
    'source_rejected': 'Площадка отклонила запрос: ошибка валидации данных',
    'source_import_failed': 'Площадка сообщила об ошибке обработки карточки или цены',
    'source_rate_limited': 'Площадка ограничила частоту запросов',
    'source_access_denied': 'Недостаточно прав токена или подписки на площадке',
    'source_timeout': 'Нет ответа площадки; результат записи неизвестен, повтор запрещён',
    'source_unavailable': 'Площадка временно недоступна; повтор записи запрещён',
    'source_contract_mismatch': 'Ответ площадки не соответствует документированному формату',
    'source_pagination_incomplete': 'Не удалось проверить значение: неполная страница площадки',
    'verification_timeout': 'Чтение назад не подтвердило изменение за отведённое время',
    'interrupted_submit': 'Выполнение прервано во время записи; результат неизвестен, повтор запрещён',
    'account_changed': 'Кабинет Яндекс Маркета изменился после создания черновика',
    'account_missing': 'Подключённый кабинет не найден в marketplace_accounts',
    'promotion_controls_price': 'Цена управляется действующей акцией; сначала согласуйте её изменение',
    'contract_pending': 'Контракт нового метода акций Ozon требует проверки схемы официальной документации',
}


@contextmanager
def provider_session(engine, provider):
    """No system units, threads or network clients are started by importing this module."""
    with engine.connect() as connection:
        pg = connection.dialect.name == 'postgresql'
        identity = 771700 + ('wb', 'ozon', 'ym').index(provider)
        acquired = bool(connection.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': identity})) if pg else _LOCKS[provider].acquire(False)
        connection.commit()
        if not acquired:
            yield None
            return
        try:
            with Session(bind=connection, expire_on_commit=False) as db:
                yield db
        finally:
            connection.rollback()
            if pg:
                connection.execute(text('SELECT pg_advisory_unlock(:key)'), {'key': identity})
                connection.commit()
            else:
                _LOCKS[provider].release()


def interval(provider, kind):
    if kind == 'ads_minus':
        return request_interval('wb', 'ads_cluster_list')
    group = 'catalog' if kind.startswith('card_') or kind == 'catalog' else 'prices' if kind == 'price' else 'promos' if kind.startswith('promo_') else 'reviews' if kind == 'review_reply' else 'questions'
    # Official 02-items.yaml: basic prices 4/h; media/characteristics 2/h.
    basic = 901 if kind == 'price' else 1801 if kind in ('card_media', 'catalog') else 0
    return max(request_interval(provider, group), 61 if provider == 'wb' else 1,
               basic if provider == 'wb' and basic_wb_token() else 0)


def reserve_request(db, provider, kind, tenant, at):
    """Share the existing sync account reservation and WB category cooldowns."""
    from .marketplace_work import account_key
    account = db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.tenant_id == tenant,
        MarketplaceAccount.provider == provider, MarketplaceAccount.account_key == account_key(provider)))
    if account is None:
        raise ExecutionError('account_missing')
    group = 'catalog' if kind.startswith('card_') or kind == 'catalog' else 'prices' if kind == 'price' else 'promos' if kind.startswith('promo_') else 'reviews' if kind == 'review_reply' else 'questions'
    if kind == 'ads_minus':
        group = 'ads_cluster_list'
    groups = ('reviews', 'questions') if provider == 'wb' and group in ('reviews', 'questions') else (group,)
    reserved = db.execute(update(MarketplaceAccount).where(MarketplaceAccount.id == account.id,
        or_(MarketplaceAccount.next_request_at.is_(None), MarketplaceAccount.next_request_at <= at))
        .values(next_request_at=at + timedelta(seconds=max(interval(provider, kind), 61 if provider == 'wb' else 1)))
        .execution_options(synchronize_session=False)).rowcount
    if not reserved:
        return False
    stream_due = db.scalar(select(func.max(MarketplaceStream.next_request_at)).where(
        MarketplaceStream.account_id == account.id, MarketplaceStream.tenant_id == tenant, MarketplaceStream.kind.in_(groups)))
    busy = db.scalar(select(MarketplaceJob.id).where(MarketplaceJob.account_id == account.id,
        MarketplaceJob.tenant_id == tenant, MarketplaceJob.status == 'running', MarketplaceJob.lease_until > at).limit(1))
    if busy or stream_due and utc(stream_due) > at:
        db.rollback()
        return False
    db.execute(update(MarketplaceStream).where(MarketplaceStream.account_id == account.id,
        MarketplaceStream.tenant_id == tenant, MarketplaceStream.kind.in_(groups))
        .values(next_request_at=at + timedelta(seconds=interval(provider, kind))))
    return True


def extend_cooldown(db, provider, tenant, until):
    db.execute(update(MarketplaceAccount).where(MarketplaceAccount.provider == provider,
        MarketplaceAccount.tenant_id == tenant,
        or_(MarketplaceAccount.next_request_at.is_(None), MarketplaceAccount.next_request_at < until))
        .values(next_request_at=until).execution_options(synchronize_session=False))


def phase(db, row, value, *, response=None):
    previous = dict(row.response)
    if value != previous.get('phase'):
        previous.pop('read_cursor', None)
    row.response = {**previous, **(response or {}), 'phase': value}
    transition(db, row, 'running', 'system:mp-actions')


def step(db, provider, *, executor_factory=MarketplaceExecutor, at=None):
    at = at or now()
    lane = db.get(MPActionLane, provider)
    if lane is None:
        lane = MPActionLane(provider=provider, catalog_cursor={})
        db.add(lane)
        db.flush()
    row = db.scalar(select(MPAction).where(MPAction.provider == provider, MPAction.status == 'running'))
    if row is not None and has_editor_media(row.payload):
        transition(db, row, 'failed', 'system:mp-actions', error=EDITOR_PUBLICATION_NOTICE)
        db.commit()
        return row.status
    if row is not None and row.payload.get('factory', {}).get('source') == 'fixture':
        transition(db, row, 'failed', 'system:mp-actions', error='Фикстуры разрешены только в сухом прогоне')
        db.commit()
        return row.status
    if row is None:
        row = db.scalar(select(MPAction).where(MPAction.provider == provider, MPAction.status == 'confirmed')
                        .order_by(MPAction.confirmed_at, MPAction.created_at, MPAction.id).limit(1)
                        .with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if row is None:
            db.commit()
            return None
        # CAS also fences SQLite and sessions that read before a concurrent cancel.
        claimed = db.execute(update(MPAction).where(MPAction.id == row.id, MPAction.version == row.version,
            MPAction.status == 'confirmed').values(status='running', version=MPAction.version+1),
            execution_options={'synchronize_session': False}).rowcount
        if not claimed:
            db.rollback()
            return 'changed'
        db.refresh(row)
        adapter = action_type(row.provider, row.kind, row.payload)
        errors = adapter.validate()
        if errors:
            transition(db, row, 'failed', 'system:mp-actions', error='; '.join(errors))
            db.commit()
            return row.status
        row.request = adapter.build_request().dump()
        fixture = row.payload.get('factory', {}).get('source') == 'fixture'
        pending_media = has_editor_media(row.payload)
        if pending_media or fixture or not enabled(provider, row.kind, row.tenant_id):
            row.response = {'external_requests': 0, 'reason': EDITOR_PUBLICATION_NOTICE if pending_media else 'Фикстура: только сухой прогон' if fixture else 'Живая запись этого вида выключена'}
            transition(db, row, 'dry_run_ok', 'system:mp-actions')
            db.commit()
            return row.status
        row.response = {'phase': 'preflight', 'deadline': (at + timedelta(hours=48 if row.kind.startswith('card_') else 24 if row.kind.startswith('promo_') else 2)).isoformat()}
        transition(db, row, 'running', 'system:mp-actions')
        db.commit()
    if lane.next_at and utc(lane.next_at) > at:
        return 'waiting'
    current_phase = row.response.get('phase')
    # A restarted worker cannot know whether the previous request was accepted.
    if current_phase == 'submitting':
        transition(db, row, 'verify_failed', 'system:mp-actions', error=ERRORS['interrupted_submit'])
        db.commit()
        return row.status
    # Disabling writes also stops all live reads. Already submitted work stays
    # running for reconciliation after enablement, never becomes a dry run.
    if not enabled(provider, row.kind, row.tenant_id):
        return 'disabled'
    executor = None
    try:
        if provider == 'ym':
            from ..connectors.yandex_market import business_id
            if int(row.payload['business_id']) != business_id():
                raise ExecutionError('account_changed')
        adapter = action_type(provider, row.kind, row.payload)
        adapter.cursor = row.response.get('read_cursor', {})
        # The Ozon article specifies the replacement but the dynamic schema is
        # unavailable. Preview is useful; sending a guessed Money schema is not.
        if provider == 'ozon' and row.kind == 'promo_join':
            raise ExecutionError('contract_pending')
        if row.kind == 'ads_minus':
            from .marketplace_work import account_key
            account = db.get(MarketplaceAccount, row.payload['account_id'])
            if not account or account.tenant_id != row.tenant_id or account.provider != 'wb' or account.account_key != account_key('wb'):
                raise ExecutionError('account_missing')
        if not reserve_request(db, provider, row.kind, row.tenant_id, at):
            db.rollback()
            return 'waiting'
        executor = executor_factory(provider, row.kind, row.tenant_id)
        adapter.executor = executor
        lane.next_at = at + timedelta(seconds=interval(provider, row.kind))
        if current_phase == 'preflight':
            db.commit()
            current = adapter.read_current()
            expected = {k: v for k, v in row.preview['before'].items() if k not in ('price', 'currency_code')} if adapter.needs_price_read() else row.preview['before']
            if row.kind == 'ads_minus' and current != expected:
                raise ExecutionError('external_state_changed')
            if not contains(current, expected):
                raise ExecutionError('external_state_changed')
            if adapter.needs_price_read() and current.get('exists') is True:
                phase(db, row, 'preflight_price', response={'read_snapshot': clean(current)})
            elif not contains(current, row.preview['before']):
                raise ExecutionError('external_state_changed')
            else:
                phase(db, row, 'submit')
        elif current_phase == 'preflight_price':
            db.commit()
            current = {**row.response['read_snapshot'], **adapter.read_card_price()}
            if not contains(current, row.preview['before']):
                raise ExecutionError('external_state_changed')
            phase(db, row, 'submit')
        elif current_phase == 'submit':
            # Commit the fence and pacing before the irreversible request.
            phase(db, row, 'submitting')
            db.commit()
            response = adapter.submit()
            phase(db, row, 'poll', response={'marketplace': clean(response)})
        elif current_phase == 'poll':
            db.commit()
            if adapter.poll(row.response.get('marketplace', {})):
                phase(db, row, 'verify')
            elif at >= utc(datetime.fromisoformat(row.response['deadline'])):
                raise ExecutionError('verification_timeout', uncertain=True)
        elif current_phase == 'verify':
            db.commit()
            after = adapter.read_current()
            row.response = {**row.response, 'readback': clean(after)}
            if adapter.needs_price_read() and after.get('exists') is True:
                phase(db, row, 'verify_price', response={'read_snapshot': clean(after)})
            elif adapter.verify(after):
                row.response = {**row.response, 'verified': True}
                transition(db, row, 'done', 'system:mp-actions')
                if row.provider == 'wb' and row.kind == 'card_create' and row.payload.get('factory'):
                    from .platform_factory import media_followup
                    media_followup(db, row, after)
            elif at >= utc(datetime.fromisoformat(row.response['deadline'])):
                raise ExecutionError('verification_timeout', uncertain=True)
            else:
                phase(db, row, 'verify')
        elif current_phase == 'verify_price':
            db.commit()
            after = {**row.response['read_snapshot'], **adapter.read_card_price()}
            row.response = {**row.response, 'readback': clean(after)}
            if adapter.verify(after):
                row.response = {**row.response, 'verified': True}
                transition(db, row, 'done', 'system:mp-actions')
            elif at >= utc(datetime.fromisoformat(row.response['deadline'])):
                raise ExecutionError('verification_timeout', uncertain=True)
            else:
                phase(db, row, 'verify')
        else:
            raise ExecutionError('source_contract_mismatch', uncertain=True)
    except ReadPending as pending:
        if at >= utc(datetime.fromisoformat(row.response['deadline'])):
            transition(db, row, 'verify_failed' if current_phase in ('poll', 'verify') else 'failed',
                       'system:mp-actions', error=ERRORS['verification_timeout'])
        else:
            phase(db, row, current_phase, response={'read_cursor': pending.cursor})
    except ExecutionError as error:
        row.response = {**row.response, 'error_code': error.code, 'uncertain': error.uncertain,
                        **({'marketplace_error': clean(error.details)} if error.details else {}),
                        **({'retry_after': error.retry_after} if error.retry_after else {})}
        if error.retry_after:
            lane.next_at = at + timedelta(seconds=max(interval(provider, row.kind), error.retry_after))
            extend_cooldown(db, provider, row.tenant_id, lane.next_at)
        if current_phase in ('poll', 'verify', 'verify_price') and error.code in ('source_rate_limited', 'source_timeout', 'source_unavailable'):
            # Only repeat reads, within a bounded verification window.
            if at < utc(datetime.fromisoformat(row.response['deadline'])):
                phase(db, row, current_phase)
            else:
                transition(db, row, 'verify_failed', 'system:mp-actions', error=ERRORS['verification_timeout'])
        else:
            status = 'verify_failed' if error.uncertain or current_phase in ('poll', 'verify', 'verify_price') else 'failed'
            transition(db, row, status, 'system:mp-actions', error=ERRORS.get(error.code, 'Не удалось выполнить действие: проверьте данные и права кабинета'))
    except Exception:
        # A malformed response must not leave a submitting row eligible for write.
        transition(db, row, 'verify_failed' if current_phase in ('submit', 'poll', 'verify', 'verify_price') else 'failed',
                   'system:mp-actions', error='Неожиданный формат данных; повтор записи запрещён')
    finally:
        if executor is not None:
            executor.close()
    db.commit()
    return row.status


def tick(engine, *, executor_factory=MarketplaceExecutor, at=None):
    result = {}
    for provider in ('wb', 'ozon', 'ym'):
        with provider_session(engine, provider) as db:
            result[provider] = step(db, provider, executor_factory=executor_factory, at=at) if db is not None else 'busy'
    return result
