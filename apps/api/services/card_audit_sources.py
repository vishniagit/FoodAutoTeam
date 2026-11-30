"""Request-local, batched inputs to the SKU audit. Reads stored facts only."""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import and_, case, func, or_, select

from ..ads_search_models import MarketplaceAdCluster as Cluster
from ..autopilot_models import AutopilotPolicy
from ..content_quality_models import ContentRequirement
from ..food_models import FoodSpecification
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream
from ..models import now
from ..report_schemas import ReportPeriod
from ..review_analysis_models import ReviewLexicon
from ..workspace_models import ContentCard, Review
from . import (
    ads_search, attention_rules, calc_settings, content_v2, funnel_v2, lost_revenue,
    marketplace_price_rules as prices, marketplace_promo_rules as promos, platform_feedback,
    price_economics, review_analysis, workspace_v2,
)
from .marketplace_data_policy import business_day
from .marketplace_analytics_data import offer_pairs
from .product_pulse import number, ratio
from .money_v2 import previous


def offer_key(row):
    return row.account_id, row.external_sku


def by_pair(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[offer_key(row)].append(row)
    return grouped


def latest(db, query, partition, order, limit=1):
    ranked = query.with_only_columns(Fact.id, func.row_number().over(
        partition_by=partition, order_by=order).label('rank')).subquery()
    return db.scalars(select(Fact).join(ranked, ranked.c.id == Fact.id)
                      .where(ranked.c.rank <= limit).order_by(ranked.c.rank, Fact.id))


def funnel_period(bucket):
    period = bucket.get('period') or {}
    try:
        start = date.fromisoformat(str(period['start'])[:10])
        end = date.fromisoformat(str(period['end'])[:10])
    except (KeyError, TypeError, ValueError):
        return None
    return (start, end) if start <= end else None


def funnel_slices(rows, window):
    """Find an exact, disjoint cover of the window in persisted snapshot periods."""
    periods = defaultdict(dict)
    for row in rows:
        for section in ('selected', 'past'):
            bucket = (row.raw or {}).get(section) or {}
            period = funnel_period(bucket)
            if period and window.since <= period[0] <= period[1] <= window.until:
                start, end = period
                periods[start].setdefault(end, bucket)
    complete = {window.until + timedelta(days=1): []}
    for start in sorted(periods, reverse=True):
        for end, bucket in sorted(periods[start].items(), reverse=True):
            if (next_day := end + timedelta(days=1)) in complete:
                complete[start] = [bucket, *complete[next_day]]
                break
    return complete.get(window.since, [])


def funnel_totals(selected):
    if not all(selected):
        return None, None
    totals = {}
    for field in ('openCount', 'cartCount', 'orderCount'):
        values = [number(row.get(field)) for slices in selected for row in slices]
        totals[field] = sum(values) if all(value is not None and value >= 0 for value in values) else None

    def conversion(top, base):
        if totals[top] is None or totals[base] is None:
            return None
        return funnel_v2.percent(totals[top], totals[base])
    return conversion('cartCount', 'openCount'), conversion('orderCount', 'cartCount')


def funnel_snapshot(offers, facts, window):
    return funnel_totals([funnel_slices(facts[offer_key(offer)], window) for offer in offers])


def funnel_weeks(offers, facts, window):
    """Pick the latest pair of adjacent weeks captured together on every offer."""
    captures = []
    for offer in offers:
        matching = {}
        for row in facts[offer_key(offer)]:
            raw = row.raw or {}
            selected, past = raw.get('selected') or {}, raw.get('past') or {}
            current, baseline = funnel_period(selected), funnel_period(past)
            if (current and baseline and window.since <= current[1] <= window.until
                    and current[1] - current[0] == baseline[1] - baseline[0] == timedelta(days=6)
                    and current[0] - baseline[1] == timedelta(days=1)):
                matching.setdefault((current, baseline), (selected, past))
        captures.append(matching)
    common = set.intersection(*(set(rows) for rows in captures))
    if not common:
        return None
    periods = max(common)
    current, past = zip(*(rows[periods] for rows in captures))
    return periods, funnel_totals([[row] for row in current]), funnel_totals([[row] for row in past])


class AuditSources:
    def __init__(self, db, user, skus, offers, selected, window, money, at=None):
        self.db, self.user, self.tenant = db, user, user['tenant_id']
        self.at = at or now()
        self.window = window
        start, end = previous(window.since, window.until)
        self.previous = ReportPeriod(since=start, until=end)
        self.settings = attention_rules.read(db, user)
        self.money = money
        self.offers = offers
        self.skus = {sku.id: sku for sku in skus}
        self.ids = sorted({key[0] for key in selected})
        self.selected = [offer for key in selected for offer in offers[key]]
        self.selection = offer_pairs(Fact.account_id, Fact.external_sku, map(offer_key, self.selected))
        self.providers = {key[1] for key in selected}
        self.check_settings = {provider: {
            name: calc_settings.get(db, self.tenant, 'card_audit.' + name, provider)
            for name in ('negative_growth_pp', 'conversion_drop_pp', 'position_drop', 'margin_min_pct',
                         'bid_cpo_multiplier', 'content_low_rating', 'document_warning_days')}
            for provider in self.providers}
        self.provider_by_offer = {offer_key(offer): provider for (_, provider), rows in offers.items() for offer in rows}
        self.wb_cards = content_v2.latest_cards(db, self.tenant) if 'wb' in self.providers else {}
        self.ozon_cards = content_v2.ozon_cards(db, self.tenant) if 'ozon' in self.providers else {}
        self.ym_cards = {(account.id, str(card['offer']['offerId'])): (card['offer'], updated)
                         for account, updated, rows in content_v2.latest_rows(db, self.tenant, 'ym')
                         for card in rows if (card.get('offer') or {}).get('offerId')} if 'ym' in self.providers else {}
        self.load_content()
        self.load_funnel()
        self.load_feedback()
        self.load_ads()
        self.load_stock()
        if money:
            self.ads_config = {key: calc_settings.get(db, self.tenant, 'ads.' + key, 'wb')
                               for key in ('position_max', 'target_cpo')}
            self.load_prices()

    def facts(self, kind, keys=None):
        scope = self.selection if keys is None else offer_pairs(Fact.account_id, Fact.external_sku, keys)
        return select(Fact).where(Fact.tenant_id == self.tenant, Fact.kind == kind, scope)

    def subject(self, key):
        identity, provider = key
        names = {card.get('subjectName') for offer in self.offers[key]
                 if (card := self.wb_cards.get(offer_key(offer), ({}, None))[0]) and card.get('subjectName')}
        category = self.skus[identity].category
        if provider == 'wb' and len(names) == 1:
            return names.pop()
        return category or None

    def cohort(self, key):
        # Keep the WB subject and the internal category as distinct dimensions.
        if key[1] == 'wb':
            subjects = {card.get('subjectName') for offer in self.offers[key]
                        if (card := self.wb_cards.get(offer_key(offer), ({}, None))[0]) and card.get('subjectName')}
            if len(subjects) == 1:
                return ('subject', next(iter(subjects)))
            if len(subjects) > 1:
                return None
        category = self.skus[key[0]].category
        return ('category', category) if category else None

    def load_content(self):
        db, tenant = self.db, self.tenant
        self.cards = {}
        for row in db.scalars(select(ContentCard).where(ContentCard.tenant_id == tenant,
                ContentCard.sku_id.in_(self.ids)).order_by(ContentCard.updated_at.desc(), ContentCard.id.desc())):
            self.cards.setdefault((row.sku_id, row.channel), row)
        self.requirements = {(row.channel, row.category): row for row in db.scalars(select(ContentRequirement).where(
            ContentRequirement.tenant_id == tenant))}
        self.food = {row.sku_id: row for row in db.scalars(select(FoodSpecification).where(
            FoodSpecification.tenant_id == tenant, FoodSpecification.sku_id.in_(self.ids)))}

    def load_funnel(self):
        db, tenant = self.db, self.tenant
        cohort_keys = [key for key in self.offers if key[1] in self.providers]
        accounts = {offer.account_id for key in cohort_keys for offer in self.offers[key]}
        latest_facts = by_pair(funnel_v2.latest_facts(db, tenant, sorted(accounts)))
        self.funnel_facts = by_pair(db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'funnel',
            Fact.account_id.in_(accounts), Fact.day.between(min(self.previous.since, self.window.until - timedelta(days=14)),
                                                           self.window.until + timedelta(days=7)))
            .order_by(Fact.day.desc(), Fact.updated_at.desc(), Fact.id.desc())))
        metrics = workspace_v2.metrics(db, tenant, sorted({k[0] for k in cohort_keys}), self.window.since, self.window.until)
        self.funnel_values, self.rating, self.returns = {}, {}, {}
        self.peers = defaultdict(list)
        for key in cohort_keys:
            rows = [obs[0] for offer in self.offers[key] if (obs := latest_facts.get(offer_key(offer)))]
            ratings = [number((row.raw.get('product') or {}).get('productRating')) for row in rows]
            if len(self.offers[key]) == 1 and ratings and ratings[0] and 0 < ratings[0] <= 5:
                self.rating[key] = (ratings[0], rows[0].day)
            channel = metrics[key[0]]['channels'].get(key[1], {})
            self.returns[key] = ratio(channel.get('returns'), channel.get('units'), 100) if channel.get('sales_complete') else None
            if cohort := self.cohort(key):
                self.peers[key[1], cohort].append(key)

    def funnel_for(self, key, period):
        cache_key = (key, period.since, period.until)
        if cache_key not in self.funnel_values:
            slices = [funnel_slices(self.funnel_facts[offer_key(offer)], period) for offer in self.offers[key]]
            self.funnel_values[cache_key] = (all(slices), funnel_totals(slices))
        return self.funnel_values[cache_key]

    def funnel_comparison(self, key):
        exact, current = self.funnel_for(key, self.window)
        past_exact, past = self.funnel_for(key, self.previous)
        if not (exact and past_exact):
            weekly = funnel_weeks(self.offers[key], self.funnel_facts, self.window)
            if weekly:
                (current_dates, past_dates), current, past = weekly
                return current, past, current_dates, past_dates, True
        return current, past, (self.window.since, self.window.until), (self.previous.since, self.previous.until), False

    def load_feedback(self):
        db, user = self.db, self.user
        self.feedback = defaultdict(list)
        lexicon = db.scalar(select(ReviewLexicon).where(ReviewLexicon.tenant_id == self.tenant))
        self.lexicon = {'topics': lexicon.topics if lexicon else review_analysis.DEFAULT_TOPICS}
        self.feedback_sources = {(stream.account_id, stream.kind): stream for stream in db.scalars(select(Stream).where(
            Stream.tenant_id == self.tenant, Stream.account_id.in_([o.account_id for o in self.selected]),
            Stream.kind.in_(('reviews', 'questions'))))}
        # The same deduplication and response state as the feedback screen. Include old
        # open items even when the rating comparison uses a much shorter window.
        query = platform_feedback.fact_query(user, db).where(
            self.selection,
            or_(Fact.day >= self.previous.since, Review.status.in_(platform_feedback.OPEN),
                and_(Fact.kind == 'reviews', Review.status.is_(None),
                     or_(Fact.raw['state'].as_string().is_(None), Fact.raw['state'].as_string() == 'none')),
                and_(Fact.kind == 'questions', Fact.category.in_(platform_feedback.OPEN))))
        facts = query.with_only_columns(Fact.id, Fact.kind, Fact.category, Fact.day, Fact.raw, Fact.quantity,
            Account.provider, platform_feedback.fact_sku(), Review.status, Review.safety_flag, maintain_column_froms=True)
        for identity, kind, category, day, raw, quantity, provider, sku_id, status, safety in db.execute(facts):
            raw = raw or {}
            text, rating = platform_feedback.review_fields(raw, kind, quantity)
            state = platform_feedback.fact_feedback_state(category, status, raw.get('state'), raw.get('answer'),
                raw.get('createdDate') or raw.get('createdAt'), raw.get('answerDeadline'), platform_feedback.stamp(day), self.at)
            self.feedback[sku_id, provider].append((day, {**state, 'id': 'fact:' + identity,
                'kind': 'review' if kind == 'reviews' else 'question', 'rating': rating, 'text': text}, bool(safety)))
        old = platform_feedback.legacy_query(user, db).where(Review.sku_id.in_(self.ids), or_(
            Review.created_at >= platform_feedback.stamp(self.previous.since), Review.status.in_(platform_feedback.OPEN)))
        legacy = old.with_only_columns(Review.id, Review.sku_id, Review.status, Review.created_at, Review.rating,
            Review.text, Review.safety_flag, platform_feedback.legacy_provider(),
            maintain_column_froms=True)
        for identity, sku_id, status, created, rating, text, safety, provider in db.execute(legacy):
            state = platform_feedback.legacy_feedback_state(status, None, created)
            self.feedback[sku_id, provider].append((state['created_at'].date(), {**state,
                'id': 'review:' + identity, 'kind': 'review', 'rating': rating, 'text': text}, safety))

    def load_ads(self):
        db, tenant = self.db, self.tenant
        self.cluster = defaultdict(dict)
        self.ads = defaultdict(list)
        self.bids, self.states = {}, {}
        wb = [offer_key(o) for o in self.selected if self.provider_by_offer[offer_key(o)] == 'wb']
        if not wb:
            return
        for row in db.scalars(select(Cluster).where(Cluster.tenant_id == tenant,
                offer_pairs(Cluster.account_id, Cluster.external_sku, wb),
                Cluster.day.between(self.previous.since, self.window.until))):
            self.cluster[offer_key(row)].setdefault((row.campaign_id, row.phrase), []).append(row)
        snapshots = []
        for row in db.scalars(select(Fact).where(Fact.tenant_id == tenant,
                offer_pairs(Fact.account_id, Fact.external_sku, wb), or_(
                    Fact.kind == 'ads_cluster_list', Fact.kind == 'ads_cluster_bids',
                    (Fact.kind == 'ads') & Fact.day.between(self.window.since, self.window.until)))
                .order_by(Fact.updated_at, Fact.id)):
            if row.kind == 'ads':
                self.ads[offer_key(row)].append(row)
            elif row.kind == 'ads_cluster_bids' and row.raw.get('phrase'):
                self.bids[row.account_id, row.category, row.external_sku, row.raw['phrase']] = row.amount
            elif row.kind == 'ads_cluster_list':
                snapshots.append(row)
        self.states = ads_search.cluster_states(snapshots)

    def load_stock(self):
        db = self.db
        self.loss = defaultdict(list)
        for entry in lost_revenue.estimates(db, self.user, self.ids, self.window):
            self.loss[entry.offer.sku_id, entry.provider].append(entry)
        from ..domains.workspace_v2 import supply_cover, supply_inputs, supply_line
        self.stock_window, basis, _, products = supply_inputs(db, self.user)
        start, end = self.stock_window
        velocity_days = (end - start).days + 1
        selected = set(self.ids)
        self.supply = {}
        for product in products:
            identity = product['id']
            if identity not in selected:
                continue
            line = supply_line(product, basis)
            channels = product.get('account_channels') or product['channels']
            covers = supply_cover(channels, velocity_days) if product['unit_factor_confirmed'] else {}
            pipeline = line.get('pipeline', {})
            deadline = pipeline.get('order_by')
            needs_order = bool(deadline and deadline <= end.isoformat()) or (number(pipeline.get('net_need')) or 0) > 0
            for provider in self.providers:
                keys = [key for key, row in channels.items() if row.get('provider', key) == provider]
                cover = min((covers[key] for key in keys if key in covers), default=None)
                needs = [row['need'] for row in pipeline.get('channels', ()) if row['provider'] == provider]
                self.supply[identity, provider] = (cover, all(key in covers for key in keys),
                                                  line['lead_days'], line['target_days'], needs_order and any(needs))

    def load_prices(self):
        db, tenant = self.db, self.tenant
        partition = (Fact.account_id, Fact.external_sku)
        order = (Fact.updated_at.desc(), Fact.id.desc())
        self.price_facts = {offer_key(row): row for row in latest(db, self.facts('prices'), partition, order)}
        self.current = {key: prices.parse_current_price(row, self.provider_by_offer[key])
                        for key, row in self.price_facts.items()}
        day = business_day(self.at)
        since = day - timedelta(days=calc_settings.get(db, tenant, 'prices.spp_sales_days', 'wb'))
        wb = [key for key in self.current if self.provider_by_offer[key] == 'wb']
        ozon = [key for key in self.current if self.provider_by_offer[key] == 'ozon']
        self.samples = defaultdict(list)
        for provider, scope, field in (('wb', wb, 'date'), ('ozon', ozon, 'accrual_date')):
            if not scope:
                continue
            query = self.facts('sales', scope).where(Fact.category == 'sale', Fact.day.between(since, day))
            for row in latest(db, query, partition, (Fact.day.desc(), Fact.raw[field].as_string().desc().nulls_last(), *order)):
                if sample := prices.price_sample(row, provider):
                    self.samples[offer_key(row)] = sample
        floor_rows = prices.floor_rows(db, self.user, self.ids)['items']
        self.floors = {(row['sku_id'], row['provider']): row['effective'] for row in floor_rows}
        self.margin_policies = attention_rules.policy_targets(db, self.user, self.ids)
        self.policies = {(row.kind, row.provider): row for row in db.scalars(select(AutopilotPolicy).where(
            AutopilotPolicy.tenant_id == tenant, AutopilotPolicy.kind.in_(('price', 'promo', 'ads_bid')),
            AutopilotPolicy.mode != 'disabled'))}
        self.economics = price_economics.RateContext(db, tenant, self.at, [self.skus[i] for i in self.ids])
        self.promo_items = defaultdict(list)
        self.load_promos()

    def load_promos(self):
        db, tenant = self.db, self.tenant
        aids = {o.account_id for o in self.selected}
        streams = {row.account_id: row for row in db.scalars(select(Stream).where(
            Stream.tenant_id == tenant, Stream.kind == 'promo_items', Stream.account_id.in_(aids)))}
        selected = {offer_key(o) for o in self.selected}
        for fact, account in promos.calendar(db, tenant, self.at, accounts=sorted(aids)):
            end = promos.moment(fact.raw.get('endDateTime') or fact.raw.get('endDate'))
            start = promos.moment(fact.raw.get('startDateTime') or fact.raw.get('startDate'))
            if not start or not end or not promos.promo_capture.utc(start) <= self.at <= promos.promo_capture.utc(end):
                continue
            state = promos.snapshot_state(db, fact, account, streams=streams)
            for offer, _, item in promos.page(db, fact, account, state):
                if offer is not None and offer_key(offer) in selected:
                    self.promo_items[offer_key(offer)].append((fact, account, item))
