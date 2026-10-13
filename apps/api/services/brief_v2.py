"""Morning brief: yesterday against the usual same weekday, and what needs attention."""
from .marketplace_reports import today as moscow_today
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select, func
from ..models import now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job
from ..security import permissions
from .marketplace_work import coverage
from .money_v2 import PROVIDERS


def products(n):
    word = 'товар' if n % 10 == 1 and n % 100 != 11 else 'товара' if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 'товаров'
    return f'{n} {word}'


def brief(db, user):
    tenant, allowed = user['tenant_id'], permissions(user)
    result = {'day': None, 'providers': [], 'attention': []}
    if 'marketplace_reports.read' in allowed:
        yesterday = moscow_today()-timedelta(days=1)
        same = [yesterday-timedelta(days=7*i) for i in range(1, 5)]
        accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
        rows = db.execute(select(Fact.account_id, Fact.day, Fact.category, func.sum(Fact.amount), func.sum(Fact.quantity)).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.day.in_([yesterday, *same])).group_by(Fact.account_id, Fact.day, Fact.category)).all()
        jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.kind == 'sales', Job.status == 'done', Job.until >= same[-1])))
        for account in accounts.values():
            values = {'now': [Decimal(0), 0], 'usual': [Decimal(0), 0]}
            for account_id, day, category, total, quantity in rows:
                if account_id != account.id: continue
                bucket = values['now' if day == yesterday else 'usual']
                sign = -1 if category == 'return' else 1
                bucket[0] += sign*abs(total or 0)
                if category != 'return': bucket[1] += abs(quantity or 0)
            mine = [j for j in jobs if j.account_id == account.id]
            result['providers'].append({'provider': account.provider, 'name': PROVIDERS.get(account.provider, account.provider),
                'complete': coverage(mine, yesterday, yesterday), 'usual_complete': all(coverage(mine, d, d) for d in same),
                'revenue': str(values['now'][0]), 'units': values['now'][1],
                'usual_revenue': str((values['usual'][0]/4).quantize(Decimal('1'))), 'usual_units': round(values['usual'][1]/4)})
        result['day'] = str(yesterday)
    if 'sales.read' in allowed:
        from . import signals_v2
        s = signals_v2.overview(db, user)
        lost = sum(Decimal(p['daily']) for p in s['stockouts'])
        if s['stockouts']: result['attention'].append({'key': 'stockouts', 'count': len(s['stockouts']), 'title': f'Нет в наличии на площадках: {products(len(s["stockouts"]))}', 'note': f'≈ {round(lost)} шт. продаж в день', 'href': '/sales/signals#stockouts', 'tone': 'error'})
        if s['own_stock']: result['attention'].append({'key': 'own_stock', 'count': len(s['own_stock']), 'title': f'Нет на складах Ozon: {products(len(s["own_stock"]))}', 'note': 'продаются только со своего склада — план поставок', 'href': '/supply/ozon', 'tone': 'warning'})
        from . import prices_v2
        red = {p['id'] for p in prices_v2.overview(db, user)['items'] if p.get('price_index') == 'RED' and p['units']}
        if red: result['attention'].append({'key': 'price_index', 'count': len(red), 'title': f'Невыгодная цена на Ozon: {products(len(red))}', 'note': 'дороже, чем у других продавцов — Ozon показывает реже', 'href': '/sales/prices/index', 'tone': 'warning'})
        from . import ads_v2
        costly = [p for p in ads_v2.overview(db, user)['items'] if Decimal(p['spend']) >= 1000 and (not p['orders'] or (p['drr'] and Decimal(p['drr']) >= 15))]
        if costly: result['attention'].append({'key': 'ads', 'count': len(costly), 'title': f'Дорогая реклама WB: {products(len(costly))}', 'note': f'{sum(Decimal(p["spend"]) for p in costly):.0f} ₽ за неделю — ДРР от 15 % или нет заказов', 'href': '/sales/ads', 'tone': 'warning'})
        if s['drops']: result['attention'].append({'key': 'drops', 'count': len(s['drops']), 'title': f'Упали продажи: {products(len(s["drops"]))}', 'note': 'за неделю против обычной', 'href': '/sales/signals#drops', 'tone': 'warning'})
        if s['one_region']: result['attention'].append({'key': 'one_region', 'count': len(s['one_region']), 'title': f'Почти весь остаток в одном регионе: {products(len(s["one_region"]))}', 'note': 'покупатели в других регионах ждут дольше', 'href': '/supply/stock', 'tone': 'warning'})
        if s['growth']: result['attention'].append({'key': 'growth', 'count': len(s['growth']), 'title': f'Растут продажи: {products(len(s["growth"]))}', 'note': 'проверьте, хватит ли запаса', 'href': '/sales/signals#growth', 'tone': 'success'})
    if 'reviews.read' in allowed:
        from . import review_insights_v2
        falling = review_insights_v2.overview(db, user)['summary']['falling']
        from . import questions_v2
        late = questions_v2.overview(db, user)['summary']['over_day']
        if late: result['attention'].append({'key': 'questions', 'count': late, 'title': f'Вопросы покупателей без ответа больше суток: {late}', 'note': 'неотвеченный вопрос отпугивает следующих покупателей', 'href': '/sales/reviews/questions', 'tone': 'warning'})
        if falling: result['attention'].append({'key': 'rating', 'count': falling, 'title': f'Падает оценка в отзывах: {products(falling)}', 'note': 'за 30 дней против 60 дней до этого', 'href': '/sales/reviews/insights', 'tone': 'warning'})
    return result
