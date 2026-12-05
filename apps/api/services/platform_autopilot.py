"""Local rule projections and P7 drafts. No executor, HTTP or live-write flags."""
from ..security import effective_roles
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import func, select

from ..autopilot_models import AutopilotPolicy as Policy
from ..connectors.mp_actions import action_type
from ..marketplace_work_models import MarketplaceAccount, MarketplaceFact as Fact
from ..models import Audit, Rule, SKU, Task, now
from ..mp_action_models import MPAction
from ..security import permissions
from . import autopilot, autopilot_planning, mp_actions, mp_action_safety, pagination, rule_config
from . import ads_bid
from . import marketplace_discount_rules, marketplace_promo_rules, marketplace_reply_rules, price_economics
from .audit import log
from .marketplace_work import digest

KINDS = {'price': 'Цены', 'promo': 'Маржа акций', 'reply': 'Ответы на отзывы и вопросы', 'content': 'Контент',
         'ads_bid': 'Ставки кластеров WB'}
SAFE_MODE = 'drafts'


def access(user, write=False):
    from .calculation_center import whole_workspace
    whole_workspace(user)
    grants = permissions(user)
    if 'autopilot.read' not in grants:
        raise HTTPException(403, 'Нет доступа к Автопилоту')
    if write and ('automation.write' not in grants or not effective_roles(user) & {'head', 'admin'}):
        raise HTTPException(403, 'Настраивать правила может руководитель')


def scoped_actions(user):
    return select(MPAction).where(mp_actions.visible(user))


def pending_decision_count(db, user):
    access(user)
    grants = permissions(user)
    if 'mp_actions.write' not in grants or not effective_roles(user) & {'head', 'admin', 'marketplace_manager'}:
        return 0
    mp_actions.access(user, confirm=True)
    query = scoped_actions(user).with_only_columns(func.count()).where(MPAction.status == 'draft')
    if 'ads_bid.write' not in grants:
        query = query.where(MPAction.kind.not_in(ads_bid.ACTION_KINDS))
    if 'ads_search.minus.write' not in grants:
        query = query.where(MPAction.kind != 'ads_minus')
    return db.scalar(query)


def rule_output(db, user, row):
    if isinstance(row, Rule):
        config = rule_config.describe(db, user, row.id)['configuration']
        return dict(id=row.id, kind='stock_low', provider=None, name='Низкие остатки',
                    enabled=config['enabled'], version=config['config_version'],
                    condition=f"Доступный остаток меньше {config['threshold']} шт.",
                    effect='Создать задачу на пополнение', settings={**config, 'schedule_minutes': row.schedule_minutes},
                    last_run_at=row.last_run_at, draft_count=0,
                    task_count=(row.last_result or {}).get('created'))
    count = db.scalar(select(func.count()).select_from(MPAction).where(
        MPAction.tenant_id == user['tenant_id'], MPAction.payload['autopilot']['rule_id'].as_string() == row.id))
    settings = row.settings
    condition = {'price': f"Цена не покрывает целевую маржу {settings.get('min_margin_pct', '—')}%; изменение не более {settings.get('max_step_pct', '—')}%",
                 'reply': 'Есть отзыв с проверенным безопасным текстом ответа',
                 'content': 'Контент утверждён и подтверждены данные товара'}.get(row.kind, 'Правило старого ядра')
    if row.kind == 'promo':
        condition = f"Маржа акции от {Decimal(settings['min_margin_pct']):.1f}%"
    elif row.kind == 'price' and settings.get('price_mode') == 'buyer_discount':
        from .marketplace_price_rules import rubles
        condition = f"Скидка площадки выросла, цена покупателя ниже {rubles(Decimal(settings['target_buyer_price']))}"
    elif row.kind == 'reply' and settings.get('reply_triggers'):
        condition = 'Первый подходящий триггер; стоп-слова требуют ручной обработки'
    elif row.kind == 'ads_bid':
        config = settings['ads_bid']
        condition = f"{ads_bid.STRATEGIES[config['strategy']]} · окно {config.get('window_days', 7)} дн."
    return dict(id=row.id, kind=row.kind, provider=row.provider, name=KINDS.get(row.kind, autopilot.KINDS.get(row.kind, row.kind)),
                enabled=row.mode != 'disabled', version=row.version, condition=condition,
                effect='Создать задачу для Фабрики карточек' if row.kind == 'content' else 'Создать черновики для подтверждения' if row.kind in KINDS else 'Существующий процесс ядра; настройка здесь недоступна',
                settings=settings, last_run_at=row.last_run_at, draft_count=count,
                legacy_mode=row.mode if row.mode not in ('disabled', SAFE_MODE) else None)


def rules(db, user):
    access(user)
    rows = list(db.scalars(select(Policy).where(Policy.tenant_id == user['tenant_id']).order_by(Policy.kind, Policy.provider)))
    rows += list(db.scalars(select(Rule).where(Rule.tenant_id == user['tenant_id'], Rule.kind == 'stock_low')))
    grants = permissions(user)
    accounts = db.scalars(select(MarketplaceAccount).where(MarketplaceAccount.tenant_id == user['tenant_id']).order_by(MarketplaceAccount.label))
    return {'items': [rule_output(db, user, row) for row in rows],
            'can_configure': 'automation.write' in grants and bool(effective_roles(user) & {'head', 'admin'}),
            'can_configure_bids': {'automation.write', 'ads_bid.write'} <= grants and bool(effective_roles(user) & {'head', 'admin'}),
            'wb_campaigns': ads_bid.campaigns(db, user['tenant_id']) if 'sales.read' in grants else [],
            'can_decide': 'mp_actions.write' in grants and bool(effective_roles(user) & {'head', 'admin', 'marketplace_manager'}),
            'accounts': [{'id': row.id, 'provider': row.provider, 'label': row.label} for row in accounts]}


def save_policy(db, user, body):
    access(user, True)
    from ..domains.platform_v3.autopilot_schemas import PlatformPolicyInput
    # Core configure retains CAS, scope validation, superseding and audit.
    row = autopilot.configure(db, user, body.kind, body.provider,
        PlatformPolicyInput(version=body.version, mode=SAFE_MODE if body.enabled else 'disabled', settings=body.settings), platform=True)
    log(db, user, 'autopilot.draft_rule_saved', {'rule_id': row.id, 'version': row.version, 'enabled': body.enabled})
    db.commit()
    return rule_output(db, user, row)


def save_stock(db, user, body):
    access(user, True)
    autopilot.lease(db)
    row = db.scalar(select(Rule).where(Rule.tenant_id == user['tenant_id'], Rule.kind == 'stock_low').with_for_update())
    if row is None:
        if body.version != 0:
            raise HTTPException(409, 'Правило изменилось; обновите список')
        row = Rule(tenant_id=user['tenant_id'], kind='stock_low', enabled=False, threshold=body.threshold, schedule_minutes=0)
        db.add(row)
        db.flush()
        log(db, user, 'automation.created', {'rule_id': row.id})
        version = 1
    else:
        version = body.version
    payload = {**body.model_dump(mode='json'), 'version': version}
    rule_config.save(db, user, row.id, payload)
    db.commit()
    db.refresh(row)
    return rule_output(db, user, row)


def get_rule(db, user, identity, version, *, lock=False):
    access(user)
    if lock:
        autopilot.lease(db)
    for model in (Policy, Rule):
        query = select(model).where(model.tenant_id == user['tenant_id'], model.id == identity)
        row = db.scalar(query.with_for_update() if lock else query)
        if row is not None:
            current = row.version if model is Policy else row.config_version
            if current != version:
                raise HTTPException(409, 'Правило изменилось; повторите пробный прогон')
            if model is Policy and row.kind not in KINDS:
                raise HTTPException(422, 'Это направление обслуживается существующим процессом ядра')
            return row
    raise HTTPException(404, 'Правило не найдено')


def payload_for(db, policy, item):
    """Adapt existing deterministic proposals to the stricter P7 snapshots."""
    payload = deepcopy(item['payload'])
    if 'action_kind' in item or 'display_before' in item:
        return payload, None
    if policy.kind == 'price':
        sku_id = item['snapshot'].get('sku_id')
        if payload and sku_id:
            payload['sku_id'] = sku_id
        before = {'price': str(payload.pop('before'))}
        if policy.provider == 'wb':
            payload['discount'] = int(payload['discount'])
            before['discount'] = payload['discount']
        payload['before'] = before
    elif policy.kind == 'reply':
        fact = db.scalar(select(Fact).where(Fact.tenant_id == policy.tenant_id,
            Fact.account_id == item['snapshot'].get('account_id'), Fact.kind == 'reviews',
            Fact.source_id == payload.get('source_id')))
        if not fact:
            return None, 'Нет исходного отзыва в локальном снимке'
        raw = fact.raw or {}
        answer = raw.get('answer')
        if isinstance(answer, dict):
            answer = answer.get('text')
        # Ozon stores comments separately; unknown existing text cannot be guessed.
        if answer is None and 'answer' not in raw:
            return None, 'Нет данных о прежнем ответе покупателю'
        payload['before'] = {'text': answer or ''}
    else:
        return {'before': item['snapshot'].get('card') or {},
                'sku_id': item['snapshot'].get('sku_id'),
                'card_id': payload.get('card_id'), 'title': payload.get('title'),
                'description': payload.get('description')}, None
    return payload, None


def planned(db, user, policy, cursor):
    new_settings = (policy.settings.get('reply_triggers') or policy.kind == 'promo' or
                    policy.settings.get('price_mode') == 'buyer_discount' or policy.kind == 'ads_bid')
    if not new_settings:
        return autopilot_planning.proposals(db, policy, limit=100, effective_rates=True)
    required = 'reviews.read' if policy.kind == 'reply' else 'sales.read'
    if not {required, 'mp_actions.read'} <= permissions(user):
        raise HTTPException(403, 'Нет доступа к пробному прогону этого направления')
    from ..domains.platform_v3.autopilot_schemas import DraftSettings
    settings = DraftSettings.model_validate({'max_step_pct': '5', **policy.settings})
    at = now()
    if policy.kind == 'ads_bid':
        return ads_bid.proposals(db, policy, settings, cursor, at, 100)
    if policy.kind == 'reply':
        return marketplace_reply_rules.proposals(db, user, policy, settings, cursor, at, 100)
    if policy.kind == 'promo':
        return marketplace_promo_rules.proposals(db, policy, settings, cursor, at, 100)
    return marketplace_discount_rules.proposals(db, policy, settings, cursor, at, 100)


def price_proof(db, user, provider, kind, sku, payload):
    policy = db.scalar(price_economics.policy_query(sku.tenant_id, sku.id, provider))
    if policy is None or not policy.enabled:
        return None
    if provider not in price_economics.SYSTEMS:
        raise HTTPException(422, 'Экономическое свидетельство для этой площадки недоступно')
    amount, _ = mp_action_safety.price_values(provider, kind, payload)
    reader = {'id': 'system:price-economics-validation', 'tenant_id': sku.tenant_id, 'roles': ['head']}
    value = price_economics.preview(db, reader, sku.id, provider, target_price=amount)
    if value['result']['state'] == 'blocked':
        raise HTTPException(422, 'Цена не проходит действующую экономическую проверку')
    return {'target_price': amount, 'policy_version': policy.version, 'preview_hash': value['preview_hash']}


def trial(db, user, row, cursor=''):
    access(user)
    items, drafts = [], []
    if isinstance(row, Rule):
        from .inventory import stock_summary
        query = select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.status == 'active', SKU.id > cursor)
        skus = list(db.scalars(query.order_by(SKU.id).limit(100)))
        for sku in skus:
            stock = stock_summary(db, user['tenant_id'], sku, today=now().date())
            exists = db.scalar(select(Task.id).where(Task.tenant_id == user['tenant_id'], Task.source == 'stock_low',
                Task.object_ref == sku.id, Task.status.not_in(('done', 'cancelled'))).limit(1))
            low = stock['available'] < row.threshold
            items.append(dict(key=sku.id, subject=sku.id, title='Пополнить остаток: ' + sku.name, kind='task',
                before={'stock': stock['available']}, after={'threshold': row.threshold}, eligible=low and not exists,
                reason='Задача уже существует' if exists else None if low else 'Запаса достаточно'))
        next_cursor = skus[-1].id if len(skus) == 100 else ''
        version = row.config_version
    else:
        # A plain projection cannot dirty the ORM instance during a trial.
        policy = SimpleNamespace(tenant_id=row.tenant_id, kind=row.kind, provider=row.provider,
                                 settings=row.settings, cursor=cursor)
        proposals, next_cursor = planned(db, user, policy, cursor)
        rates_context = None
        for item in proposals:
            economics_source = item['snapshot'].get('economics_source')
            economics_token = item['snapshot'].get('economics_token')
            price_source = item['snapshot'].get('price_source')
            reason = item['reason'] if item['blocked'] else None
            if row.kind == 'price' and item['reason'] == 'price_step_exceeded':
                reason = 'Изменение цены превышает порог товара или правила'
            payload = None
            if item['reason'] in ('price_unchanged', 'no_action_needed'):
                reason = 'Изменение не требуется'
            if not reason:
                try:
                    payload, reason = payload_for(db, row, item)
                    if payload and row.kind == 'price':
                        old, new = Decimal(payload['before']['price']), Decimal(payload['price'])
                        if old <= 0 or abs(new-old)*100/old > Decimal(str(row.settings['max_step_pct'])):
                            reason = 'Изменение цены превышает порог правила'
                except (KeyError, ValueError, TypeError, InvalidOperation):
                    reason = 'Некорректный исходный снимок действия'
            kind = item.get('action_kind') or {'reply': 'review_reply', 'content': 'task', 'promo': 'promo_join'}.get(row.kind, row.kind)
            before, after = (payload or {}).get('before'), None
            proof, manual_exit = None, False
            if payload and not reason:
                if kind == 'task':
                    after = {'title': payload['title'], 'description': payload['description']}
                else:
                    adapter = action_type(row.provider, kind, payload)
                    errors = adapter.validate()
                    manual_exit = adapter.manual_promo_exit() and len(errors) == 1
                    if errors and not manual_exit:
                        reason = ', '.join(errors)
                    elif kind in ('price', 'promo_join'):
                        try:
                            sku, errors, _ = mp_action_safety.validate_price(db, user, row.provider, kind, item['title'], payload, lock=False)
                            reason = ', '.join(errors) or None
                            if not reason:
                                proof = price_proof(db, user, row.provider, kind, sku, payload)
                                if kind == 'price' and not economics_source:
                                    rates_context = rates_context or price_economics.RateContext(db, row.tenant_id, now())
                                    rates_context.load([sku])
                                    rates = price_economics.resolve_rates(rates_context, sku, row.provider)
                                    economics_source = rates.source.model_dump(mode='json') if rates.source else None
                                    economics_token = rates.freeze_token
                                if economics_token:
                                    rates_context = rates_context or price_economics.RateContext(db, row.tenant_id, now())
                                    rates_context.load([sku])
                                    rates = price_economics.resolve_rates(rates_context, sku, row.provider)
                                    amount, _ = mp_action_safety.price_values(row.provider, kind, payload)
                                    issue = mp_action_safety.calculated_margin_issue(db, sku, amount, rates,
                                                                                   row.settings['min_margin_pct'],
                                                                                   kind=kind, payload=payload)
                                    if issue:
                                        reason = issue
                        except HTTPException as error:
                            reason = str(error.detail)
                    after = adapter.desired()
            key = digest({'rule': row.id, 'version': row.configuration_version, 'target': item['target_ref'],
                          'snapshot': item['snapshot'], 'payload': payload, 'reason': reason,
                          'proof': proof['preview_hash'] if proof else None, 'economics_token': economics_token})
            explanation = item.get('explanation')
            if row.kind == 'ads_bid' and 'finance.read' not in permissions(user):
                explanation = item.get('public_explanation')
            if manual_exit:
                explanation = '. '.join(filter(None, (explanation, mp_actions.MANUAL_PROMO_EXIT)))
            candidate = dict(key=key, title=item['title'], kind=kind, subject=item['target_ref'],
                             before=item.get('display_before', before), after=item.get('display_after', after),
                             eligible=reason is None, reason=reason, explanation=explanation)
            if economics_source and 'price_economics.read' in permissions(user):
                candidate['economics_source'] = economics_source
            if price_source and 'finance.read' in permissions(user):
                candidate['price_source'] = price_source
            if row.kind == 'promo' and 'finance.read' not in permissions(user):
                for side in ('before', 'after'):
                    if isinstance(candidate[side], dict):
                        candidate[side] = {key: value for key, value in candidate[side].items() if key == 'joined'}
                if reason:
                    candidate['reason'] = 'Проверьте условия акции с руководителем'
                candidate['explanation'] = mp_actions.MANUAL_PROMO_EXIT if manual_exit else None
            if manual_exit:
                candidate['requires_manual_handling'] = True
            items.append(candidate)
            if candidate['eligible']:
                payload['autopilot'] = {'rule_id': row.id, 'rule_version': row.configuration_version,
                                        'proposal_hash': key, 'source': 'autopilot', 'target_ref': item['target_ref']}
                drafts.append(SimpleNamespace(provider=row.provider, kind=kind, subject=item['title'], payload=payload,
                                              proof=proof, economics_source=economics_source,
                                              economics_token=economics_token, price_source=price_source,
                                              economics_margin=row.settings.get('min_margin_pct')))

        version = row.version
    value = dict(rule_id=row.id, version=version, items=items, next_cursor=next_cursor, external_requests=0)
    value['preview_hash'] = digest({**value, 'cursor': cursor})
    return value, drafts


def generate(db, user, row, cursor='', preview_hash=None):
    access(user, True)
    bid_rule = isinstance(row, Policy) and row.kind == 'ads_bid'
    if bid_rule and 'ads_bid.write' not in permissions(user):
        raise HTTPException(403, 'Нет права создавать черновики биддера WB')
    if isinstance(row, Rule):
        enabled = row.enabled
    else:
        enabled = row.mode == SAFE_MODE
    if not enabled:
        raise HTTPException(409, 'Включите правило перед созданием черновиков')
    preview, drafts = trial(db, user, row, cursor)
    if preview_hash is not None and preview_hash != preview['preview_hash']:
        raise HTTPException(409, 'Источники изменились; повторите пробный прогон')
    if isinstance(row, Rule):
        from .automation import run_rule
        # The stock core owns deduplication, deadlines, task events and closure.
        result = run_rule(db, row, user, sku_ids=[item['subject'] for item in preview['items']], create_only=True)
        return {'items': [], 'batch_id': None, 'tasks_created': result['created']}
    tasks_created = 0
    for body in [body for body in drafts if body.kind == 'task']:
        from .sla import deadline_for_task
        from .task_transitions import record_created
        ref = row.id + ':' + body.payload['autopilot']['target_ref']
        exists = db.scalar(select(Task.id).where(Task.tenant_id == user['tenant_id'], Task.source == 'autopilot.content',
            Task.object_ref == ref, Task.status.not_in(('done', 'cancelled'))).limit(1))
        if exists:
            continue
        due, snapshot = deadline_for_task(db, user['tenant_id'], now())
        name = mp_action_safety.display_product(db, user['tenant_id'], body.subject, body.payload, row.provider,
                                                with_photo=False, card_title=body.payload['title'])['name']
        task = Task(tenant_id=user['tenant_id'], title=('Подготовить публикацию: ' + name)[:200],
            role='designer', source='autopilot.content', object_ref=ref, due_at=due, sla_snapshot=snapshot)
        db.add(task)
        record_created(db, task, mode='rule', source_kind='autopilot.content', actor=user['id'])
        log(db, user, 'autopilot.task_created', {'rule_id': row.id, 'task_id': task.id})
        tasks_created += 1
    drafts = [body for body in drafts if body.kind != 'task']
    hashes = [body.payload['autopilot']['proposal_hash'] for body in drafts]
    existing = set(db.scalars(select(MPAction.payload['autopilot']['proposal_hash'].as_string()).where(
        MPAction.tenant_id == user['tenant_id'], MPAction.payload['autopilot']['rule_id'].as_string() == row.id,
        MPAction.status != 'obsolete',
        MPAction.payload['autopilot']['proposal_hash'].as_string().in_(hashes)))) if hashes else set()
    drafts = [body for body in drafts if body.payload['autopilot']['proposal_hash'] not in existing]
    if drafts:
        target = MPAction.payload['autopilot']['target_ref'].as_string()
        deferred = set(db.scalars(select(target).where(MPAction.tenant_id == row.tenant_id,
            MPAction.payload['autopilot']['rule_id'].as_string() == row.id, MPAction.status == 'deferred',
            target.in_([body.payload['autopilot']['target_ref'] for body in drafts]))))
        drafts = [body for body in drafts if body.payload['autopilot']['target_ref'] not in deferred]
    if bid_rule and drafts:
        target = MPAction.payload['autopilot']['target_ref'].as_string()
        active = set(db.scalars(select(target).where(
            MPAction.tenant_id == row.tenant_id, MPAction.payload['autopilot']['rule_id'].as_string() == row.id,
            target.in_([body.payload['autopilot']['target_ref'] for body in drafts]),
            MPAction.status.in_(('draft', 'confirmed', 'running')))))
        drafts = [body for body in drafts if body.payload['autopilot']['target_ref'] not in active]
    if isinstance(row, Policy) and row.settings.get('reply_triggers'):
        source = MPAction.payload['source_id'].as_string()
        sources = [body.payload['source_id'] for body in drafts]
        answered = set(db.execute(select(MPAction.kind, source).where(
            MPAction.tenant_id == row.tenant_id, MPAction.provider == row.provider,
            MPAction.kind.in_(('review_reply', 'question_answer')), source.in_(sources),
            MPAction.status.in_(('draft', 'deferred', 'confirmed', 'running', 'done', 'verify_failed')))).all()) if sources else set()
        drafts = [body for body in drafts if (body.kind, body.payload['source_id']) not in answered]
    for body in drafts:
        if body.proof is not None:
            evidence, _ = price_economics.record(db, user, body.payload['sku_id'], body.provider,
                                                 SimpleNamespace(**body.proof))
            body.payload['economics_evidence_id'] = evidence.id
    result = mp_actions.create(db, user, drafts, commit=False, bidder=bid_rule) if drafts else {'items': [], 'batch_id': None}
    row.last_run_at = now()
    row.last_result = {'scanned': len(preview['items']), 'created': len(result['items']), 'external_writes': 0}
    row.cursor = preview['next_cursor']
    log(db, user, 'autopilot.drafts_created', {'rule_id': row.id, 'ids': [item['id'] for item in result['items']]})
    return {**result, 'tasks_created': tasks_created}


def decisions(db, user, *, provider=None, kind=None, rule_id=None, status=None, cursor=None, limit=50, decorate=True,
              identity=None, only_attention=False):
    access(user)
    mp_actions.access(user)
    filters = dict(provider=provider, kind=kind, rule_id=rule_id, status=status)
    if only_attention:
        filters['only_attention'] = True
    fingerprint = pagination.fingerprint('autopilot-decisions', user['tenant_id'], user['id'], user['roles'],
                                         sorted(permissions(user)), filters)
    query = scoped_actions(user)
    for field in ('provider', 'kind', 'status'):
        if filters[field] is not None:
            query = query.where(getattr(MPAction, field) == filters[field])
    if status is None:
        query = query.where(MPAction.status != 'deferred')
    if identity:
        query = query.where(MPAction.id == identity)
    if rule_id:
        query = query.where(MPAction.payload['autopilot']['rule_id'].as_string() == rule_id)
    from sqlalchemy import and_, or_
    from . import attention_rules, dd2_attention
    at = now()
    bookmark = None
    if cursor:
        try:
            bookmark = pagination.decode(cursor, fingerprint)
        except pagination.CursorError:
            raise HTTPException(422, 'Недействительный курсор') from None
        at = bookmark.as_of
    query = query.where(MPAction.created_at <= at)
    settings = attention_rules.read(db, user)
    marks = {status: signal for status in dd2_attention.ERRORS if (signal := dd2_attention.error(settings, status))}
    marked = MPAction.status.in_(marks)
    attention_total = db.scalar(query.with_only_columns(func.count()).where(marked)) if marks else 0
    if only_attention:
        query = query.where(marked)
    if bookmark:
        query = query.where(or_(MPAction.created_at < bookmark.created_at,
            and_(MPAction.created_at == bookmark.created_at, MPAction.id < bookmark.identity)))
    rows = list(db.execute(mp_actions.list_projection(query).order_by(MPAction.created_at.desc(), MPAction.id.desc()).limit(limit+1)))
    more, rows = len(rows) > limit, rows[:limit]
    token = pagination.encode(pagination.Cursor(rows[-1][0].created_at, rows[-1][0].id, at, fingerprint)) if more else None
    items = [mp_actions.list_output(row, db if decorate else None, user=user) for row in rows]
    for row in items:
        row['attention'] = marks.get(row['status'])
    return {'items': items, 'next_cursor': token, 'attention_total': attention_total}


def journal(db, user, identity):
    access(user)
    row = mp_actions.get(db, user, identity)
    events = db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'],
        Audit.detail['id'].as_string() == row.id, Audit.action.like('mp_action.%')).order_by(Audit.created_at, Audit.id))
    # No fresh marketplace read. A dry run has no verified readback.
    readback = row.response.get('readback') or row.response.get('actual')
    return {'item': mp_actions.output(row, db, user=user),
            'events': [dict(id=e.id, action=e.action, actor=mp_actions.safety.actor_name(db,row.tenant_id,e.actor),
                            created_at=e.created_at, deferred_until=e.detail.get('deferred_until'),
                            early_return=e.detail.get('early_return', False),
                            reason=e.detail.get('defer_reason') or (e.detail.get('error') if e.action == 'mp_action.obsolete' else None))
                       for e in events],
            'readback': readback if isinstance(readback, dict) else None,
            'readback_reason': None if isinstance(readback, dict) else 'Сухой прогон: чтение площадки не выполнялось' if row.status == 'dry_run_ok' else 'Нет сохранённого результата чтения площадки'}


def signals(db, user, cursor=None, limit=50, only_attention=False):
    access(user)
    from .task_visibility import query_visible_tasks
    from sqlalchemy import and_, or_
    query = query_visible_tasks(user).where(or_(Task.source.startswith('sales_signal_', autoescape=True),
        Task.source.in_(('sales.decision', 'autopilot.content', 'stock_low'))), Task.status.not_in(('done', 'cancelled')))
    fingerprint = pagination.fingerprint('autopilot-signal-tasks', user['tenant_id'], user['id'], user['roles'],
                                         sorted(permissions(user)), {'only_attention': True} if only_attention else {})
    at = now()
    bookmark = None
    if cursor:
        try:
            bookmark = pagination.decode(cursor, fingerprint)
        except pagination.CursorError:
            raise HTTPException(422, 'Недействительный курсор') from None
        at = bookmark.as_of
    query = query.where(Task.created_at <= at)
    warnings = signal_task_attention(db, user, query)
    if only_attention:
        query = query.where(Task.id.in_(warnings))
    if bookmark:
        query = query.where(or_(Task.created_at < bookmark.created_at,
            and_(Task.created_at == bookmark.created_at, Task.id < bookmark.identity)))
    rows = list(db.scalars(query.order_by(Task.created_at.desc(), Task.id.desc()).limit(limit+1)))
    more, rows = len(rows) > limit, rows[:limit]
    token = pagination.encode(pagination.Cursor(rows[-1].created_at, rows[-1].id, at, fingerprint)) if more else None
    items = [{key: getattr(row, key) for key in ('id', 'title', 'source', 'status', 'created_at')} for row in rows]
    for item in items:
        item['attention'] = warnings.get(item['id'])
    return {'items': items, 'next_cursor': token, 'attention_total': len(warnings)}


def signal_task_attention(db, user, query):
    from sqlalchemy import inspect
    from ..signal_models import SalesSignalEvaluation as Evaluation
    from . import attention_rules, dd2_attention, sales_signals

    if db.get_bind().dialect.name == 'sqlite' and not inspect(db.connection()).has_table(Evaluation.__tablename__):
        return {}
    ids = query.with_only_columns(Task.id).where(Task.source.startswith('sales_signal_', autoescape=True))
    latest = select(Evaluation.task_id, Evaluation.snapshot, func.row_number().over(
        partition_by=Evaluation.task_id, order_by=(Evaluation.created_at.desc(), Evaluation.id)).label('rank')).where(
        Evaluation.tenant_id == user['tenant_id'], Evaluation.task_id.in_(ids)).subquery()
    settings = attention_rules.read(db, user)
    warnings = {}
    for identity, snapshot in db.execute(select(latest.c.task_id, latest.c.snapshot).where(latest.c.rank == 1)):
        evidence = sales_signals.redact(snapshot, user)
        if signal := dd2_attention.strongest(dd2_attention.sales_signal(settings, row) for row in evidence['signals']):
            warnings[identity] = signal
    return warnings
