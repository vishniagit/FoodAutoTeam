"""Describe observed sales and revenue changes without claiming causation."""


def direction(value):
    if value is None: return 'unknown'
    return 'up' if value >= 5 else 'down' if value <= -5 else 'flat'


def conclusion(move, before_weeks, after_weeks, complete):
    demand, revenue = direction(move['units_change']), direction(move['revenue_change'])
    if not after_weeks or demand == 'unknown' or revenue == 'unknown':
        return {'demand': 'unknown', 'revenue': 'unknown', 'confidence': 'insufficient',
            'title': 'Рано оценивать влияние цены',
            'text': 'После изменения ещё нет полной недели наблюдений. Дождитесь продаж за две недели после изменения.'}
    demand_words = {'up': 'Продажи в штуках выросли', 'down': 'Продажи в штуках снизились', 'flat': 'Продажи в штуках почти не изменились'}
    revenue_words = {'up': 'выручка выросла', 'down': 'выручка снизилась', 'flat': 'выручка почти не изменилась'}
    title = demand_words[demand] + ', ' + revenue_words[revenue]
    notes = []
    enough = before_weeks >= 2 and after_weeks >= 2
    if not enough: notes.append('Предварительно: для сравнения ещё нет двух полных недель с каждой стороны изменения.')
    if not complete: notes.append('Периоды загружены не полностью; сравнение может измениться после догрузки.')
    buyer = move.get('buyer_change')
    if buyer is None:
        notes.append('Цена для покупателя неизвестна, поэтому связь динамики с вашей ценой не подтверждена.')
    elif abs(buyer) < 2:
        notes.append('Цена для покупателя почти не изменилась: скидка площадки могла сгладить вашу правку. Связь изменения продаж с вашей ценой не подтверждена.')
    elif move['price_change'] > 0 and demand == 'down' and revenue == 'up':
        notes.append('После повышения цены выручка выросла при меньшем количестве продаж.')
    elif move['price_change'] < 0 and demand == 'up' and revenue == 'down':
        notes.append('После снижения цены рост количества продаж пока не компенсировал снижение выручки.')
    elif move['price_change'] > 0 and demand == 'down' and revenue == 'down':
        notes.append('После повышения цены снизились и продажи, и выручка. Проверьте цену, наличие, рекламу и акции.')
    else:
        notes.append('Сравнение показывает динамику после изменения цены. На неё также влияют наличие, реклама и акции.')
    return {'demand': demand, 'revenue': revenue,
        'confidence': 'observed' if enough and complete and buyer is not None and abs(buyer) >= 2 else 'preliminary',
        'title': title, 'text': ' '.join(notes)}
