"""Team View workbook columns in owner order and Russian display labels."""

DETAIL = {('ozon', 'forecast'): {'offer_id': 'ID товара',
                        'name': 'Товар',
                        'stock_now': 'Текущий остаток',
                        'sales_7d': 'Продажи за 7 дней',
                        'sales_14d': 'Продажи за 14 дней',
                        'sales_30d': 'Продажи за 30 дней',
                        'sales_90d': 'Продажи за 90 дней',
                        'sales_on_stock_window': 'Продажи за окно истории остатков',
                        'avg_day_7d': 'Средние продажи/день за 7 дней',
                        'avg_day_14d': 'Средние продажи/день за 14 дней',
                        'avg_day_30d': 'Средние продажи/день за 30 дней',
                        'avg_day_stock_window': 'Средние продажи в день за окно остатков',
                        'stock_history_days': 'Сколько дней есть история остатков',
                        'days_in_stock': 'Сколько дней был в наличии',
                        'days_oos': 'Дней без остатка за 90 дней',
                        'in_stock_ratio': 'Доля дней в наличии',
                        'sales_per_active_day': 'Продажи в активный день',
                        'lost_sales': 'Оценка потерянных продаж',
                        'adjusted_demand': 'Спрос с учётом дней без остатка',
                        'adjusted_velocity': 'Скорость с учётом дней без остатка',
                        'stddev_units_active_days': 'Разброс продаж по активным дням',
                        'cv_active_days': 'Волатильность спроса',
                        'confidence_score': 'Уверенность в данных',
                        'signal_quality': 'Качество сигнала',
                        'demand_class': 'Скорость спроса',
                        'sales_share_30_in_90': 'Доля 30 дней в 90 днях',
                        'active_day_intensity': 'Сила активных дней',
                        'trend_30_vs_stock_window': 'Изменение скорости за 30 дней к окну остатков',
                        'raw_forecast_velocity': 'Скорость до очистки',
                        'clean_forecast_velocity': 'Скорость без промо-всплесков',
                        'forecast_velocity': 'Итоговая скорость',
                        'days_to_oos': 'Через сколько дней закончится',
                        'oos_date': 'Дата до нулевого остатка',
                        'risk_flag': 'Итоговый риск',
                        'marketing_spike_now': 'Всплеск сейчас · оценка по продажам',
                        'promo_days_30d_now': 'Сколько дней всплеска в текущих 30',
                        'base_velocity_30d_now': 'Базовая скорость в текущих 30',
                        'promo_velocity_30d_now': 'Скорость во всплеск в текущих 30',
                        'promo_share_30d_now': 'Доля продаж во всплеск в текущих 30',
                        'marketing_spike_prev': 'Всплеск ранее · оценка по продажам',
                        'promo_days_30d_prev': 'Сколько дней всплеска в предыдущих 30',
                        'base_velocity_30d_prev': 'Базовая скорость в предыдущих 30',
                        'promo_velocity_30d_prev': 'Скорость во всплеск в предыдущих 30',
                        'promo_share_30d_prev': 'Доля продаж во всплеск в предыдущих 30',
                        'promo_effect_prev_units': 'Оценка штук во всплеск в предыдущие 30 дней',
                        'promo_effect_prev_revenue_est': 'Оценка выручки во всплеск в предыдущие 30 дней',
                        'qty_for_14d': 'Потребность на 14 дней',
                        'qty_for_21d': 'Потребность на 21 день',
                        'qty_for_30d': 'Потребность на 30 дней'},
 ('ozon', 'replenishment'): {'priority_rank': 'Порядок приоритета',
                             'buy_decision': 'Что делать',
                             'buy_priority': 'Приоритет действия',
                             'offer_id': 'ID товара',
                             'name': 'Товар',
                             'abc': 'ABC класс',
                             'xyz': 'XYZ класс',
                             'abc_xyz': 'Комбинация',
                             'demand_class': 'Скорость спроса',
                             'signal_quality': 'Качество сигнала',
                             'confidence_score': 'Уверенность в сигнале',
                             'stock_now': 'Текущий остаток',
                             'forecast_velocity': 'Прогноз продаж в день',
                             'days_to_oos': 'Дней до нуля',
                             'risk_flag': 'Риск',
                             'next_inbound_qty': 'Ближайшая партия',
                             'next_eta_date': 'Дата ETA',
                             'days_until_eta': 'Через сколько дней придет',
                             'demand_until_eta': 'Спрос до ETA',
                             'gap_before_eta': 'Остаток / дефицит до ETA',
                             'survive_until_eta_flag': 'Хватит ли до ETA',
                             'inbound_21d': 'Все поставки на 21д',
                             'inbound_30d': 'Все поставки на 30д',
                             'qty_for_14d': 'Потребность на 14д',
                             'qty_for_21d': 'Потребность на 21д',
                             'qty_for_30d': 'Потребность на 30д',
                             'recommended_qty_raw': 'Базовая рекомендация',
                             'recommended_qty_after_inbound': 'После учёта поставок',
                             'final_recommended_qty': 'Финальная рекомендация',
                             'price_now': 'Наша цена',
                             'competitor_price_now': 'Цена конкурента',
                             'price_gap_pct': 'Отклонение от конкурента',
                             'manager_comment': 'Комментарий'},
 ('ozon', 'abcxyz'): {'offer_id': 'ID',
                      'name': 'Товар',
                      'revenue_90d': 'Выручка за 90 дней',
                      'revenue_30d': 'Выручка за 30 дней',
                      'revenue_share': 'Доля в выручке',
                      'cum_share': 'Накопленная доля',
                      'abc': 'ABC класс',
                      'cv_active': 'Волатильность (только активные дни)',
                      'xyz': 'XYZ класс',
                      'abc_xyz': 'Комбинация',
                      'days_in_stock': 'Дни в наличии',
                      'days_oos': 'Дней без остатка за 90 дней',
                      'in_stock_ratio': 'Доля доступности',
                      'sales_per_active_day': 'Продажи в активный день',
                      'confidence_score': 'Уверенность в данных',
                      'signal_quality': 'Качество сигнала',
                      'demand_class': 'Скорость спроса',
                      'action': 'Действие'},
 ('ozon', 'drivers'): {'offer_id': 'Артикул Ozon',
                       'name': 'Товар',
                       'revenue_now': 'Выручка за 30 дней',
                       'revenue_prev': 'Выручка за прошлые 30 дней',
                       'delta': 'Изменение выручки',
                       'units_now': 'Продажи за 30 дней',
                       'units_prev': 'Продажи за прошлые 30 дней',
                       'units_delta': 'Изменение продаж, шт.',
                       'price_now': 'Цена продажи в текущем окне',
                       'price_prev': 'Цена продажи в прошлом окне',
                       'price_delta_pct': 'Изменение цены',
                       'price_effect': 'Эффект цены',
                       'volume_effect': 'Эффект объёма',
                       'math_driver': 'Изменение цены / объёма',
                       'business_driver': 'Драйвер',
                       'days_oos': 'Дней без остатка за 90 дней',
                       'clean_velocity': 'Прогноз продаж в день',
                       'marketing_spike_now': 'Всплеск сейчас · оценка по продажам',
                       'marketing_spike_prev': 'Всплеск ранее · оценка по продажам',
                       'promo_effect_prev_units': 'Продажи во всплеск в прошлом окне',
                       'promo_effect_prev_revenue_est': 'Оценка выручки всплеска в прошлом окне'},
 ('wb', 'forecast'): {'nmID': 'Артикул WB',
                      'barcode': 'Штрихкод',
                      'name': 'Товар',
                      'sales_7d': 'Продажи за 7 дней',
                      'sales_14d': 'Продажи за 14 дней',
                      'sales_30d': 'Продажи за 30 дней',
                      'sales_prev_30d': 'Продажи за прошлые 30 дней',
                      'avg_day_7d': 'Средние продажи/день за 7 дней',
                      'avg_day_14d': 'Средние продажи/день за 14 дней',
                      'avg_day_30d': 'Средние продажи/день за 30 дней',
                      'trend_ratio': 'Отношение скорости 7 к 30 дням',
                      'trend_status': 'Тренд продаж',
                      'forecast_velocity': 'Прогноз продаж в день',
                      'stock_now': 'Текущий остаток',
                      'days_to_oos': 'Дней до нуля',
                      'forecast_30d': 'Прогноз на 30 дней',
                      'price_now': 'Текущая цена',
                      'revenue_30d_est': 'Оценка выручки за 30 дней',
                      'snapshot_date': 'Дата данных'},
 ('wb', 'replenishment'): {'nmID': 'Артикул WB',
                           'barcode': 'Штрихкод',
                           'name': 'Товар',
                           'sales_7d': 'Продажи за 7 дней',
                           'sales_30d': 'Продажи за 30 дней',
                           'velocity_30d': 'Прогноз продаж в день',
                           'stock_now': 'Текущий остаток',
                           'days_to_oos': 'Дней до нуля',
                           'target_stock_30d': 'Целевой запас',
                           'recommended_qty': 'Рекомендация, шт.',
                           'price_now': 'Текущая цена',
                           'risk_flag': 'Риск',
                           'buy_decision': 'Что делать',
                           'snapshot_date': 'Дата данных',
                           'abc_class': 'Класс ABC',
                           'xyz_class': 'Класс XYZ',
                           'abcxyz_class': 'Класс ABC/XYZ'},
 ('wb', 'abcxyz'): {'nmID': 'Артикул WB',
                    'name': 'Товар',
                    'revenue_30d': 'Выручка за 30 дней',
                    'revenue_90d': 'Выручка за 90 дней',
                    'revenue_share_90d': 'Доля выручки за 90 дней',
                    'cumulative_share_90d': 'Накопленная доля',
                    'abc_class': 'Класс ABC',
                    'sales_30d': 'Продажи за 30 дней',
                    'avg_daily_sales_90d': 'Средние продажи в день за 90 дней',
                    'std_daily_sales_90d': 'Разброс дневных продаж за 90 дней',
                    'cv_sales_90d': 'Волатильность за 90 дней',
                    'xyz_class': 'Класс XYZ',
                    'abcxyz_class': 'Класс ABC/XYZ',
                    'snapshot_date': 'Дата данных'},
 ('wb', 'drivers'): {'nmID': 'Артикул WB',
                     'barcode': 'Штрихкод',
                     'name': 'Товар',
                     'revenue_now': 'Выручка за 30 дней',
                     'revenue_prev': 'Выручка за прошлые 30 дней',
                     'delta': 'Изменение выручки',
                     'units_now': 'Продажи за 30 дней',
                     'units_prev': 'Продажи за прошлые 30 дней',
                     'units_delta': 'Изменение продаж, шт.',
                     'price_now': 'Цена продажи в текущем окне',
                     'price_prev': 'Цена продажи в прошлом окне',
                     'price_delta_pct': 'Изменение цены',
                     'price_effect': 'Эффект цены',
                     'volume_effect': 'Эффект объёма',
                     'math_driver': 'Изменение цены / объёма',
                     'business_driver': 'Драйвер',
                     'days_oos': 'Дней до нуля',
                     'clean_velocity': 'Прогноз продаж в день',
                     'marketing_spike': 'Всплеск · оценка по продажам',
                     'marketing_spike_effect': 'Оценка эффекта всплеска',
                     'promo_effect': 'Эффект промо, шт.',
                     'promo_revenue_est': 'Оценка выручки промо',
                     'stock_now': 'Текущий остаток',
                     'risk_flag': 'Риск',
                     'buy_decision': 'Что делать',
                     'trend_status': 'Тренд продаж',
                     'snapshot_date': 'Дата данных'}}

VIEWS = {
    'dashboard': 'Сводка', 'drivers': 'Драйверы', 'replenishment': 'Пополнение',
    'forecast': 'Прогноз', 'abcxyz': 'ABC/XYZ', 'scenarios': 'Сценарии', 'reconciliation': 'Сверка с таблицей',
}
METRICS = {
    'revenue_7d': 'Выручка за 7 дней', 'revenue_30d': 'Выручка за 30 дней',
    'sales_7d': 'Продажи за 7 дней', 'sales_30d': 'Продажи за 30 дней',
    'active_sku': 'Товары с продажами за 30 дней', 'new_sku': 'Новые товары за 30 дней',
    'urgent': 'Срочно пополнить', 'soon': 'Пополнить скоро', 'overstock': 'Избыток запаса',
    'dormant': 'Без продаж и остатка', 'stop_buy': 'Приостановить закупки', 'manual': 'Проверить вручную', 'sku_count': 'Всего товаров',
    'angle': 'Тренд выручки за 180 дней', 'acceleration': 'Ускорение выручки', 'status': 'Статус тренда', 'r2': 'Коэффициент R²',
    'price_average': 'Средняя текущая цена', 'price_weighted': 'Средневзвешенная цена',
    'competitor_average': 'Средняя цена конкурентов', 'competitor_weighted': 'Средневзвешенная цена конкурентов',
    'weighted_price_index': 'Взвешенный внешний индекс цен', 'weighted_price_gap': 'Отклонение индекса цен',
    'oos_now': 'Сейчас без остатка', 'oos_before': 'Без остатка 7 дней назад', 'oos_trend': 'Динамика отсутствия',
    'restocked': 'Вернулись в наличие', 'recovered': 'Продажи восстановились', 'suppressed': 'После пополнения без продаж',
    'recovery_rate': 'Доля восстановленных', 'stock_comparable': 'Товары с данными для сравнения',
    'observed_oos_impact': 'Наблюдаемые потери из-за отсутствия', 'modeled_oos_recovery': 'Оценка восстановления выручки',
    'modeled_lost_units': 'Оценка потерянных штук', 'no_oos_revenue': 'Потенциал выручки без отсутствия',
    'observed_price_impact': 'Наблюдаемый ценовой эффект', 'modeled_price_upside': 'Потенциал выручки от цен',
    'modeled_extra_units': 'Потенциал дополнительных продаж, шт.', 'healthy_revenue': 'Выручка устойчивого ассортимента',
    'healthy_count': 'Товары в устойчивом ассортименте', 'healthy_share': 'Доля устойчивого ассортимента',
    'healthy_average': 'Средняя выручка устойчивого товара', 'capital_at_risk': 'Избыток по розничным ценам',
    'capital_share': 'Отношение избытка к выручке', 'potential_revenue': 'Итоговый потенциал выручки',
    'potential_upside': 'Итоговый потенциал роста',
}
EXTRA = {
    'price_now': 'Текущая цена', 'forecast_velocity': 'Прогноз продаж в день',
    'lost_units': 'Потерянные продажи, шт.', 'lost_revenue': 'Потерянная выручка',
    'extra_units': 'Дополнительные продажи, шт.', 'extra_revenue': 'Дополнительная выручка',
    'inbound_without_eta': 'Поставка без даты, шт.',
    'next_inbound_qty': 'Ближайшая партия', 'next_eta_date': 'Дата ближайшей поставки',
}
SECTION_LABELS = {
    'top': 'Топ-10 по выручке за 30 дней', 'driver_summary': 'Сводка драйверов',
    'negative': 'Наибольшие снижения выручки', 'urgent': 'Срочное пополнение',
    'dormant': 'Без продаж и остатка', 'price_risk': 'Ценовой риск',
    'oos': 'Потенциал восстановления · оценка', 'price': 'Потенциал цены · оценка', 'core': 'Устойчивый ассортимент',
}

MONEY = {
    'revenue_7d', 'revenue_30d', 'revenue_90d', 'revenue_30d_est', 'revenue_now', 'revenue_prev', 'delta',
    'price_now', 'price_prev', 'price_effect', 'volume_effect', 'marketing_spike_effect', 'promo_revenue_est',
    'promo_effect_prev_revenue_est', 'competitor_price_now', 'price_average', 'price_weighted', 'competitor_average',
    'competitor_weighted', 'lost_revenue', 'extra_revenue', 'observed_oos_impact', 'modeled_oos_recovery',
    'no_oos_revenue', 'observed_price_impact', 'modeled_price_upside', 'healthy_revenue', 'healthy_average',
    'capital_at_risk', 'potential_revenue',
}
SHARES = {
    'price_delta_pct', 'price_gap_pct', 'revenue_share', 'cum_share', 'revenue_share_90d', 'cumulative_share_90d',
    'in_stock_ratio', 'confidence_score', 'sales_share_30_in_90', 'trend_30_vs_stock_window', 'promo_share_30d_now',
    'promo_share_30d_prev', 'weighted_price_gap', 'oos_trend', 'recovery_rate', 'healthy_share', 'capital_share', 'potential_upside',
    'trend_ratio', 'cv_sales_90d', 'cv_active_days', 'cv_active', 'active_day_intensity', 'weighted_price_index', 'r2',
}
LABELS = {
    'name', 'nmID', 'barcode', 'offer_id', 'risk_flag', 'buy_decision', 'abc_class', 'xyz_class', 'abcxyz_class',
    'abc', 'xyz', 'abc_xyz', 'demand_class', 'signal_quality', 'action', 'manager_comment', 'survive_until_eta_flag',
    'trend_status', 'math_driver', 'business_driver', 'marketing_spike', 'marketing_spike_now', 'marketing_spike_prev',
    'status', 'snapshot_date', 'next_eta_date', 'oos_date',
}
CODE_LABELS = {
    'NO_SALES': 'Нет продаж', 'SLOWING': 'Замедление', 'ACCELERATING': 'Ускорение', 'FLAT': 'Ровно',
    'OOS': 'Нет остатка', 'URGENT': 'Срочно', 'SOON': 'Скоро', 'OK': 'В норме', 'OVERSTOCK': 'Избыток',
    'HARD_OVERSTOCK': 'Сильный избыток', 'DEAD_STOCK': 'Нет спроса', 'NO_SALES_NO_STOCK': 'Без продаж и остатка',
    'URGENT_BUY': 'Закупить срочно', 'BUY_SOON': 'Закупить скоро', 'NO_ACTION': 'Без действий',
    'STOP_BUY': 'Приостановить закупку', 'CHECK_MANUAL': 'Проверить вручную',
    'REAL RISK': 'Высокий риск', 'LOW ROTATION': 'Низкая оборачиваемость',
    'LOW CONFIDENCE RISK': 'Риск при низкой уверенности', 'SLOW / DEAD STOCK': 'Нет спроса',
    'NO STOCK / NO SALES': 'Без продаж и остатка', 'BUY NOW': 'Закупить срочно', 'PLAN BUY': 'Запланировать закупку',
    'CHECK MANUALLY': 'Проверить вручную', 'STOP BUY': 'Приостановить закупку', 'NO ACTION': 'Без действий',
    'HIGH': 'Высокий', 'MEDIUM': 'Средний', 'LOW': 'Низкий', 'SLOW': 'Низкий', 'FAST': 'Высокий',
    'GROW': 'Развивать', 'CLEANUP': 'Сократить ассортимент', 'WATCH': 'Наблюдать',
    'YES': 'Да', 'NO': 'Нет', 'NO ETA': 'Без даты', 'NO INBOUND': 'Нет поставки',
    'New SKU': 'Новый товар', 'OOS / Availability': 'Нет в наличии', 'Mixed / Review': 'Нужна проверка',
    'Negative Price Response': 'Цена выросла, продажи упали', 'Demand Weakness / Non-price': 'Ослабление спроса',
    'Demand Drop': 'Снижение спроса', 'Availability / Low Stock': 'Малый остаток',
    'Strong Demand / Inelastic': 'Продажи выросли при росте цены', 'Positive Price Response': 'Продажи выросли при снижении цены',
    'Growth': 'Рост', 'No Sales / No Signal': 'Нет продаж', 'Low Price Sensitivity': 'Слабая реакция на цену',
    'Price Up': 'Рост цены', 'Price Down': 'Снижение цены', 'Flat Price': 'Цена стабильна', 'New Price': 'Новая цена',
    'Volume Up': 'Рост объёма', 'Volume Down': 'Снижение объёма', 'Flat Volume': 'Объём стабилен', 'Lost Sales': 'Потеря продаж',
}


def section_columns(provider):
    identity = 'nmID' if provider == 'wb' else 'offer_id'
    qty = 'recommended_qty' if provider == 'wb' else 'final_recommended_qty'
    revenue = 'revenue_30d_est' if provider == 'wb' else 'revenue_30d'
    return {
        'top': (identity, 'name', 'sales_30d', 'price_now', revenue),
        'driver_summary': ('business_driver', 'units_delta', 'delta'),
        'negative': (identity, 'name', 'business_driver', 'units_delta', 'delta'),
        'urgent': (identity, 'name', 'stock_now', 'forecast_velocity', 'days_to_oos', 'buy_decision', qty),
        'dormant': (identity, 'name', 'days_oos', 'risk_flag'),
        'price_risk': (identity, 'name', 'price_now', 'competitor_price_now', 'price_gap_pct'),
        'oos': ('offer_id', 'name', 'abc_xyz', 'days_oos', 'forecast_velocity', 'lost_units', 'lost_revenue'),
        'price': ('offer_id', 'name', 'price_now', 'competitor_price_now', 'price_gap_pct', 'sales_30d', 'extra_units', 'extra_revenue'),
        'core': ('offer_id', 'name', 'abc_xyz', 'revenue_30d', 'sales_30d', 'forecast_velocity'),
    }


def number_format(key):
    if key in ('snapshot_date', 'next_eta_date', 'oos_date'):
        return 'date'
    if key in LABELS or key in ('buy_priority', 'kpi'):
        return 'text'
    if key in MONEY:
        return 'money'
    if key in ('angle', 'acceleration'):
        return 'percent_per_day'
    if key in SHARES:
        if key.startswith(('cv_', 'trend_ratio', 'active_day_intensity', 'weighted_price_index', 'r2')):
            return 'number'
        return 'percent'
    return 'number'


def column(provider, key, label=None):
    labels = {k: v for (p, _), cols in DETAIL.items() if p == provider for k, v in cols.items()}
    kind = number_format(key)
    group = ('Товар' if key in ('name', 'nmID', 'barcode', 'offer_id') else
             'Поставки' if 'inbound' in key or 'eta' in key else
             'Продажи и прогноз' if key.startswith(('avg_', 'sales_', 'forecast_', 'promo_')) else
             'Деньги и цены' if kind == 'money' or 'price' in key else 'Показатели')
    return dict(key=key, label=label or METRICS.get(key) or EXTRA.get(key) or labels.get(key, key), kind=kind, group=group)


def columns(provider, view):
    if view == 'dashboard':
        return [column(provider, key) for key in section_columns(provider)['top']]
    if view == 'scenarios':
        return [column(provider, key) for key in dict.fromkeys(
            key for block in ('oos', 'price', 'core') for key in section_columns(provider)[block])]
    result = [column(provider, key, label) for key, label in DETAIL.get((provider, view), {}).items()]
    return result


def code_label(key, value):
    if not isinstance(value, str):
        return value
    if key == 'math_driver':
        return ' / '.join(CODE_LABELS.get(x, x) for x in value.split(' / '))
    if key in LABELS or key == 'buy_priority':
        return CODE_LABELS.get(value, value) if key not in ('name', 'nmID', 'barcode', 'offer_id') else value
    return value
