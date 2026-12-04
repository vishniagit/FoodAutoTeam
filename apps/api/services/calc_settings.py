"""Organization-wide calculation defaults and their audited overrides."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import and_, inspect, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..local_account_models import LocalAccount
from ..models import Audit, now
from ..platform_models import PlatformCalcSetting, PlatformDataVersion
from ..security import effective_roles, permissions
from ..workspace_models import Employee
from .audit import log

Value = str | int | bool | None
Kind = Literal['int', 'decimal', 'percent', 'money', 'days', 'bool', 'enum', 'json']
ACTION = 'calculation.settings_changed'
DOMAIN = 'calc_settings'
PROVIDERS = ('wb', 'ozon', 'ym')
Scope = Literal['', 'wb', 'ozon', 'ym']


@dataclass(frozen=True)
class Use:
    label: str
    href: str


@dataclass(frozen=True)
class Parameter:
    label: str
    unit: str
    kind: Kind
    default: Value
    minimum: str
    maximum: str
    step: str
    description: str
    screen: str
    options: tuple[str, ...] = ()
    uses: tuple[Use, ...] = ()
    scopes: tuple[str, ...] = ()


SECTIONS = (
    ('products', 'Товары и упущенная выручка'),
    ('unit', 'Калькулятор'),
    ('prices', 'Цены и акции'),
    ('ads', 'Реклама и автоставки'),
    ('abc', 'Классы товаров ABC/XYZ'),
    ('supply', 'Прогноз и закупки'),
    ('insights', 'Подсказки'),
    ('card_audit', 'Аудит карточки'),
    ('trends', 'Тренды и сигналы'),
    ('stock', 'Остатки, зависшие и оборачиваемость'),
    ('channels', 'Каналы и цены площадок'),
    ('feedback', 'Отзывы и вопросы'),
    ('tasks', 'Задачи и нагрузка'),
    ('launch', 'Новые продукты'),
    ('documents', 'Документы, партии и сроки'),
    ('myday', 'Мой день'),
    ('catalog', 'Каталог и матрица'),
    ('sync', 'Загрузки'),
    ('watch', 'Присмотр'),
    ('site', 'Витрина магазина'),
    ('shop', 'Остатки и выгрузка'),
    ('new_product', 'Значения по умолчанию для нового товара'),
    ('display', 'Отображение'),
)

PARAMETERS = {
    'watch.backup_hours': Parameter('Свежесть резервных копий', 'ч', 'int', 30, '1', '168', '1',
        'Через сколько часов без проверенного локального или внешнего бэкапа предупреждать.', 'Система и запросы'),
    'watch.disk_warning': Parameter('Предупреждение о месте на диске', '%', 'int', 85, '1', '100', '1',
        'Доля занятого места, выше которой появляется предупреждение.', 'Система и запросы'),
    'watch.disk_critical': Parameter('Критический порог места на диске', '%', 'int', 92, '1', '100', '1',
        'Доля занятого места, выше которой требуется срочное действие.', 'Система и запросы'),
    'watch.stream_error_hours': Parameter('Длительность ошибок потоков', 'ч', 'int', 24, '1', '720', '1',
        'Сколько часов подряд включённый поток может находиться в ошибке.', 'Система и запросы'),
    'watch.nightly_hours': Parameter('Свежесть ночной проверки', 'ч', 'int', 36, '1', '720', '1',
        'Часы с последнего завершившегося запуска ночных проверок.', 'Система и запросы'),
    'watch.queue_minutes': Parameter('Ожидание обработки событий', 'мин', 'int', 30, '1', '1440', '1',
        'Сколько минут готовое событие может ждать обработки в очереди воркера.', 'Система и запросы'),
    'shop.price_source': Parameter('Источник цены магазина', '', 'enum', 'sku', '', '', '',
        'Цена из каталога платформы, свежая цена продавца на выбранной площадке или выдача без цены.',
        'Интернет-магазин и API', ('sku', 'wb', 'ozon', 'ym', 'none')),
    'shop.price_markup_pct': Parameter('Наценка магазина', '%', 'percent', '0', '-50', '100', '0.01',
        'Увеличивает или уменьшает выбранную цену для магазина. Результат округляется до рубля.', 'Интернет-магазин и API'),
    'shop.reserve_units': Parameter('Резерв для площадок', 'шт.', 'int', 0, '0', '1000000', '1',
        'Сколько штук каждого товара удержать для площадок. Можно задать другое число для отдельного товара.', 'Интернет-магазин и API'),
    'shop.reserve_pct': Parameter('Резерв от остатка 1С', '%', 'percent', '0', '0', '100', '0.01',
        'Доля остатка 1С, которую магазин не увидит. Из резерва в штуках и процентах выбирается больший.', 'Интернет-магазин и API'),
    'shop.zero_when_stale_hours': Parameter('Обнулить устаревшие остатки', 'ч', 'int', 72, '0', '8760', '1',
        'Через сколько часов снимок перестанет использоваться для продажи. Ноль отключает обнуление.', 'Интернет-магазин и API'),
    'shop.feed_cache_minutes': Parameter('Кеш фидов магазина', 'мин', 'int', 30, '0', '1440', '1',
        'Сколько минут хранится результат формирования YML и CSV на сервере.', 'Интернет-магазин и API'),
    'shop.include_paused': Parameter('Товары на паузе в фидах', '', 'bool', False, '', '', '',
        'Добавляет товары на паузе в обычную выгрузку со статусом «Недоступен» и остатком 0.', 'Интернет-магазин и API'),
    'sync.stale_hours': Parameter('Свежесть потоков площадок', 'ч', 'int', 0, '0', '720', '1',
        'Часы без успешной загрузки до отметки «Данные устарели». Ноль означает два интервала потока.', 'Свежесть данных',
        uses=(Use('Интеграции', '/settings?tab=integrations'), Use('Синхронизации', '/settings?tab=synchronizations')), scopes=('marketplace',)),
    'sync.onec_stale_hours': Parameter('Свежесть склада 1С', 'ч', 'int', 36, '1', '720', '1',
        'Часы без нового успешного снимка остатков 1С.', 'Интеграции', uses=(Use('Интеграции', '/settings?tab=integrations'),)),
    'sync.sheets_stale_hours': Parameter('Свежесть Google-таблиц', 'ч', 'int', 48, '1', '720', '1',
        'Часы без новой успешной загрузки подключённой таблицы.', 'Интеграции', uses=(Use('Интеграции', '/settings?tab=integrations'),)),
    'site.cache_minutes': Parameter('Кеш каталога', 'мин', 'int', 10, '0', '60', '1', 'Сколько минут хранится ответ в памяти API витрины.', 'Интернет-магазин и API'),
    'site.low_stock_units': Parameter('Малый остаток', 'шт.', 'int', 10, '0', '100000', '1', 'До какого остатка витрина показывает «Мало».', 'Интернет-магазин и API'),
    'site.review_min_rating': Parameter('Минимальная оценка отзыва', 'балл', 'int', 4, '1', '5', '1', 'Какие оценки допускаются в ленту отзывов магазина.', 'Интернет-магазин и API'),
    'site.reviews_limit': Parameter('Отзывов на странице', 'шт.', 'int', 50, '1', '50', '1', 'Максимум отзывов в одном ответе API.', 'Интернет-магазин и API'),
    'site.show_prices': Parameter('Цены в магазине', '', 'bool', True, '', '', '', 'Показывать свежие цены продавца в каталоге.', 'Интернет-магазин и API'),
    'site.show_availability': Parameter('Наличие в магазине', '', 'bool', True, '', '', '', 'Показывать наличие по площадкам.', 'Интернет-магазин и API'),
    'site.show_rating': Parameter('Сводная оценка в магазине', '', 'bool', False, '', '', '', 'Показывать среднюю оценку из загруженных отзывов.', 'Интернет-магазин и API'),
    'site.track_clicks': Parameter('Считать переходы из магазина', '', 'bool', False, '', '', '', 'Использовать короткие ссылки витрины для учёта переходов на карточки.', 'Интернет-магазин и API'),
    'sync.settle_days': Parameter('Неполные дни продаж и заказов', 'дн.', 'days', 1, '0', '30', '1',
        'Сколько последних закрытых дней считать неполными. Текущий день тоже дополняется. Ноль отключает отметку и исключение из сигналов.',
        'Продажи, Мой день, Тренды, Пульт SKU, Что изменилось, Аномалии', scopes=('marketplace',)),
    'card_audit.days': Parameter('Окно аудита карточки', 'дн.', 'days', 28, '1', '90', '1',
        'Последние закрытые дни и предыдущее окно той же длины.', 'Аудит карточки'),
    'card_audit.negative_growth_pp': Parameter('Рост доли оценок 1–3', 'п. п.', 'decimal', '5', '0.01', '100', '0.01',
        'Значимый рост доли низких оценок относительно предыдущего окна.', 'Аудит карточки'),
    'card_audit.conversion_drop_pp': Parameter('Отставание конверсии', 'п. п.', 'decimal', '5', '0.01', '100', '0.01',
        'Допустимая разница с предыдущим окном или медианой собственных товаров.', 'Аудит карточки'),
    'card_audit.position_drop': Parameter('Падение позиции', 'мест', 'decimal', '3', '0.01', '1000', '0.01',
        'Насколько должна ухудшиться средняя позиция кластера с заказами.', 'Аудит карточки'),
    'card_audit.margin_min_pct': Parameter('Минимальная маржа без цели', '%', 'percent', '10', '0', '80', '0.01',
        'Аудит предупреждает о марже ниже порога, если для товара не задана цель. Убыток на единицу считается ошибкой.', 'Аудит карточки'),
    'card_audit.bid_cpo_multiplier': Parameter('Множитель стоимости заказа для снижения ставки', '×', 'decimal', '2', '1', '100', '0.01',
        'Без цели CPO аудит отмечает кластеры со стоимостью заказа выше этого множителя медианы кластеров того же товара.', 'Аудит карточки'),
    'products.lost_days': Parameter('За сколько дней считать упущенную выручку', 'дн.', 'days', 28, '1', '180', '1',
        'Сколько последних закрытых дней оценивается по умолчанию.', 'Мой день, Товары'),
    'products.lost_min_stock_days': Parameter('Минимум дней с остатком', 'дн.', 'days', 7, '1', '180', '1',
        'Сколько дней с остатком нужно для оценки скорости продаж.', 'Товары, Пульт SKU, Закупки и склад'),
    'products.pulse_compare_days': Parameter('Сдвиг сравнения для падения продаж', 'дн.', 'days', 7, '1', '90', '1',
        'С каким предыдущим днём сравниваются продажи на графике. При 7 днях сравнение идёт с тем же днём прошлой недели.', 'Пульт SKU'),
    'unit.facts_days': Parameter('Окно фактов комиссии и логистики', 'дн.', 'days', 90, '1', '365', '1',
        'Из какого периода калькулятор подставляет средние по категории.', 'Юнит-калькулятор'),
    'unit.osno_pct': Parameter('Ставка налога ОСНО', '%', 'percent', '25', '0', '100', '0.01',
        'Ставка налога на положительную прибыль при ОСНО.', 'Юнит-калькулятор'),
    'unit.usn6_pct': Parameter('Ставка УСН «Доходы»', '%', 'percent', '6', '0', '100', '0.01',
        'Ставка налога на доходы при УСН.', 'Юнит-калькулятор'),
    'unit.usn15_pct': Parameter('Ставка УСН «Доходы минус расходы»', '%', 'percent', '15', '0', '100', '0.01',
        'Ставка налога на положительную прибыль при УСН.', 'Юнит-калькулятор'),
    'unit.turnover_days': Parameter('Оборачиваемость в новом расчёте', 'дн.', 'days', 30, '0', '3650', '1',
        'Начальное значение для расчёта затрат на хранение.', 'Юнит-калькулятор'),
    'unit.buyout_pct': Parameter('Выкуп в новом расчёте', '%', 'percent', '100', '0', '100', '0.01',
        'Начальная доля выкупов для пересчёта логистики на один выкуп.', 'Юнит-калькулятор'),
    'prices.spp_sales_days': Parameter('Окно сопоставимых продаж для СПП', 'дн.', 'days', 7, '1', '90', '1',
        'Как далеко искать продажи с известными ценами продавца и покупателя.', 'Цены, Автопилот'),
    'prices.floor_margin_pct': Parameter('Маржа для заполнения минимума', '%', 'percent', None, '0', '99.99', '0.01',
        'Начальное значение в форме «Заполнить минимум из маржи». Пустое значение оставляет выбор пользователю.', 'Минимальные цены'),
    'prices.wb_promo_days': Parameter('Горизонт будущих акций WB', 'дн.', 'days', 14, '1', '60', '1',
        'На сколько дней вперёд выбирать акции для получения снимков участия. Частота запросов WB задана отдельно.', 'Цены и акции'),
    'prices.ozon_promo_hours': Parameter('Интервал снимков акций Ozon', 'ч', 'int', 6, '6', '168', '1',
        'Минимальная пауза между снимками участия в одной акции Ozon.', 'Цены и акции'),
    'prices.promo_margin_pct': Parameter('Маржа нового правила акции', '%', 'percent', '15', '0', '99.99', '0.01',
        'Начальная минимальная маржа для нового правила участия в акции.', 'Автопилот'),
    'ads.window_days': Parameter('Окно нового правила биддера', 'дн.', 'days', 7, '1', '30', '1',
        'Сколько закрытых дней анализирует новое правило по умолчанию.', 'Автопилот'),
    'ads.min_views': Parameter('Минимум показов нового правила', 'показов', 'int', 300, '1', '100000000', '1',
        'Минимум показов для расчёта ставки. Достаточно выполнить условие по показам или кликам.', 'Автопилот'),
    'ads.min_clicks': Parameter('Минимум кликов нового правила', 'кликов', 'int', 20, '1', '100000000', '1',
        'Минимум кликов для расчёта ставки. Достаточно выполнить условие по показам или кликам.', 'Автопилот'),
    'ads.dead_zone_pct': Parameter('Мёртвая зона биддера', '%', 'percent', '10', '0', '100', '0.01',
        'Ставка остаётся прежней, если отклонение от цели меньше указанного процента.', 'Автопилот'),
    'ads.step_pct': Parameter('Шаг нового правила биддера', '%', 'percent', '20', '0.01', '25', '0.01',
        'Начальное ограничение на изменение ставки за одно действие.', 'Автопилот'),
    'ads.waste_days': Parameter('Окно сигнала «Тратит без заказов»', 'дн.', 'days', 7, '1', '30', '1',
        'За сколько дней суммируются расходы кластера без заказов. Порог в рублях задаётся в «Порогах внимания».', 'Реклама и поиск'),
    'ads.target_cpo': Parameter('Целевой CPO нового правила', '₽', 'money', None, '0.01', '1000000000', '0.01',
        'Начальная целевая стоимость заказа. Пустое значение оставляет выбор пользователю.', 'Автопилот'),
    'ads.target_drr_pct': Parameter('Целевой ДРР нового правила', '%', 'percent', None, '0.01', '100', '0.01',
        'Начальный целевой ДРР. Пустое значение оставляет выбор пользователю.', 'Автопилот'),
    'ads.position_min': Parameter('Начало диапазона позиции', 'место', 'int', 1, '1', '1000', '1',
        'Левая граница диапазона средней позиции нового правила.', 'Автопилот'),
    'ads.position_max': Parameter('Конец диапазона позиции', 'место', 'int', 5, '1', '1000', '1',
        'Правая граница диапазона средней позиции нового правила.', 'Автопилот'),
    'abc.a_pct': Parameter('Граница группы A по выручке', '%', 'percent', '80', '0.01', '100', '0.01',
        'До какой накопленной доли выручки товары относятся к A.', 'ABC/XYZ'),
    'abc.b_pct': Parameter('Граница группы B по выручке', '%', 'percent', '95', '0.01', '100', '0.01',
        'До какой накопленной доли выручки товары вне A относятся к B.', 'ABC/XYZ'),
    'abc.x_pct': Parameter('Граница стабильности X', '%', 'percent', '25', '0', '1000', '0.01',
        'До какого коэффициента вариации спрос считается стабильным.', 'ABC/XYZ'),
    'abc.y_pct': Parameter('Граница стабильности Y', '%', 'percent', '50', '0', '1000', '0.01',
        'До какого коэффициента вариации спрос относится к Y после исключения X.', 'ABC/XYZ'),
    'abc.xyz_weeks': Parameter('Число недель для XYZ', 'нед.', 'int', 8, '2', '26', '1',
        'По скольким полным неделям считается вариация продаж.', 'ABC/XYZ'),
    'supply.velocity_days': Parameter('Окно скорости продаж', 'дн.', 'days', 30, '1', '180', '1',
        'За сколько дней ищутся продажи для расчёта пополнения.', 'Закупки и склад'),
    'supply.forecast_days': Parameter('Окно наблюдений прогноза', 'дн.', 'days', 56, '14', '90', '1',
        'Сколько последних дней участвуют в сезонном и базовом прогнозе.', 'Прогноз и закупки'),
    'supply.safety_days': Parameter('Страховой запас по умолчанию', 'дн.', 'days', None, '0', '180', '1',
        'Дополнительные дни запаса при отсутствии значения для SKU. Пустое значение сохраняет требование к исходным данным.', 'Прогноз и закупки'),
    'supply.lead_days': Parameter('Срок поставки по умолчанию', 'дн.', 'days', None, '0', '365', '1',
        'Срок при отсутствии условий для поставщика или SKU. Пустое значение сохраняет требование к исходным данным.', 'Прогноз и закупки'),
    'supply.stockout_days': Parameter('Горизонт «Закончатся за N дней»', 'дн.', 'days', 14, '1', '180', '1',
        'При каком остатке в днях товар появляется в предупреждении о скором окончании запаса.', 'Закупки и склад, ABC/XYZ'),
    'insights.change_pct': Parameter('Значимое изменение продаж', '%', 'percent', '10', '0', '1000', '0.01',
        'Относительный порог для списков роста и падения в анализе изменений.', 'Что изменилось'),
    'insights.change_money': Parameter('Минимальное изменение выручки', '₽', 'money', '1000', '0', '1000000000', '0.01',
        'Минимальная разница выручки для включения товара в список изменений.', 'Что изменилось'),
    'insights.change_units': Parameter('Минимум продаж для списка изменений', 'шт.', 'int', 5, '0', '100000000', '1',
        'Минимум продаж за два периода и минимальная разница в штуках для пользователей без доступа к выручке.', 'Что изменилось'),
    'insights.anomaly_z': Parameter('Порог отклонения продаж', '', 'decimal', '3', '0.01', '30', '0.01',
        'На сколько стандартных отклонений продажи или выручка должны отойти от среднего.', 'Аномалии'),
    'insights.anomaly_base': Parameter('Минимальная база аномалии', 'шт./день', 'decimal', '5', '0', '1000000', '0.01',
        'Средний объём продаж в базовом периоде для поиска аномалий.', 'Аномалии'),
    'insights.elasticity_steps': Parameter('Минимум ценовых ступеней', 'ступеней', 'int', 2, '1', '13', '1',
        'Сколько пригодных изменений цены нужно для оценки эластичности.', 'Эластичность цены'),
    'insights.elasticity_units': Parameter('Минимум наблюдений до смены цены', 'шт.', 'int', 5, '1', '1000000', '1',
        'Сколько продаж до смены цены требуется, чтобы включить ступень в расчёт.', 'Эластичность цены'),
}



def metric(label, default, maximum, description, screen, *, minimum=1, unit='дн.', kind='days', step='1', scoped=False):
    return Parameter(label, unit, kind, default, str(minimum), str(maximum), step, description, screen,
                     scopes=('marketplace',) if scoped else ())


def options(label, default, choices, description, screen):
    return Parameter(label, '', 'enum', default, '', '', '', description, screen, choices)


LINKS = {
    'Система и запросы': '/settings?tab=system',
    'Интернет-магазин и API': '/settings?tab=site', 'Интеграции': '/settings?tab=integrations',
    'Свежесть данных': '/settings?tab=integrations',
    'Аудит карточки': '/products?tab=audit', 'Мой день': '/home', 'Товары': '/products',
    'Пульт SKU': '/products', 'Юнит-калькулятор': '/finance/unit', 'Цены': '/sales/prices',
    'Автопилот': '/autopilot', 'Минимальные цены': '/sales/prices', 'Цены и акции': '/sales/prices',
    'Реклама и поиск': '/sales?tab=ads', 'ABC/XYZ': '/sales?tab=abc', 'Закупки и склад': '/supply',
    'Прогноз и закупки': '/supply?tab=replenishment', 'Что изменилось': '/insights?tab=changes', 'Аномалии': '/insights?tab=anomalies',
    'Эластичность цены': '/sales?tab=elasticity', 'Тренды': '/sales/trends', 'Сигналы': '/sales/signals',
    'Склад WB': '/supply/wb', 'Зависшие Ozon': '/supply/stuck', 'Оборачиваемость': '/supply/turnover',
    'Каналы': '/sales?tab=marketplaces', 'Эффект цены': '/sales?tab=prices&priceTab=effect', 'Комиссии Ozon': '/finance?tab=marketplace&provider=ozon',
    'Воронка': '/sales/funnel', 'Отзывы': '/feedback?tab=insights', 'Вопросы': '/feedback?tab=feed&kind=question',
    'Задачи': '/tasks', 'Правила задач': '/autopilot?tab=task-rules', 'Нагрузка': '/team/workload',
    'Новые продукты': '/new-products', 'База знаний': '/team?tab=knowledge', 'Партии': '/supply?tab=lots',
    'Документы качества': '/products?tab=documents', 'Продажи': '/sales', 'Прогноз месяца': '/insights?tab=analyses',
    'Реестр выплат': '/finance?tab=payouts', 'Каталог': '/products?tab=registry', 'Матрица': '/products?tab=matrix',
    'Справочники': '/settings?tab=dictionaries', 'Профиль': '/settings?tab=profile',
    'Кандидаты на вывод': '/products?tab=registry#switch-off-candidates',
}

PARAMETERS.update({
    'trends.analytics_days': metric('Окно трендов на платформе', 30, 180, 'При открытии трендов подставляется 30 дней, если период не выбран.', 'Тренды', scoped=True),
    'trends.top': metric('Товаров в списках роста и падения', 10, 50, 'Десять товаров с максимальным изменением попадут в каждый список.', 'Тренды', unit='товаров', kind='int', scoped=True),
    'trends.period_days': metric('Период трендов', 28, 180, 'Размер каждого из двух сравниваемых окон. При 28 днях видно четыре недели на окно.', 'Тренды', scoped=True),
    'trends.stop_days': metric('Окно остановки продаж', 14, 180, 'За сколько дней без продаж тренд считается остановившимся. Например, 14 дней — две недели.', 'Тренды', scoped=True),
    'trends.change_pct': metric('Порог роста и падения', 30, 100, 'При 30 % изменение от 30 % включает товар в списки роста или падения.', 'Тренды', unit='%', kind='int', scoped=True),
    'trends.min_units': metric('Минимум продаж в двух окнах', 20, 1000000, 'При объёме ниже 20 штук товар попадает в «Мало продаж».', 'Тренды', unit='шт.', kind='int', scoped=True),
    'trends.min_new': metric('Минимум продаж для нового тренда', 8, 1000000, 'При 8 продажах распознаёт новый товар или прекращение ранее заметных продаж.', 'Тренды', unit='шт.', kind='int', scoped=True),
    'trends.short_days': metric('Мало запаса у растущего товара', 21, 365, 'При запасе менее 21 дня растущий товар отмечается предупреждением.', 'Тренды', scoped=True),
    'trends.s2_high': metric('Высокий приоритет отсутствия остатка', 30, 1000000, 'Сигнал S2 становится срочным при таком объёме продаж, например от 30 штук.', 'Сигналы', unit='шт.', kind='int', scoped=True),
    'trends.s3_high': metric('Высокий приоритет падения продаж', 50, 100, 'Падение от 50 % повышает приоритет S3.', 'Сигналы', unit='%', kind='int'),
    'trends.s7_high': metric('Высокий приоритет падения рейтинга', '4', 5, 'При рейтинге ниже 4 звёзд задача по сигналу S7 становится срочной.', 'Сигналы, Отзывы', unit='★', kind='decimal', step='0.01'),
    'trends.quiet_cancelled': metric('Пауза после отмены задачи по сигналу', 14, 365, 'Отменённая задача по тому же сигналу не возвращается в течение 14 дней.', 'Сигналы, Задачи'),
    'trends.stuck_min': metric('Минимум проблемного запаса для S16', 5, 100000, 'При 5 проблемных единицах Ozon появляется задача S16.', 'Сигналы, Зависшие Ozon', unit='шт.', kind='int', scoped=True),
    'trends.price_weeks': metric('Глубина поиска подорожаний для S17', 6, 52, 'Например, сигнал берёт изменения цены за шесть недель.', 'Сигналы, Эффект цены', unit='нед.', kind='int', scoped=True),
    'trends.price_buyer_change': metric('Заметное для покупателя подорожание', 2, 100, 'При 2 % сигнал S17 пропускает подорожание, которое скрыло изменение скидки площадки.', 'Сигналы, Эффект цены', unit='%', kind='int', scoped=True),
    'stock.wb_window': metric('Окно оценки запасов WB', 28, 180, '28 закрытых дней продаж определяют скорость и среднюю цену пополнения.', 'Склад WB', scoped=True),
    'stock.wb_stuck_days': metric('Порог залежалого запаса WB', 90, 730, 'При запасе больше 90 дней на WB товар может считаться залежалым.', 'Склад WB', scoped=True),
    'stock.wb_stuck_min': metric('Минимум залежалого запаса WB', 20, 100000, 'Порог 20 штук исключает малые остатки из залежалых.', 'Склад WB', unit='шт.', kind='int', scoped=True),
    'stock.wb_ship_min': metric('Минимум к поставке на WB', 5, 100000, 'Рекомендация поставки от 5 штук появляется в списке пополнения.', 'Склад WB', unit='шт.', kind='int', scoped=True),
    'stock.wb_ship_days': metric('Начальный горизонт поставки WB', 28, 180, 'Запас на 28 дней подставляется при открытии экрана склада WB.', 'Склад WB', scoped=True),
    'stock.stuck_price_days': metric('Окно цены проблемного запаса', 90, 365, 'Средняя цена за 90 закрытых дней оценивает проблемный запас Ozon.', 'Зависшие Ozon', scoped=True),
    'stock.turnover_price_days': metric('Окно цены для оборачиваемости', 28, 365, 'Например, запас в деньгах оценивается по 28 последним закрытым дням.', 'Оборачиваемость', scoped=True),
    'stock.turnover_fast': metric('Быстрая оборачиваемость', 30, 730, 'До 30 дней запаса товар попадает в первую группу.', 'Оборачиваемость'),
    'stock.turnover_normal': metric('Нормальная оборачиваемость', 60, 730, 'До 60 дней запаса товар попадает в среднюю группу.', 'Оборачиваемость'),
    'stock.turnover_slow': metric('Медленная оборачиваемость', 120, 730, 'До 120 дней товар в медленной группе, дальше — залежалый.', 'Оборачиваемость'),
    'channels.weeks': metric('Окно сравнения каналов', 4, 52, 'Например, 4 полные недели продаж для сравнения площадок.', 'Каналы', unit='нед.', kind='int'),
    'channels.min_units': metric('Минимум продаж лидирующего канала', 8, 10000000, 'При продажах лидера ниже 8 штук сравнение отмечается как недостаточное.', 'Каналы', unit='шт.', kind='int'),
    'channels.ratio': metric('Разрыв продаж между каналами', 2, 100, 'Канал с продажами вдвое ниже лидера требует внимания.', 'Каналы', unit='×', kind='int'),
    'channels.dearer': metric('Значимая разница цены между каналами', 10, 1000, 'Цена отстающего канала на 10 % выше становится возможной причиной отставания.', 'Каналы', unit='%', kind='int', scoped=True),
    'channels.effect_weeks': metric('История изменений цены', 13, 52, 'За 13 недель ищутся ступени цены и изменения продаж.', 'Эффект цены, Эластичность цены', minimum=3, unit='нед.', kind='int', scoped=True),
    'channels.effect_step_pct': metric('Шаг изменения цены', '5', 100, 'Изменение от 5 % считается ступенью цены.', 'Эффект цены, Эластичность цены', unit='%', kind='percent', minimum='0.01', step='0.01', scoped=True),
    'channels.effect_hold_pct': metric('Допуск устойчивой цены', '3', 100, 'Разница до 3 % между соседними неделями считается одной ценой.', 'Эффект цены, Эластичность цены', unit='%', kind='percent', minimum=0, step='0.01', scoped=True),
    'channels.effect_side': metric('Окно по обе стороны изменения цены', 2, 13, 'Две недели до и после изменения сравниваются со своими продажами.', 'Эффект цены, Эластичность цены', unit='нед.', kind='int', scoped=True),
    'channels.effect_min_units': metric('Минимум продаж до изменения цены', 5, 1000000, 'Без 5 продаж до события эффект не попадает в список.', 'Эффект цены', unit='шт.', kind='int', scoped=True),
    'channels.fees_days': metric('Окно фактических комиссий', 28, 365, 'Например, 28 закрытых дней для структуры удержаний.', 'Комиссии Ozon', scoped=True),
    'channels.fees_weeks': metric('Глубина истории удержаний', 13, 52, '13 недель показываются на графике Ozon.', 'Комиссии Ozon', minimum=2, unit='нед.', kind='int', scoped=True),
    'channels.fees_min_units': metric('Минимум продаж каждой схемы', 10, 100000, 'От 10 продаж по FBO и FBS можно сравнить стоимость логистики.', 'Комиссии Ozon', unit='шт.', kind='int', scoped=True),
    'channels.fees_trend_weeks': metric('Окно сравнения комиссий', 4, 26, 'Сравниваются первые и последние четыре недели истории.', 'Комиссии Ozon', unit='нед.', kind='int', scoped=True),
    'channels.price_preview_weeks': metric('История продаж в предпросмотре цены', 8, 52, 'Например, восемь недель продаж в диалоге изменения цены.', 'Цены', unit='нед.', kind='int', scoped=True),
    'channels.funnel_min_opens': metric('Минимум открытий для воронки', 100, 10000000, 'От 100 открытий карточка участвует в сравнении конверсии.', 'Воронка', unit='откр.', kind='int', scoped=True),
    'channels.month_rate_days': metric('Окно темпа прогноза месяца', 14, 180, 'По продажам за 14 дней оценивается текущий темп.', 'Прогноз месяца'),
    'channels.month_pattern_weeks': metric('История поправки на день недели', 8, 52, 'Восемь недель используются для расчёта различий между днями недели.', 'Прогноз месяца', unit='нед.', kind='int'),
    'channels.sales_small_base': metric('Малая денежная база продаж', '1000', 1000000000, 'При базе ниже 1 000 ₽ скрываются доли и относительные сравнения, чувствительные к малому объёму.', 'Продажи, Эффект цены, Реклама и поиск', kind='money', unit='₽', step='0.01', scoped=True),
    'channels.marketing_small_base': metric('Малая база недельного ДРР', '1000', 1000000000, 'При выручке ниже 1 000 ₽ недельный ДРР не считается.', 'Реклама и поиск', kind='money', unit='₽', step='0.01'),
    'channels.payout_days': metric('Допуск даты поступления выплаты', 30, 180, 'Платёж за период сопоставляется в пределах 30 дней после его окончания.', 'Реестр выплат'),
    'feedback.negative_rating': metric('Максимальная негативная оценка', 3, 5, 'Оценки до 3 звёзд включительно входят в число негативных.', 'Отзывы, Аудит карточки', unit='★', kind='int', scoped=True),
    'feedback.questions_days': metric('История ответов на вопросы', 90, 365, 'Скорость ответа оценивается за последние 90 дней.', 'Вопросы', scoped=True),
    'feedback.review_days': metric('История анализа отзывов', 90, 3650, 'По умолчанию темы отзывов берутся за 90 дней.', 'Отзывы'),
    'feedback.recent_days': metric('Текущее окно рейтинга', 30, 365, 'Рейтинг за 30 дней сравнивается с более ранними отзывами.', 'Отзывы, Сигналы'),
    'feedback.min_reviews': metric('Минимум отзывов для сравнения', 5, 10000, 'Для сравнения рейтинга нужны минимум пять отзывов в каждом периоде.', 'Отзывы', unit='отз.', kind='int'),
    'card_audit.content_low_rating': metric('Низкая оценка заполнения карточки', 60, 100, 'До 60 баллов карточка Ozon получает предупреждение.', 'Аудит карточки', minimum=0, unit='баллов', kind='int', scoped=True),
    'card_audit.document_warning_days': metric('Скоро истекает документ на карточке', 60, 365, 'При остатке срока менее 60 дней карточка предупреждает об истечении документа.', 'Аудит карточки', scoped=True),
    'card_audit.sales_days': metric('Окно продаж в проверке карточек', 7, 90, 'Например, за неделю продаж определяется, требует ли ошибка карточки внимания.', 'Аудит карточки', scoped=True),
    'tasks.rules_days': metric('Период проверки правил задач', 30, 365, 'Например, за 30 дней проверяются закрытые задачи и повторные срабатывания.', 'Правила задач'),
    'tasks.min_closed': metric('Минимум закрытий для проверки правила', 10, 100000, 'После 10 закрытий можно оценить качество правила.', 'Правила задач', unit='задач', kind='int'),
    'tasks.min_open': metric('Минимум открытых для проверки срока', 3, 100000, 'От трёх открытых задач проверяется доля просроченных.', 'Правила задач', unit='задач', kind='int'),
    'tasks.mass': metric('Порог массового правила', 20, 100000, 'При двадцати автоматических закрытиях за час они считаются массовыми и выделяются отдельно.', 'Правила задач', unit='задач', kind='int'),
    'tasks.closed_days': metric('История закрытых задач', 30, 365, 'На экране задач закрытые видны за последние 30 дней.', 'Задачи'),
    'tasks.workload_days': metric('История нагрузки', 14, 180, 'График нагрузки показывает 14 календарных дней.', 'Нагрузка'),
    'tasks.product_days': metric('История задач товара', 90, 365, 'В карточке товара видны закрытые задачи за 90 дней.', 'Задачи, Пульт SKU'),
    'tasks.product_top': metric('Задач в карточке товара', 10, 100, 'Например, в карточке товара видны десять задач.', 'Пульт SKU', unit='задач', kind='int'),
    'launch.days': metric('Горизонт состоявшихся запусков', 90, 365, 'Товары, начавшие продажи за 90 дней, видны в списке запусков.', 'Новые продукты'),
    'launch.history_days': metric('Минимальная история перед запуском', 28, 180, '28 дней загрузок нужны, чтобы отличить новый запуск от начала истории данных.', 'Новые продукты'),
    'launch.quiet_days': metric('Окно проверки тишины после запуска', 14, 180, 'Две недели без продаж после запуска отмечаются предупреждением.', 'Новые продукты'),
    'documents.knowledge_soon': metric('Скорый пересмотр инструкции', 14, 365, 'За 14 дней до пересмотра инструкция получает отметку «Скоро».', 'База знаний'),
    'documents.lots_soon': metric('Скорое истечение срока партии', 30, 365, 'Партии со сроком до 30 дней отмечаются предупреждением.', 'Партии'),
    'documents.quality_soon': metric('Документ качества скоро истекает', 60, 365, 'За 60 дней документ качества выделяется в реестре.', 'Документы качества'),
    'myday.shown_tasks': metric('Ближайших задач в сводке', 3, 30, 'Например, сводка показывает три просроченные или сегодняшние задачи.', 'Мой день', unit='задач', kind='int'),
    'catalog.idle_days': metric('Период без продаж для вывода', 60, 365, 'После 60 дней без продаж товар без запаса предлагается к выводу.', 'Кандидаты на вывод'),
    'catalog.matrix_sales_days': metric('Окно продаж при смене статуса из матрицы', 14, 365, 'Предпросмотр проверяет 14 дней продаж перед паузой или выводом.', 'Матрица'),
    'catalog.matrix_workbook': Parameter('Словари и листы матрицы', '', 'json', '{}', '', '', '',
        'Настройки формата XLSX: имена листов, заголовки и статусы. Например, добавьте «Наш артикул» как синоним поля code. Можно переименовать заголовок для экспорта.', 'Матрица'),
    'catalog.lifecycle_reasons': Parameter('Причины отключения товара', '', 'json', '{}', '', '', '',
        'Добавьте, переименуйте или скройте причину в справочнике. Например, «Сезонность» может предлагать паузу на 30 дней.', 'Справочники, Каталог'),
    'new_product.min_margin_pct': metric('Минимальная маржа', '20', 100, 'Для нового товара начальное ограничение маржи — 20 %.', 'Каталог', minimum=0, unit='%', kind='percent', step='0.01'),
    'new_product.max_drr_pct': metric('Максимальный ДРР', '15', 100, 'Для нового товара начальный потолок ДРР — 15 %.', 'Каталог', minimum=0, unit='%', kind='percent', step='0.01'),
    'new_product.max_price_step_pct': metric('Максимальный шаг цены', '10', 100, 'Для нового товара шаг цены ограничен 10 % за изменение.', 'Каталог', minimum='0.01', unit='%', kind='percent', step='0.01'),
    'new_product.lead_days': metric('Срок поставки', 14, 365, 'Начальный срок поставки нового товара — 14 дней.', 'Каталог, Прогноз и закупки'),
    'new_product.safety_days': metric('Страховой запас', 7, 180, 'Для нового товара закладывается семь дней страхового запаса.', 'Каталог, Прогноз и закупки', minimum=0),
    'new_product.shelf_life_days': metric('Срок годности', 180, 3650, 'Начальный срок годности нового товара — 180 дней.', 'Каталог, Партии'),
    'unit.min_sku_buyouts': metric('Минимум выкупов для фактов SKU', 5, 100000, 'При базе меньше 5 выкупов используется более общий источник комиссии и логистики.', 'Юнит-калькулятор', unit='шт.', kind='int'),
    'display.period': options('Период аналитики', 'Как на экране', ('Как на экране', '7 дней', '14 дней', '28 дней', '30 дней', 'Месяц'),
        'В открытой аналитике подставляется выбранный период, например 28 дней.', 'Профиль, Продажи'),
    'display.compare': options('Сравнение аналитики', 'Как на экране', ('Как на экране', 'Прошлый период', 'Год назад', 'Выключено'),
        'При открытии аналитики можно сразу сравнить продажи с прошлым периодом или годом.', 'Профиль, Продажи'),
    'display.money': options('Копейки', 'Как на экране', ('Как на экране', 'Показывать', 'До рубля'),
        'Например, 123,45 ₽ отображаются как 123 ₽ при округлении.', 'Профиль, Продажи'),
    'display.provider': options('Площадка при открытии экрана', 'Как на экране', ('Как на экране', 'Все площадки', 'WB', 'Ozon', 'Яндекс Маркет'),
        'Например, в аналитике сразу выбирается Ozon.', 'Профиль, Продажи'),
    'display.product_name': options('Подсказка с названием товара', 'Как на экране', ('Как на экране', 'Из каталога', 'Из каталога + карточка площадки'),
        'Можно оставить название из каталога и показывать исходное название карточки в подсказке.', 'Профиль, Каталог'),
})

for stage, label, default in (
    ('idea', 'Идеи', 14), ('committee', 'На комитете', 7), ('approved', 'Утверждены', 14),
    ('request', 'Заявка на запуск', 3), ('draft', 'Готовим к запуску', 30),
):
    PARAMETERS[f'launch.stale_{stage}'] = metric(f'Задержка на этапе «{label}»', default, 365,
        f'Карточка на этапе «{label}» помечается как застрявшая после {default} дней.', 'Новые продукты')

for key, parameter in PARAMETERS.items():
    scoped = parameter.scopes or (('marketplace',) if key.startswith(('prices.', 'ads.', 'card_audit.'))
                                 or key in {'products.lost_days', 'products.lost_min_stock_days', 'supply.stockout_days'} else ())
    PARAMETERS[key] = replace(parameter, scopes=scoped,
                              uses=parameter.uses or tuple(Use(label, LINKS[label]) for label in parameter.screen.split(', ')))


@dataclass(frozen=True)
class Override:
    value: Value
    changed_by: str
    changed_at: datetime | None


def _read(db, tenant):
    # A projection releases its read connection between selects. On SQLite,
    # stay on the caller connection for ordinary sessions with a shared pool.
    if db.get_bind().dialect.name == 'sqlite':
        source = db.get_bind() if db.info.get('projection-request') else db.connection()
        if not inspect(source).has_table(PlatformCalcSetting.__tablename__):
            return 0, {}
    seed = select(literal(tenant).label('tenant')).subquery()
    setting = PlatformCalcSetting
    rows = db.execute(select(PlatformDataVersion.version, setting.scope, setting.key, setting.value,
                             setting.changed_by, setting.changed_at)
        .select_from(seed).outerjoin(PlatformDataVersion, and_(PlatformDataVersion.tenant_id == seed.c.tenant,
                                                              PlatformDataVersion.domain == DOMAIN))
        .outerjoin(setting, setting.tenant_id == seed.c.tenant)).all()
    return rows[0].version or 0, {
        (row.scope, row.key): Override(row.value, row.changed_by, row.changed_at)
        for row in rows if row.key in PARAMETERS
    }


def _snapshot(db, tenant):
    scope = db.info.get('projection-request')
    if scope is None:
        db.connection()
        scope = db.get_transaction()
    key = ('calc-settings', tenant)
    saved = db.info.get(key)
    if saved is None or saved[0] is not scope:
        saved = db.info[key] = (scope, _read(db, tenant))
    return saved[1]


def _value(overrides, key, scope=''):
    row = overrides.get((scope, key), overrides.get(('', key)))
    if row:
        return row.value
    return 2 if key == 'sync.settle_days' and scope == 'wb' else PARAMETERS[key].default


def get(db, tenant, key, provider=None):
    parameter = PARAMETERS[key]
    scope = provider if provider in PROVIDERS and parameter.scopes else ''
    value = _value(_snapshot(db, tenant)[1], key, scope)
    return Decimal(value) if value is not None and parameter.kind in ('decimal', 'percent', 'money') else value


def normalize(key, raw):
    parameter = PARAMETERS.get(key)
    if parameter is None:
        raise HTTPException(422, f'Неизвестный параметр: {key}')
    if parameter.kind == 'json':
        from .settings_dictionaries import normalize_document
        return normalize_document(key, raw)
    if parameter.kind in ('bool', 'enum'):
        if parameter.kind == 'bool' and isinstance(raw, bool) or parameter.kind == 'enum' and raw in parameter.options:
            return raw
        raise HTTPException(422, f'{parameter.label}: выберите допустимое значение')
    try:
        if raw is None and parameter.default is None:
            return None
        if isinstance(raw, bool):
            raise ValueError
        value = Decimal(str(raw).replace(',', '.'))
        if not value.is_finite() or not Decimal(parameter.minimum) <= value <= Decimal(parameter.maximum):
            raise ValueError
        if value % Decimal(parameter.step):
            raise ValueError
        if parameter.kind in ('int', 'days'):
            return int(value)
        return format(value.quantize(Decimal(parameter.step)).normalize(), 'f')
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(422, f'{parameter.label}: укажите значение от {parameter.minimum} до {parameter.maximum}, шаг {parameter.step}') from None


def _time(value):
    return value.replace(tzinfo=value.tzinfo or timezone.utc)


def can_write(user):
    return bool(effective_roles(user) & {'head', 'admin'}) and 'calc_settings.write' in permissions(user)


def present(db, user):
    from .audit_v2 import who

    tenant = user['tenant_id']
    version, overrides = _snapshot(db, tenant)
    events = list(db.scalars(select(Audit).where(Audit.tenant_id == tenant, Audit.action == ACTION)
        .order_by(Audit.created_at.desc(), Audit.id.desc()).limit(100)))
    subjects = {event.actor for event in events} | {row.changed_by for row in overrides.values()}
    people = dict(db.execute(select(Employee.subject, Employee.name).where(
        Employee.tenant_id == tenant, Employee.subject.in_(subjects))).all()) if subjects else {}
    local_ids = {subject[6:] for subject in subjects - people.keys() if subject.startswith('local:')}
    if local_ids:
        people.update(('local:' + account_id, login) for account_id, login in db.execute(
            select(LocalAccount.id, LocalAccount.login).where(
                LocalAccount.tenant_id == tenant, LocalAccount.id.in_(local_ids))))

    def entry(key, scope=''):
        row = overrides.get((scope, key))
        return dict(value=_value(overrides, key, scope), changed=row is not None,
                    changed_by=who(row.changed_by, people)[0] if row else None,
                    changed_at=_time(row.changed_at) if row else None)

    return {'version': version, 'can_write': can_write(user),
            'sections': [{'key': section, 'label': label, 'parameters': [
                dict(asdict(parameter), key=key, **entry(key),
                     marketplaces={scope: entry(key, scope) for scope in PROVIDERS} if parameter.scopes else {})
                for key, parameter in PARAMETERS.items() if key.startswith(section + '.')
            ]} for section, label in SECTIONS],
            'history': [dict({'scope': ''}, id=event.id, at=_time(event.created_at),
                             actor=who(event.actor, people)[0]) | event.detail for event in events]}


def _targets(tenant_values, scoped_changes, reset):
    proposed = {('', key): normalize(key, value) for key, value in tenant_values.items()}
    for key in reset:
        if key not in PARAMETERS:
            raise HTTPException(422, f'Неизвестный параметр: {key}')
        proposed['', key] = RESET
    for entry in scoped_changes:
        key, scope = entry['key'], entry['scope']
        if key not in PARAMETERS:
            raise HTTPException(422, f'Неизвестный параметр: {key}')
        if scope not in PROVIDERS or not PARAMETERS[key].scopes:
            raise HTTPException(422, f'Параметр «{PARAMETERS[key].label}» недоступен для площадки {scope}')
        if (scope, key) in proposed:
            raise HTTPException(422, f'Повтор параметра: {scope}/{key}')
        proposed[scope, key] = RESET if entry.get('reset') else normalize(key, entry['value'])
    return proposed


RESET = object()
ORDERED = (
    ('abc.a_pct', 'abc.b_pct'), ('abc.x_pct', 'abc.y_pct'), ('ads.position_min', 'ads.position_max'),
    ('stock.turnover_fast', 'stock.turnover_normal'), ('stock.turnover_normal', 'stock.turnover_slow'),
    ('channels.effect_hold_pct', 'channels.effect_step_pct'),
    ('watch.disk_warning', 'watch.disk_critical'),
)


def _planned(overrides, proposed):
    planned = dict(overrides)
    changed = []
    for (scope, key), value in sorted(proposed.items()):
        token = (scope, key)
        previous = planned.get(token)
        if value is RESET or not scope and value == PARAMETERS[key].default:
            if previous:
                planned.pop(token)
                changed.append(token)
        elif previous is None or previous.value != value:
            planned[token] = Override(value, '', None)
            changed.append(token)
    for lower, upper in ORDERED:
        for scope in ('', *PROVIDERS) if PARAMETERS[lower].scopes else ('',):
            if Decimal(_value(planned, lower, scope)) > Decimal(_value(planned, upper, scope)):
                where = f' ({scope})' if scope else ''
                raise HTTPException(422, f'«{PARAMETERS[lower].label}» выше «{PARAMETERS[upper].label}»{where}')
    return planned, changed


def update(db, user, version, changes, reset=(), scoped_changes=()):
    tenant = user['tenant_id']
    proposed = _targets(changes, scoped_changes, reset)

    # The revision survives resets and serializes even the first write for a tenant.
    insert = pg_insert if db.get_bind().dialect.name == 'postgresql' else sqlite_insert
    db.execute(insert(PlatformDataVersion).values(tenant_id=tenant, domain=DOMAIN, version=0)
               .on_conflict_do_nothing(index_elements=['tenant_id', 'domain']))
    revision = db.scalar(select(PlatformDataVersion).where(PlatformDataVersion.tenant_id == tenant,
        PlatformDataVersion.domain == DOMAIN).with_for_update().execution_options(populate_existing=True))
    if revision.version != version:
        raise HTTPException(409, 'Параметры уже изменились. Перезагрузите значения.')
    _, overrides = _read(db, tenant)
    planned, changed = _planned(overrides, proposed)
    if changed:
        revision.version += 1
        at = now()
        for scope, key in changed:
            token = (scope, key)
            row = db.get(PlatformCalcSetting, (tenant, key, scope))
            if token not in planned:
                db.delete(row)
            elif row is None:
                db.add(PlatformCalcSetting(tenant_id=tenant, key=key, scope=scope, value=planned[token].value,
                                           version=revision.version, changed_by=user['id'], changed_at=at))
            else:
                row.value, row.version, row.changed_by, row.changed_at = planned[token].value, revision.version, user['id'], at
            log(db, user, ACTION, {'key': key, 'scope': scope, 'before': _value(overrides, key, scope),
                                   'after': _value(planned, key, scope), 'version': revision.version,
                                   'before_override': token in overrides, 'after_override': token in planned})
    if ('', 'site.track_clicks') in changed and _value(planned, 'site.track_clicks'):
        from . import site_tracking
        site_tracking.refresh(db, user, enabled=True)
    db.commit()
    if any(key.startswith(('site.', 'shop.')) or key == 'sync.onec_stale_hours' for _, key in changed):
        from .site_credentials import CACHE
        CACHE.invalidate(user['tenant_id'])
    db.info.pop(('calc-settings', tenant), None)
    return present(db, user)


def export_values(db, tenant):
    _, overrides = _snapshot(db, tenant)
    # Include the baseline values so importing a backup can also clear overrides.
    entries = [{'key': key, 'scope': '', 'value': _value(overrides, key)} for key in PARAMETERS]
    entries.extend({'key': key, 'scope': scope, 'value': override.value}
                   for (scope, key), override in sorted(overrides.items()) if scope)
    return {'format': 'slimteam.parameters.v1', 'entries': entries}


def preview_import(db, tenant, entries):
    version, overrides = _snapshot(db, tenant)
    changes, scoped_changes, seen = {}, [], set()
    for entry in entries:
        key, scope = entry['key'], entry['scope']
        if (scope, key) in seen:
            raise HTTPException(422, f'Повтор параметра: {scope}/{key}')
        seen.add((scope, key))
        if scope:
            scoped_changes.append(entry)
        else:
            changes[key] = entry['value']
    # A full backup includes every general value. Missing marketplace entries
    # for those keys are inherited in the source company.
    scoped_changes.extend({'key': key, 'scope': scope, 'reset': True, 'value': None}
                          for scope, key in overrides if scope and key in changes and (scope, key) not in seen)
    proposed = _targets(changes, scoped_changes, ())
    planned, changed = _planned(overrides, proposed)
    return {'version': version, 'differences': [
        {'key': key, 'scope': scope, 'before': _value(overrides, key, scope), 'after': _value(planned, key, scope),
         'reset': (scope, key) not in planned, 'before_override': (scope, key) in overrides,
         'after_override': (scope, key) in planned}
        for scope, key in changed
    ]}
