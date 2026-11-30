"""Apply stored marketplace pages and persist normalized facts."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import delete, select, update
from ..marketplace_work_models import MarketplaceStream as Stream, MarketplaceJob as Job, MarketplacePage as Page, MarketplaceOffer as Offer, MarketplaceFact as Fact
from ..connectors.marketplace_work import content_row
from ..connectors import ads_search
from ..connectors.http import ResponseError
from . import marketplace_reports as legacy
from . import promo_capture
from .audit import log
from .operations import exception_task, resolve_task, emit
from .marketplace_work_reports import stock_indicators
from .marketplace_work_common import digest, coverage


def upsert_offer(db, account, sku, article='', name='', barcodes=None, authoritative=False, product_id=None):
    if not sku or len(str(sku)) > 120: raise ResponseError('missing_sales_sku')
    product_id = str(product_id) if product_id else None
    offer = db.scalar(select(Offer).where(Offer.tenant_id == account.tenant_id, Offer.account_id == account.id, Offer.external_sku == str(sku)).with_for_update())
    if not offer:
        offer = Offer(tenant_id=account.tenant_id, account_id=account.id, external_sku=str(sku), article=article[:200],
                      name=name[:500], barcodes=barcodes or [], product_id=product_id)
        db.add(offer); db.flush()
    else:
        changes = {}
        if article and article[:200] != offer.article: changes['article'] = article[:200]
        if name and (authoritative or not offer.name) and name[:500] != offer.name: changes['name'] = name[:500]
        if barcodes is not None and barcodes != offer.barcodes: changes['barcodes'] = barcodes
        if product_id is not None and product_id != offer.product_id: changes['product_id'] = product_id
        if changes:
            changed = db.execute(update(Offer).where(Offer.id == offer.id, Offer.tenant_id == offer.tenant_id, Offer.version == offer.version).values(**changes, version=Offer.version+1).execution_options(synchronize_session=False))
            if not changed.rowcount: raise ResponseError('offer_version_conflict')
            db.refresh(offer)
    return offer


def normalized_sales(provider, rows, since, until):
    if provider == 'wb':
        unique = {}
        for raw in rows:
            key = (str(raw.get('saleID')), str(raw.get('nmId')), str(raw.get('barcode', '')))
            old = unique.get(key)
            if old is None or str(raw.get('lastChangeDate', '')) >= str(old.get('lastChangeDate', '')): unique[key] = raw
        for key, raw in unique.items():
            records = legacy.wb_rows([raw], since, until)
            for record in records: yield digest(key), record, raw
    else:
        unique = {str(raw.get('accrual_id')): raw for raw in rows}
        for identity, raw in unique.items():
            if identity in ('None', ''): raise ResponseError('missing_ozon_operation_id')
            for i, product in enumerate((raw.get('posting') or {}).get('products', [])):
                records = legacy.ozon_rows([{**raw, 'posting': {'products': [product]}}], since, until)
                for record in records: yield identity+':'+str(i), record, raw


def save_fact(db, job, source_id, sku, day, category, amount, quantity, raw, warehouse=None, *, kind=None, normalizer_version=''):
    fact_kind = kind or job.kind
    fingerprint = digest(raw)
    fact = db.scalar(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id,
        Fact.kind == fact_kind, Fact.source_id == source_id).with_for_update())
    values = dict(external_sku=sku, day=day, category=category, amount=amount, quantity=quantity,
                  raw=raw, warehouse=warehouse, payload_hash=fingerprint, job_id=job.id, normalizer_version=normalizer_version)
    if fact:
        # A parser correction changes a fact even when the vendor JSON is identical.
        if any(getattr(fact, key) != value for key, value in values.items() if key not in ('job_id','normalizer_version')): fact.revision += 1
        for key, value in values.items(): setattr(fact, key, value)
    else: db.add(Fact(tenant_id=job.tenant_id, account_id=job.account_id, kind=fact_kind, source_id=source_id, **values))


def finish_capture(db, job, account, now):
    stream = db.scalar(select(Stream).where(Stream.id == job.stream_id, Stream.tenant_id == job.tenant_id))
    rows = []
    if job.kind != 'promo_items':
        for payload in db.scalars(select(Page.payload).where(Page.tenant_id == job.tenant_id, Page.job_id == job.id).order_by(Page.number)):
            rows.extend(payload)
            if len(rows) > 1_000_000: raise ResponseError('report_size_limit')
    if job.kind == 'promo_items':
        promo_capture.publish(db, account, stream, job)
    elif account.provider == 'ym':
        from .yandex_market import capture
        capture(db, job, account, rows)
    elif job.kind in ads_search.INTERVALS:
        from .ads_search_capture import capture
        capture(db, job, rows)
    elif job.kind == 'orders':
        from .marketplace_orders import capture
        capture(db, job, account, rows)
    elif job.kind == 'sales':
        # No page becomes visible until the complete window passes validation.
        report = legacy.build_report(account.provider, rows, job.since, job.until)
        records = list(normalized_sales(account.provider, rows, job.since, job.until))
        if account.provider == 'ozon':
            identities = {identity for identity, _, _ in records}
            for previous in db.scalars(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'sales', Fact.day >= job.since, Fact.day <= job.until)):
                if previous.source_id not in identities: db.delete(previous)
        for identity, record, raw in records:
            upsert_offer(db, account, record['sku'], record['article'], record['name'])
            sign = -1 if record['kind'] == 'return' else 1
            save_fact(db, job, identity, record['sku'], date.fromisoformat(record['day']), record['kind'],
                record['amount']*sign, record['quantity']*sign, raw)
        job.result = {'report': report, 'operations': report['operation_count']}
        if records:
            exception_task(db, job.tenant_id, 'marketplace_costs', account.id,
                f'Подтвердить себестоимость, расходы и сверку выручки {account.label}', 'finance')
    elif job.kind == 'catalog':
        for raw in rows:
            if account.provider == 'wb':
                upsert_offer(db, account, raw.get('nmID'), str(raw.get('vendorCode') or ''), str(raw.get('title') or ''),
                    sorted({str(code) for size in raw.get('sizes', []) for code in size.get('skus', [])}), authoritative=True)
            elif content_row(raw): continue  # Ozon card content, read by the content audit
            else:
                identities = {str(raw['sku'])} if raw.get('sku') else set()
                identities.update(str(source['sku']) for source in raw.get('sources', []) if source.get('sku'))
                if not identities: raise ResponseError('missing_sales_sku')
                for sku in identities:
                    upsert_offer(db, account, sku, str(raw.get('offer_id') or ''), str(raw.get('name') or ''),
                                 raw.get('barcodes', []), authoritative=True, product_id=raw.get('id') or raw.get('product_id'))
        from .assortment import import_assortment
        mapping = import_assortment(db, job.tenant_id)
        job.result = {'cards': len(rows), 'assortment': mapping}
    elif job.kind == 'stocks':
        # A successful full snapshot supersedes the active stock, never failed pages.
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'stocks'))
        seen = set()
        for raw in rows:
            if account.provider == 'wb':
                sku, size, warehouse = str(raw.get('nmId') or ''), str(raw.get('chrtId') or ''), str(raw.get('warehouseId') or '')
                categories = ('quantity', 'inWayToClient', 'inWayFromClient')
            else:
                sku, size, warehouse = str(raw.get('sku') or ''), 'fbo', str(raw.get('warehouse_id') or '')
                categories = tuple(key for key in raw if key.endswith('_stock_count') or key.startswith(('inbound_', 'outbound_')) or key == 'stock_not_being_sold')
                if 'available_stock_count' not in raw: raise ResponseError('missing_stock_quantity')
            if not sku or not size or not warehouse: raise ResponseError('invalid_stock_identity')
            key = (sku, size, warehouse)
            if key in seen: raise ResponseError('duplicate_stock_row')
            seen.add(key); upsert_offer(db, account, sku)
            for category in categories:
                quantity = raw.get(category)
                if quantity is None: continue
                if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0: raise ResponseError('invalid_stock_quantity')
                save_fact(db, job, digest([*key, category]), sku, legacy.today(), category, None, quantity, raw, str(raw.get('warehouseName') or raw.get('warehouse_name') or warehouse))
        job.result = {'rows': len(rows), 'batch_attribution': 'unknown'}
    elif job.kind == 'finance':
        for raw in rows:
            identity = raw.get('rrdId') if account.provider == 'wb' else raw.get('accrual_id')
            if identity in (None, ''): raise ResponseError('missing_finance_identity')
            # Preserve every operation and its source dates. Classification and
            # financial reconciliation are an explicit financier action.
            day = str(raw.get('rrDate') or raw.get('date') or raw.get('saleDt') or '')[:10]
            try: parsed = date.fromisoformat(day)
            except ValueError: raise ResponseError('invalid_finance_date') from None
            sku = str(raw.get('nmId') or '')
            save_fact(db, job, str(identity), sku, parsed, 'unclassified', None, None, raw)
        job.result = {'operations': len(rows), 'classification': 'required'}
        if rows: exception_task(db, job.tenant_id, 'marketplace_finance', account.id,
            f'Проверить финансовые операции {account.label} и подтвердить затраты периода', 'finance')
    elif job.kind == 'reviews':
        capture_reviews(db, job, account, rows)
    elif job.kind == 'questions':
        capture_questions(db, job, account, rows)
    elif job.kind == 'ads':
        capture_ads(db, job, account, rows)
    elif job.kind == 'funnel':
        capture_funnel(db, job, account, rows)
    elif job.kind == 'funnel_days':
        from .wb_funnel_days import capture
        capture(db, job, rows)
    elif job.kind == 'promos':
        # A snapshot of the promo calendar: one fact per promo.
        if account.provider == 'ozon':
            from .marketplace_ozon_promos import normalize
            rows = list(normalize(rows))
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'promos'))
        db.flush()
        for raw in rows:
            if not isinstance(raw.get('id'), int): raise ResponseError('invalid_promo')
            try: day = date.fromisoformat(str(raw.get('startDateTime'))[:10])
            except ValueError: raise ResponseError('invalid_promo_date') from None
            save_fact(db, job, str(raw['id']), '', day, str(raw.get('type') or ''), None, raw.get('inPromoActionTotal'), raw)
        job.result = {'promos': len(rows)}
        if rows:
            items_stream = db.scalar(select(Stream).where(Stream.tenant_id == job.tenant_id, Stream.account_id == account.id,
                                                         Stream.kind == 'promo_items', Stream.enabled.is_(True)))
            if items_stream and (account.provider != 'wb' or not items_stream.next_request_at):
                items_stream.next_run_at = now()
    elif job.kind == 'prices':
        capture_prices(db, job, account, rows)
    if job.kind in ('payments', 'funnel_days'):
        log(db, {'tenant_id': job.tenant_id, 'id': 'system:marketplace-sync'}, 'marketplace.capture_applied',
            {'job_id': job.id, 'account_id': account.id, 'kind': job.kind, 'since': str(job.since), 'until': str(job.until),
             'facts': job.result.get('operations', job.result.get('days', 0))})
    if job.kind in ('stocks', 'prices'):
        from .marketplace_analytics import save_snapshot
        save_snapshot(db, job)
    # Order history counts marketplace units without changing catalog workflows.
    if job.kind not in ('orders', 'promo_items', 'funnel_days'):
        for offer in db.scalars(select(Offer).where(Offer.tenant_id == job.tenant_id, Offer.account_id == account.id, Offer.sku_id.is_(None))):
            exception_task(db, job.tenant_id, 'marketplace_mapping', offer.id,
                f'Связать товар {account.provider.upper()}: {offer.name or offer.article or offer.external_sku}', 'product_manager')
    job.status, job.error, job.lease_token, job.lease_until = 'done', None, None, None
    db.flush()
    if job.kind in ('stocks', 'sales'):
        indicators = stock_indicators(db, job.tenant_id, [account.id])
        for (_, sku), indicator in indicators.items():
            ref = account.id+':'+sku
            # Stock-out tasks come from automation rule S2 (one per product and
            # marketplace); this only closes tasks raised by earlier versions.
            if indicator['risk'] != 'depleted':
                resolve_task(db, job.tenant_id, 'marketplace_stockout', ref)
    if job.kind == 'promo_items':
        stream.error, stream.error_since = None, None
    elif job.result.get('coverage_scope') == 'partial':
        if job.result.get('available_reports'): stream.last_success_at = now()
        stream.error = 'Часть отчётов Яндекс Маркета недоступна (NO_DATA). Показана только полученная часть; период не подтверждён полностью.'
        stream.error_since = stream.error_since or now()
        if stream.enabled:
            stream.next_run_at = now()+timedelta(days=1)
    else: stream.last_success_at, stream.error, stream.error_since = now(), None, None
    if stream.enabled and account.provider != 'ym' and job.kind in ('sales', 'finance', 'orders'):
        done = db.scalars(select(Job).where(Job.tenant_id == job.tenant_id, Job.stream_id == job.stream_id, Job.status == 'done')).all()
        end = legacy.today()
        if not coverage(done, end-timedelta(days=89), end): stream.next_run_at = now()
    resolve_task(db, job.tenant_id, 'marketplace_sync', stream.id)
    emit(db, job.tenant_id, 'marketplace.captured', {'job_id': job.id, 'kind': job.kind, 'account_id': account.id})


def money_value(value):
    try: return Decimal(str(value))
    except Exception: raise ResponseError('invalid_price') from None


def capture_prices(db, job, account, rows):
    """Current prices as a snapshot: one fact per offer, replaced on each load.

    WB: price before the seller's discount and after it. Ozon rows carry the
    seller article only, so they attach to every Ozon offer with that article."""
    db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'prices'))
    articles = defaultdict(list)
    if account.provider == 'ozon':
        for offer in db.scalars(select(Offer).where(Offer.tenant_id == job.tenant_id, Offer.account_id == account.id)):
            if offer.article: articles[offer.article].append(offer.external_sku)
    saved = set()
    for raw in rows:
        if account.provider == 'wb':
            sku, sizes = str(raw.get('nmID') or ''), raw.get('sizes') or []
            if not sku or not sizes: raise ResponseError('invalid_price_row')
            externals, amount = [sku], money_value(sizes[0].get('discountedPrice'))
        else:
            price = raw.get('price') or {}
            article = str(raw.get('offer_id') or '')
            if not article or 'price' not in price: raise ResponseError('invalid_price_row')
            externals = articles.get(article) or ['product:'+str(raw.get('product_id') or article)]
            amount = money_value(price.get('marketing_seller_price') or price.get('price'))
        for external in externals:
            if external in saved: continue
            saved.add(external)
            save_fact(db, job, external, external, legacy.today(), 'price', amount, None, raw)
    job.result = {'prices': len(saved)}


def feedback_snapshot(raw):
    from .marketplace_reply_rules import first_name
    value = {key: value for key, value in raw.items() if key != 'userName'}
    if name := first_name(raw.get('userName')):
        value['buyer_first_name'] = name
    return value


def capture_reviews(db, job, account, rows):
    """Store feedbacks as facts (rating history) and as reviews to answer.

    Only the buyer's first name may be retained for local replies. Food-safety words escalate a review.
    WB marks feedbacks that wait for the seller with state 'none'; others
    are published as is and need no answer.
    """
    if account.provider == 'ozon':
        from .marketplace_ozon_reviews import normalize
        rows = list(normalize(rows))
    from ..workspace_models import Review
    from .buyer_conversations import SAFETY
    from datetime import datetime as moment
    channel = {'wb': 'WB', 'ozon': 'Ozon'}[account.provider]
    linked = {o.external_sku: o.sku_id for o in db.scalars(select(Offer).where(Offer.tenant_id == job.tenant_id, Offer.account_id == account.id))}
    seen = set()
    for raw in rows:
        identity, rating = raw.get('id'), raw.get('productValuation')
        if not identity or isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5: raise ResponseError('invalid_review')
        if identity in seen: continue
        seen.add(identity)
        try: created = moment.fromisoformat(str(raw.get('createdDate')).replace('Z', '+00:00'))
        except ValueError: raise ResponseError('invalid_review_date') from None
        raw = feedback_snapshot(raw)
        sku = str((raw.get('productDetails') or {}).get('nmId') or '')
        save_fact(db, job, str(identity), sku, created.date(), 'review', None, rating, raw)
        text = '\n'.join(part for part in (raw.get('text') or '', 'Достоинства: '+raw['pros'] if raw.get('pros') else '', 'Недостатки: '+raw['cons'] if raw.get('cons') else '') if part)[:4000] or 'Без текста'
        answered = bool((raw.get('answer') or {}).get('text'))
        waiting = raw.get('state') in (None, 'none')
        unsafe = any(word in text.casefold() for word in SAFETY)
        review = db.scalar(select(Review).where(Review.tenant_id == job.tenant_id, Review.channel == channel, Review.source_id == str(identity)))
        if review is None:
            review = Review(tenant_id=job.tenant_id, channel=channel, source_id=str(identity), sku_id=linked.get(sku) or '', text=text, rating=rating,
                            safety_flag=unsafe, status='answered' if answered else 'escalated' if unsafe else 'new' if waiting else 'published')
            db.add(review); db.flush()
            if rating < 4 and not answered and waiting: emit(db, job.tenant_id, 'review.negative_received', {'review_id': review.id, 'safety_flag': unsafe})
        else:
            review.text, review.rating, review.safety_flag = text, rating, review.safety_flag or unsafe
            review.sku_id = linked.get(sku) or review.sku_id
            if answered and review.status not in ('answered', 'published', 'closed'): review.status = 'answered'
            elif not waiting and review.status == 'new': review.status = 'published'
    job.result = {'reviews': len(seen)}


def capture_funnel(db, job, account, rows):
    """A snapshot of the WB funnel: one fact per card for the last full week."""
    if account.provider == 'ozon':
        from .marketplace_ozon_funnel import normalize
        rows = list(normalize(rows, job.until))
    week_end = job.until-timedelta(days=1)
    scope = (Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'funnel')
    bucket = week_end + timedelta(days=6-week_end.weekday())
    if account.provider == 'wb':
        # The upstream request is rolling. Keep its actual end date, but retain
        # only the newest successful observation for each calendar week.
        scope += (Fact.day.between(bucket-timedelta(days=6), bucket),)
        newer_empty = select(Job.id).where(Job.tenant_id == job.tenant_id, Job.account_id == account.id,
            Job.kind == 'funnel', Job.status == 'done', Job.until > job.until,
            Job.until <= bucket+timedelta(days=1), Job.result['products'].as_integer() == 0,
            Job.result['superseded'].as_boolean().is_not(True))
        if db.scalar(select(Fact.id).where(*scope, Fact.day > week_end).limit(1)) or db.scalar(newer_empty.limit(1)):
            job.result = {'products': 0, 'superseded': True}
            return
    db.execute(delete(Fact).where(*scope))
    db.flush()
    seen = set()
    for raw in rows:
        product, statistic = raw.get('product') or {}, raw.get('statistic') or {}
        nm = product.get('nmId')
        if not nm or not isinstance(statistic, dict): raise ResponseError('invalid_funnel_row')
        if nm in seen: continue
        seen.add(nm)
        selected, past = statistic.get('selected') or {}, statistic.get('past') or {}
        keep = lambda p: {k: v for k, v in p.items() if k != 'wbClub'}
        upsert_offer(db, account, nm, str(product.get('vendorCode') or ''), str(product.get('title') or ''))
        key = f'{nm}:{bucket}' if account.provider == 'wb' else str(nm)
        save_fact(db, job, key, str(nm), week_end, 'week', Decimal(str(selected.get('orderSum') or 0)), selected.get('orderCount') or 0,
                  {'product': {k: product.get(k) for k in ('nmId', 'title', 'vendorCode', 'productRating', 'feedbackRating', 'stocks')},
                   'selected': keep(selected), 'past': keep(past)})
    job.result = {'products': len(seen)}


def capture_ads(db, job, account, rows):
    """Ad spend by campaign, day and product (all placements summed).

    amount is the spend, quantity the orders from ads; the window is replaced
    as a whole, so a corrected day does not keep stale numbers."""
    totals = {}
    for campaign in rows:
        advert = campaign.get('advertId')
        if not isinstance(advert, int): raise ResponseError('invalid_ad_campaign')
        for day in campaign.get('days') or []:
            try: when = date.fromisoformat(str(day.get('date'))[:10])
            except ValueError: raise ResponseError('invalid_ad_date') from None
            if not job.since <= when <= job.until: continue
            for app in day.get('apps') or []:
                for nm in app.get('nms') or []:
                    if not nm.get('nmId'): continue
                    t = totals.setdefault((advert, when, str(nm['nmId'])), {'advertId': advert, 'name': nm.get('name') or '', 'sum': Decimal(0),
                                          'views': 0, 'clicks': 0, 'atbs': 0, 'orders': 0, 'shks': 0, 'sum_price': Decimal(0)})
                    for key in ('views', 'clicks', 'atbs', 'orders', 'shks'): t[key] += int(nm.get(key) or 0)
                    for key in ('sum', 'sum_price'): t[key] += Decimal(str(nm.get(key) or 0))
    db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'ads',
                                  Fact.day >= job.since, Fact.day <= job.until))
    db.flush()
    for (advert, when, nm), t in totals.items():
        upsert_offer(db, account, nm)
        raw = {**t, 'sum': str(t['sum']), 'sum_price': str(t['sum_price'])}
        save_fact(db, job, f'{advert}:{when}:{nm}', nm, when, str(advert), t['sum'], t['orders'], raw)
    job.result = {'campaigns': len(rows), 'rows': len(totals), 'spend': str(sum((t['sum'] for t in totals.values()), Decimal(0)))}


def capture_questions(db, job, account, rows):
    """Store buyer questions as facts: category 'waiting' until answered.

    Every load reads all unanswered questions first, so a stored waiting
    question that is no longer among them was answered (or removed) on WB.
    """
    if account.provider == 'ozon':
        from .marketplace_ozon_questions import normalize
        rows = list(normalize(rows))
    from datetime import datetime as moment
    seen, waiting = set(), set()
    for raw in rows:
        identity = raw.get('id')
        if not identity or not isinstance(raw.get('text'), str): raise ResponseError('invalid_question')
        if identity in seen: continue
        seen.add(identity)
        try: created = moment.fromisoformat(str(raw.get('createdDate')).replace('Z', '+00:00'))
        except ValueError: raise ResponseError('invalid_question_date') from None
        raw = feedback_snapshot(raw)
        answered = bool((raw.get('answer') or {}).get('text'))
        closed = raw.get('state') == 'processed'
        if not answered and not closed: waiting.add(str(identity))
        sku = str((raw.get('productDetails') or {}).get('nmId') or '')
        save_fact(db, job, str(identity), sku, created.date(), 'answered' if answered else 'closed' if closed else 'waiting', None, None, raw)
    # WB returns the complete unanswered queue. Ozon returns a dated window:
    # an older question absent from that window has no confirmed new status.
    if account.provider == 'wb':
        for fact in db.scalars(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'questions', Fact.category == 'waiting')):
            if fact.source_id not in waiting: fact.category = 'closed'
    job.result = {'questions': len(seen), 'waiting': len(waiting)}
