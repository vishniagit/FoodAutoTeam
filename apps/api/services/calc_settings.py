"""Organization-wide calculation defaults and their audited overrides."""
from dataclasses import asdict, dataclass
from datetime import timezone
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import and_, inspect, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..local_account_models import LocalAccount
from ..models import Audit, now
from ..platform_models import PlatformCalcSetting, PlatformDataVersion
from ..security import permissions
from ..workspace_models import Employee
from .audit import log
from .audit_v2 import who

Value = str | int | bool | None
Kind = Literal['int', 'decimal', 'percent', 'money', 'days', 'bool', 'enum']
ACTION = 'calculation.settings_changed'
DOMAIN = 'calc_settings'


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


SECTIONS = (
    ('products', 'Товары и упущенная выручка'),
    ('unit', 'Калькулятор'),
    ('prices', 'Цены и акции'),
    ('ads', 'Реклама и биддер'),
    ('abc', 'ABC/XYZ'),
    ('supply', 'Прогноз и закупки'),
    ('insights', 'Подсказки'),
    ('card_audit', 'Аудит карточки'),
)

PARAMETERS = {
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
    'products.lost_days': Parameter('Окно упущенной выручки', 'дн.', 'days', 28, '1', '180', '1',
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
    'insights.anomaly_z': Parameter('Z-порог аномалии', '', 'decimal', '3', '0.01', '30', '0.01',
        'На сколько стандартных отклонений продажи или выручка должны отойти от среднего.', 'Аномалии'),
    'insights.anomaly_base': Parameter('Минимальная база аномалии', 'шт./день', 'decimal', '5', '0', '1000000', '0.01',
        'Средний объём продаж в базовом периоде для поиска аномалий.', 'Аномалии'),
    'insights.elasticity_steps': Parameter('Минимум ценовых ступеней', 'ступеней', 'int', 2, '1', '13', '1',
        'Сколько пригодных изменений цены нужно для оценки эластичности.', 'Эластичность цены'),
    'insights.elasticity_units': Parameter('Минимум наблюдений до смены цены', 'шт.', 'int', 5, '1', '1000000', '1',
        'Сколько продаж до смены цены требуется, чтобы включить ступень в расчёт.', 'Эластичность цены'),
}


def _read(db, tenant):
    # A projection session holds no transaction between reads, so inspect through the engine there;
    # elsewhere stay on the session connection (a shared SQLite connection would otherwise be reset).
    source = db.get_bind() if db.info.get('projection-request') else db.connection()
    if db.get_bind().dialect.name == 'sqlite' and not inspect(source).has_table(PlatformCalcSetting.__tablename__):
        return 0, {}
    # Read the revision and overrides in one statement, even at READ COMMITTED.
    seed = select(literal(tenant).label('tenant')).subquery()
    rows = db.execute(select(PlatformDataVersion.version, PlatformCalcSetting.key, PlatformCalcSetting.value)
        .select_from(seed).outerjoin(PlatformDataVersion, and_(PlatformDataVersion.tenant_id == seed.c.tenant,
                                                              PlatformDataVersion.domain == DOMAIN))
        .outerjoin(PlatformCalcSetting, PlatformCalcSetting.tenant_id == seed.c.tenant)).all()
    return rows[0].version or 0, {row.key: row.value for row in rows if row.key in PARAMETERS}


def _snapshot(db, tenant):
    # Projections close their read transaction after every materialized query, so they are cached per request
    # and must not pin a connection; other sessions cache per transaction.
    scope = db.info.get('projection-request')
    if scope is None:
        db.connection()
        scope = db.get_transaction()
    key = ('calc-settings', tenant)
    saved = db.info.get(key)
    if saved is None or saved[0] is not scope:
        saved = db.info[key] = (scope, _read(db, tenant))
    return saved[1]


def get(db, tenant, key):
    parameter = PARAMETERS[key]
    value = _snapshot(db, tenant)[1].get(key, parameter.default)
    return Decimal(value) if value is not None and parameter.kind in ('decimal', 'percent', 'money') else value


def normalize(key, raw):
    parameter = PARAMETERS.get(key)
    if parameter is None:
        raise HTTPException(422, f'Неизвестный параметр: {key}')
    try:
        if raw is None and parameter.default is None:
            return None
        if parameter.kind == 'bool' and isinstance(raw, bool):
            return raw
        if parameter.kind == 'enum' and raw in parameter.options:
            return raw
        if parameter.kind in ('bool', 'enum') or isinstance(raw, bool):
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


def present(db, user):
    tenant = user['tenant_id']
    version, overrides = _snapshot(db, tenant)
    events = list(db.scalars(select(Audit).where(Audit.tenant_id == tenant, Audit.action == ACTION)
        .order_by(Audit.created_at.desc(), Audit.id.desc()).limit(100)))
    subjects = {event.actor for event in events}
    people = dict(db.execute(select(Employee.subject, Employee.name).where(
        Employee.tenant_id == tenant, Employee.subject.in_(subjects))).all()) if subjects else {}
    local_ids = {subject[6:] for subject in subjects - people.keys() if subject.startswith('local:')}
    if local_ids:
        people.update(('local:' + account_id, login) for account_id, login in db.execute(
            select(LocalAccount.id, LocalAccount.login).where(
                LocalAccount.tenant_id == tenant, LocalAccount.id.in_(local_ids))))
    return {'version': version, 'can_write': 'calc_settings.write' in permissions(user),
            'sections': [{'key': section, 'label': label, 'parameters': [
                dict(asdict(parameter), key=key, value=overrides.get(key, parameter.default), changed=key in overrides)
                for key, parameter in PARAMETERS.items() if key.startswith(section + '.')
            ]} for section, label in SECTIONS],
            'history': [dict(id=event.id, at=event.created_at.replace(tzinfo=event.created_at.tzinfo or timezone.utc),
                             actor=who(event.actor, people)[0], **event.detail)
                        for event in events]}


def update(db, user, version, changes, reset=()):
    tenant = user['tenant_id']
    proposed = {key: normalize(key, value) for key, value in changes.items()}
    for key in reset:
        if key not in PARAMETERS:
            raise HTTPException(422, f'Неизвестный параметр: {key}')
        proposed[key] = PARAMETERS[key].default

    # The revision survives resets and serializes even the first write for a tenant.
    insert = pg_insert if db.get_bind().dialect.name == 'postgresql' else sqlite_insert
    db.execute(insert(PlatformDataVersion).values(tenant_id=tenant, domain=DOMAIN, version=0)
               .on_conflict_do_nothing(index_elements=['tenant_id', 'domain']))
    revision = db.scalar(select(PlatformDataVersion).where(PlatformDataVersion.tenant_id == tenant,
        PlatformDataVersion.domain == DOMAIN).with_for_update().execution_options(populate_existing=True))
    if revision.version != version:
        raise HTTPException(409, 'Параметры уже изменились. Перезагрузите значения.')
    _, overrides = _read(db, tenant)
    current = {key: overrides.get(key, parameter.default) for key, parameter in PARAMETERS.items()}
    effective = current | proposed
    for lower, upper in (('abc.a_pct', 'abc.b_pct'), ('abc.x_pct', 'abc.y_pct'),
                         ('ads.position_min', 'ads.position_max')):
        if Decimal(effective[lower]) > Decimal(effective[upper]):
            raise HTTPException(422, f'«{PARAMETERS[lower].label}» выше «{PARAMETERS[upper].label}»')
    changed = {key: value for key, value in proposed.items() if value != current[key]}
    if changed:
        revision.version += 1
        at = now()
        for key, value in changed.items():
            row = db.get(PlatformCalcSetting, (tenant, key))
            if value == PARAMETERS[key].default:
                db.delete(row)
            elif row is None:
                db.add(PlatformCalcSetting(tenant_id=tenant, key=key, value=value, version=revision.version,
                                           changed_by=user['id'], changed_at=at))
            else:
                row.value, row.version, row.changed_by, row.changed_at = value, revision.version, user['id'], at
            log(db, user, ACTION, {'key': key, 'before': current[key], 'after': value, 'version': revision.version})
    db.commit()
    db.info.pop(('calc-settings', tenant), None)
    return present(db, user)
