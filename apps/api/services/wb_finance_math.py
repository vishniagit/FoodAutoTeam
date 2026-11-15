"""One Decimal-based interpretation of the WB detailed settlement rows."""
from decimal import Decimal, InvalidOperation
from ..connectors.http import ResponseError

# WB seller instructions checked 2026-10-21 (the developer portal returns 498):
# https://seller.wildberries.ru/instructions/ru/ru/material/how-to-read-general-financial-report
# https://seller.wildberries.ru/instructions/ru/ru/material/how-to-read-fimancial-reports-detalization
# forPay already excludes commission/acquiring. Rebill transport is informative,
# not an additional seller deduction. Never subtract it from the payout again.
ZERO = Decimal(0)
GROUPS = {
    'commission': 'Комиссия WB', 'acquiring': 'Платёжные услуги',
    'logistics': 'Доставка и возвраты', 'storage': 'Хранение',
    'acceptance': 'Обработка и приёмка', 'penalties': 'Штрафы',
    'ads': 'Продвижение', 'loyalty': 'Программа лояльности',
    'other': 'Прочие удержания', 'compensation': 'Компенсации и корректировки',
}
MONEY_FIELDS = ('retailPriceWithDisc', 'forPay', 'acquiringFee', 'deliveryService',
                'paidStorage', 'paidAcceptance', 'penalty', 'deduction',
                'additionalPayment', 'cashbackAmount', 'cashbackCommissionChange',
                'cashbackDiscount', 'rebillLogisticCost')


def amount(raw, key):
    value = raw.get(key)
    if value in (None, ''): return ZERO
    try:
        if isinstance(value, bool): raise ValueError()
        result = Decimal(str(value))
        if not result.is_finite() or abs(result) > Decimal('1000000000000000'): raise ValueError()
        return result
    except (InvalidOperation, ValueError, TypeError):
        raise ResponseError('invalid_wb_finance_amount') from None


def split(raw):
    """Signed components reconcile to seller accrual, never to bank receipts."""
    values = {key: amount(raw, key) for key in MONEY_FIELDS}
    document, operation = str(raw.get('docTypeName') or ''), str(raw.get('sellerOperName') or '')
    sign = -1 if document == 'Возврат' else 1
    external = str(raw.get('nmId') or '') if raw.get('nmId') not in (0, '0') else ''
    components = {key: ZERO for key in GROUPS}
    revenue, sales, returns, seller_net = ZERO, 0, 0, ZERO
    if operation in ('Продажа', 'Возврат') and document in ('Продажа', 'Возврат'):
        units = raw.get('quantity')
        if isinstance(units, bool) or not isinstance(units, int) or units < 1:
            raise ResponseError('invalid_wb_finance_quantity')
        revenue = sign*values['retailPriceWithDisc']*units
        seller_net = sign*values['forPay']
        components['acquiring'] = -sign*values['acquiringFee']
        components['commission'] = seller_net-revenue-components['acquiring']
        sales, returns = (units, 0) if sign > 0 else (0, units)
    elif values['forPay']:
        components['compensation'] = sign*values['forPay']
    # Fields below carry the sign of their actual adjustment. A negative
    # deduction refunds the seller; it must not be changed into a new expense.
    for field, group in (('deliveryService', 'logistics'), ('paidStorage', 'storage'),
                         ('paidAcceptance', 'acceptance'), ('penalty', 'penalties')):
        components[group] -= values[field]
    category = 'ads' if 'продвижен' in str(raw.get('bonusTypeName') or '').casefold() else 'other'
    components[category] -= values['deduction']
    components['compensation'] += values['additionalPayment']
    # Loyalty adjustments are separate operations, signed by document type.
    components['loyalty'] -= sign*(values['cashbackAmount']+values['cashbackCommissionChange'])
    # A loyalty compensation's forPay is authoritative when present. The
    # separate discount column is used only when that operation has no forPay.
    if 'компенсация скидки' in operation.casefold() and not values['forPay']:
        components['compensation'] += sign*values['cashbackDiscount']
    return {'external_sku': external, 'revenue': revenue, 'sales': sales, 'returns': returns,
            'seller_net': seller_net, 'components': components,
            'payout': revenue+sum(components.values(), ZERO),
            'transport_reference': values['rebillLogisticCost']}


def sql_split(field, contains):
    """SQL equivalent of split for aggregates and paged operation filters.

    ``field`` supplies columns of a single json_to_record lateral join; parsing
    and row validation still belong to the existing ingestion/report pipeline.
    """
    from sqlalchemy import Numeric, case, cast, func
    def number(key):return func.coalesce(cast(func.nullif(field(key),''),Numeric(24,6)),0)
    sign=case((field('docTypeName')=='Возврат',-1),else_=1)
    sale=func.coalesce(field('sellerOperName').in_(('Продажа','Возврат')) & field('docTypeName').in_(('Продажа','Возврат')),False)
    revenue=case((sale,sign*number('retailPriceWithDisc')*number('quantity')),else_=0)
    acquiring=case((sale,-sign*number('acquiringFee')),else_=0)
    seller_net=case((sale,sign*number('forPay')),else_=0)
    promotion=contains(func.coalesce(field('bonusTypeName'),''),'продвижен')
    components={
        'commission':seller_net-revenue-acquiring,'acquiring':acquiring,
        'logistics':-number('deliveryService'),'storage':-number('paidStorage'),
        'acceptance':-number('paidAcceptance'),'penalties':-number('penalty'),
        'ads':case((promotion,-number('deduction')),else_=0),
        'other':case((promotion,0),else_=-number('deduction')),
        'loyalty':-sign*(number('cashbackAmount')+number('cashbackCommissionChange')),
        'compensation':case((~sale,sign*number('forPay')),else_=0)+number('additionalPayment')+
            case((contains(field('sellerOperName'),'компенсация скидки') & (number('forPay')==0),sign*number('cashbackDiscount')),else_=0),
    }
    # Acquiring and commission cancel in the payout; avoid duplicating their
    # expanded expressions in the SQL aggregate. Rebill is informative only.
    payout=seller_net+sum((value for key,value in components.items() if key not in {'commission','acquiring'}),0)
    return {'revenue':revenue,'payout':payout,'components':components}
