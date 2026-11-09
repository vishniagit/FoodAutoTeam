"""Compact Monday report: month-to-date sales against the same dates last month.

Revenue and individual SKU rankings come from money_v2, net of returns.
Only fully loaded marketplaces enter the total; unavailable data is never zero.
"""
import json
import urllib.error
import urllib.request
from calendar import monthrange
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from . import money_v2
from .marketplace_reports import today as moscow_today

ZERO = Decimal(0)
NAMES = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
MOVERS = 5
NAME_LENGTH = 60
API = 'https://api.telegram.org'
MONTHS_OF = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')
# Display aliases identify these exact catalogue SKUs, never whole product families.
SKU_NAMES = {
    '1206010216': 'Сгущёнка',
    '1203005106': 'Кедровый микс',
    '1201010215': 'Мармелад ×4',
    '1201010214': 'Мармелад',
    '1201010228': 'Варёная сгущёнка',
    '1201010210': 'Зефир «Пломбир»',
}


def system_user(tenant):
    return {'id': 'system:telegram-report', 'tenant_id': tenant, 'roles': ['head']}


def change(now, was):
    now, was = Decimal(str(now)), Decimal(str(was))
    return float(((now-was)*100/was).quantize(Decimal('.1'), rounding=ROUND_HALF_UP)) if was and was > 0 else None


def last_sunday(today=None):
    today = today or moscow_today()
    return today-timedelta(days=today.weekday()+1)


@dataclass(frozen=True)
class ReportWindow:
    since:date
    until:date
    previous_since:date
    previous_until:date
    period:str
    comparison_mode:str


def shift_month(day,months):
    index=day.year*12+day.month-1+months
    year,month=divmod(index,12)
    return day.replace(year=year,month=month+1,day=min(day.day,monthrange(year,month+1)[1]))


def shift_year(day,years):
    return day.replace(year=day.year+years,day=min(day.day,monthrange(day.year+years,day.month)[1]))


def report_window(until,*,period='month_to_date',comparison_mode='auto'):
    """Resolve one completed-day anchor for preview, CLI and durable delivery.

    ``until`` is the latest completed day, not the current local date. Adding
    one day only to find closed calendar months keeps the first-of-month
    schedule and an explicit month-end CLI override on the same month.
    """
    if period=='month_to_date':since=until.replace(day=1)
    elif period=='last_7_days':since=until-timedelta(days=6)
    elif period=='previous_day':since=until
    elif period=='previous_week':
        until=until-timedelta(days=(until.weekday()+1)%7)
        since=until-timedelta(days=6)
    elif period=='previous_month':
        until=(until+timedelta(days=1)).replace(day=1)-timedelta(days=1)
        since=until.replace(day=1)
    else:raise ValueError('Неизвестный отчётный период')
    mode=comparison_mode
    if mode=='auto':mode='previous_month' if period in {'month_to_date','previous_month'} else 'previous_period'
    if mode=='previous_period':
        previous_until=since-timedelta(days=1)
        previous_since=previous_until.replace(day=1) if period=='previous_month' else previous_until-(until-since)
    elif mode=='previous_week':
        previous_since,previous_until=since-timedelta(days=7),until-timedelta(days=7)
    elif mode=='previous_month':
        previous_since,previous_until=shift_month(since,-1),shift_month(until,-1)
        if period=='previous_month':previous_until=previous_until.replace(day=monthrange(previous_until.year,previous_until.month)[1])
    elif mode=='previous_year':
        previous_since,previous_until=shift_year(since,-1),shift_year(until,-1)
        if period=='previous_month':previous_until=previous_until.replace(day=monthrange(previous_until.year,previous_until.month)[1])
    else:raise ValueError('Неизвестный период сравнения')
    return ReportWindow(since,until,previous_since,previous_until,period,mode)


def month_so_far(db, user, until):
    window=report_window(until)
    # money_v2.previous is the preceding contiguous interval, not the dates we compare here.
    return money_v2.sales(db, user, window.since, window.until), money_v2.sales(db, user, window.previous_since, window.previous_until)


def product_key(product):
    return ('sku', product['id']) if product['id'] else ('offer', product.get('provider'), product['code'])


def short_name(product):
    name = SKU_NAMES.get(product['code']) if product['id'] else None
    name = name or product['name']
    return name if len(name) <= NAME_LENGTH else name[:NAME_LENGTH-1].rstrip()+'…'


def source_metric(rows,field):
    """Missing or malformed marketplace fields stay unknown, never zero."""
    if not rows:return None
    values=[]
    for row in rows:
        value=row.get('current',{}).get(field)
        if value is None or isinstance(value,bool):return None
        if field=='returns_amount':
            try:value=Decimal(value)
            except (ValueError,TypeError,ArithmeticError):return None
            if not value.is_finite() or value<0:return None
        elif type(value) is not int or value<0:return None
        values.append(value)
    return sum(values,ZERO if field=='returns_amount' else 0)


def report_metrics(current,earlier,available):
    providers={row['provider'] for row in available}
    rows=[row for row in current['providers'] if row['provider'] in providers]
    before_rows=[row for row in earlier['providers'] if row['provider'] in providers]
    previous_complete=bool(available) and all(row['previous_complete'] for row in available)
    def pair(field):
        value=source_metric(rows,field)
        before=source_metric(before_rows,field) if previous_complete else None
        return {'now':value,'before':before,'change':change(value,before) if value is not None and before is not None else None}
    return {'volume':pair('units'),'returns':{'quantity':pair('returns'),'amount':pair('returns_amount')}}


def report(db, tenant, until=None, *, settings=None, user=None):
    """Month through the last closed Sunday by default; an explicit date is supported for previews."""
    until = until or last_sunday()
    user = user or system_user(tenant)
    window=report_window(until,period=settings.period if settings is not None else 'month_to_date',
        comparison_mode=settings.comparison_mode if settings is not None else 'auto')
    current=money_v2.sales(db,user,window.since,window.until)
    # Disabled comparison does not query or require a previous source. This
    # also prevents unavailable historical imports from blocking delivery.
    compare=settings is None or settings.comparison
    earlier=money_v2.sales(db,user,window.previous_since,window.previous_until) if compare else {
        'since':str(window.previous_since),'until':str(window.previous_until),'providers':[],'products':[]}
    previous_products = {product_key(p): p for p in earlier['products']}
    previous_keys = Counter(product_key(p) for p in earlier['products'])
    current_keys = Counter(product_key(p) for p in current['products'])
    channels = []
    for provider, name in NAMES.items():
        if settings is not None and provider not in settings.providers: continue
        rows = [p for p in current['providers'] if p['provider'] == provider]
        if not rows:
            if settings is not None:
                channels.append({'provider':provider,'name':name,'now':None,'before':None,'complete':False,'previous_complete':False,'change':None,'leaders':[]})
            continue
        before_rows = [p for p in earlier['providers'] if p['provider'] == provider]
        complete = all(p['complete'] for p in rows)
        previous_complete = bool(before_rows) and all(p['complete'] for p in before_rows)
        now = sum((Decimal(p['current']['net']) for p in rows), ZERO) if complete else None
        before = sum((Decimal(p['current']['net']) for p in before_rows), ZERO) if previous_complete else None
        ranked = sorted((p for p in current['products'] if Decimal(p['channels'].get(provider, {}).get('revenue', '0')) > 0),
                        key=lambda p: (-Decimal(p['channels'][provider]['revenue']), p['code'], p['name'])) if complete else []
        leaders = []
        for product in ranked[:settings.top_count if settings is not None else MOVERS]:
            key = product_key(product)
            old = previous_products.get(key, {})
            amount = Decimal(product['channels'][provider]['revenue'])
            was = Decimal(old.get('channels', {}).get(provider, {}).get('revenue', '0'))
            comparable = previous_complete and current_keys[key] == 1 and previous_keys[key] <= 1
            leaders.append({'name': short_name(product), 'code': product['code'], 'now': amount,
                            'before': was if comparable else None, 'change': change(amount, was) if comparable else None})
        channels.append({'provider': provider, 'name': name, 'now': now, 'before': before, 'complete': complete,
                         'previous_complete': previous_complete, 'change': change(now, before) if complete and previous_complete else None,
                         'leaders': leaders})
    available = [p for p in channels if p['complete']]
    total_now = sum((p['now'] for p in available), ZERO) if available else None
    total_before = sum((p['before'] for p in available), ZERO) if available and all(p['previous_complete'] for p in available) else None
    result = {'since': current['since'], 'until': current['until'], 'previous_since': earlier['since'], 'previous_until': earlier['until'],
            'complete': bool(channels) and all(p['complete'] and (p['previous_complete'] or settings is not None and not settings.comparison) for p in channels), 'channels': channels,
            'total': {'name': ' + '.join(p['name'] for p in available) or 'Итого', 'now': total_now, 'before': total_before,
                      'change': change(total_now, total_before) if total_now is not None and total_before is not None else None}}
    result.update(period=window.period,comparison_mode=window.comparison_mode,comparison_enabled=compare)
    if settings is not None:
        result['display']={'sections':settings.sections,'comparison':settings.comparison,'show_codes':settings.show_codes,'title':settings.title}
        result['metrics']=report_metrics(current,earlier,available)
        selected=[]
        if 'volume' in settings.sections:selected.append(result['metrics']['volume'])
        if 'returns' in settings.sections:selected.extend(result['metrics']['returns'].values())
        if any(metric['now'] is None or compare and metric['before'] is None for metric in selected):result['complete']=False
    return result


def money(value):
    value = Decimal(value)
    if abs(value) >= 1_000_000: text, unit = f'{value/1_000_000:.2f}'.rstrip('0').rstrip('.'), ' млн'
    elif abs(value) >= 100_000: text, unit = f'{value/1000:.0f}', ' тыс.'
    else: text, unit = f'{value:,.0f}'.replace(',', '\u202f'), ''
    return text.replace('.', ',').replace('-', '−')+unit+' ₽'


def percent(value):
    if value is None: return 'нет сравнения'
    arrow = '↑' if value > 0 else '↓' if value < 0 else '→'
    return arrow+' '+f'{abs(value):.1f}'.removesuffix('.0').replace('.', ',')+'%'


def period(since, until,*,include_year=False):
    since, until = date.fromisoformat(str(since)), date.fromisoformat(str(until))
    if since==until:return f'{until.day} {MONTHS_OF[until.month-1]}'+(f' {until.year}' if include_year else '')
    if since.year!=until.year:return f'{since.day} {MONTHS_OF[since.month-1]} {since.year} – {until.day} {MONTHS_OF[until.month-1]} {until.year}'
    if since.month!=until.month:
        text=f'{since.day} {MONTHS_OF[since.month-1]} – {until.day} {MONTHS_OF[until.month-1]}'
    else:text=f'{since.day}–{until.day} {MONTHS_OF[until.month-1]}'
    return text+(f' {until.year}' if include_year else '')


def plain_html(r):
    display=r.get('display',{})
    sections=display.get('sections',['total','channels','leaders'])
    compare=display.get('comparison',True)
    years={date.fromisoformat(str(r[key])).year for key in ('since','until',*(['previous_since','previous_until'] if compare else []))}
    include_year=len(years)>1
    lines = [f'📊 <b>{escape(display.get("title","Продажи"))} · {period(r["since"], r["until"],include_year=include_year)}</b>']
    if compare:lines.append(f'Сравнение с {period(r["previous_since"], r["previous_until"],include_year=include_year)}')
    lines.append('')
    total = r['total']
    if 'total' in sections:
        suffix=' '+percent(total['change']) if compare else ''
        lines.append(f'<b>{escape(total["name"])} — {money(total["now"])}{suffix}</b>' if total['now'] is not None else '<b>Итого — нет данных.</b>')
    if 'channels' in sections:
        for channel in r['channels']:
            name = escape(channel['name'])
            suffix=' '+percent(channel['change']) if compare else ''
            lines.append(f'{name} — {money(channel["now"])}{suffix}' if channel['complete'] else f'{name} — отчёт продаж пока недоступен.')
    metrics=r.get('metrics',{})
    def metric_text(metric,*,rubles=False):
        value=metric.get('now')
        text='нет данных' if value is None else money(value) if rubles else f'{value:,}'.replace(',','\u202f')+' ед. площадок'
        if compare and value is not None:text+=' '+percent(metric.get('change'))
        return text
    if 'volume' in sections:
        lines.append('Количество продаж — '+metric_text(metrics.get('volume',{}))+' (до возвратов).')
    if 'returns' in sections:
        returns=metrics.get('returns',{})
        lines.append('Возвраты — '+metric_text(returns.get('amount',{}),rubles=True)+'; '+metric_text(returns.get('quantity',{}))+'.')
    if r.get('comment'):
        lines.extend(['', f'🤖 <i>{escape(r["comment"])}</i>'])
    for channel in r['channels'] if 'leaders' in sections else []:
        if not channel['leaders']: continue
        lines.extend(['', f'<b>Топ SKU {escape(channel["name"])}</b>'])
        for product in channel['leaders']:
            code=' ['+escape(product['code'])+']' if display.get('show_codes') else ''
            suffix=' '+percent(product['change']) if compare else ''
            line=f'• {escape(product["name"])}{code}{suffix}'
            if len('\n'.join([*lines,line]))>3900:
                lines.append('… Остальные SKU скрыты: достигнут предел сообщения.')
                return '\n'.join(lines)
            lines.append(line)
    return '\n'.join(lines)


# Telegram Bot API

class TelegramError(Exception):
    def __init__(self, status, description, retry_after_seconds=None):
        super().__init__(f'Telegram {status}: {description}')
        self.status = status
        self.retry_after_seconds = retry_after_seconds if type(retry_after_seconds) is int and 0<=retry_after_seconds<=86400 else None


def call(token, method, payload, *, base=API, timeout=30):
    request = urllib.request.Request(f'{base.rstrip("/")}/bot{token}/{method}', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response: body = json.loads(response.read())
    except urllib.error.HTTPError as error:
        try: body = json.loads(error.read())
        except ValueError: body = {'description': error.reason}
        raise TelegramError(error.code, body.get('description', ''), (body.get('parameters') or {}).get('retry_after')) from None
    if not body.get('ok'): raise TelegramError(body.get('error_code', 0), body.get('description', ''), (body.get('parameters') or {}).get('retry_after'))
    return body['result']


def destination(target):
    """'-100123' or '-100123:45' (a forum topic) → sendMessage parameters."""
    chat, _, topic = str(target).partition(':')
    return {'chat_id': chat, **({'message_thread_id': int(topic)} if topic else {})}


def send(token, target, r, *, base=API):
    """One standard HTML message per target; no second delivery method or retry."""
    call(token, 'sendMessage', {**destination(target), 'text': plain_html(r), 'parse_mode': 'HTML',
                               'link_preview_options': {'is_disabled': True}}, base=base)
    return 'sendMessage'


def chats(token, *, base=API):
    """Chats and forum topics the bot was added to or written in (last 24 hours), as targets for TELEGRAM_REPORT_CHAT_IDS."""
    found = {}
    for update in call(token, 'getUpdates', {'allowed_updates': ['message', 'my_chat_member', 'channel_post']}, base=base):
        for key in ('message', 'my_chat_member', 'channel_post'):
            item = update.get(key) or {}
            chat = item.get('chat')
            if not chat: continue
            title = chat.get('title') or ' '.join(filter(None, (chat.get('first_name'), chat.get('last_name')))) or chat.get('username')
            row = {'target': str(chat['id']), 'type': chat.get('type'), 'title': title}
            if key == 'my_chat_member': row['bot_status'] = (item.get('new_chat_member') or {}).get('status')
            found.setdefault(row['target'], {}).update(row)
            if item.get('is_topic_message') and item.get('message_thread_id'):
                topic = ((item.get('reply_to_message') or {}).get('forum_topic_created') or {}).get('name')
                target = f'{chat["id"]}:{item["message_thread_id"]}'
                found[target] = {'target': target, 'type': 'topic', 'title': f'{title} / {topic or "тема " + str(item["message_thread_id"])}'}
    return list(found.values())
