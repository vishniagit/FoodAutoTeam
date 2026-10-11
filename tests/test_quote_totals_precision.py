from decimal import Decimal, getcontext, localcontext
from types import SimpleNamespace
from apps.api.services.supplier_quote_page import quote_totals


def row(**changes):
    return SimpleNamespace(unit_price=Decimal('1.01'), quantity=3, exchange_rate=Decimal('1.234567'),
        shipping=Decimal('0.02'), duties=Decimal('0.01'), tax=Decimal('0'), certification=Decimal('0'), **changes)


def test_accepted_maxima_do_not_overflow_or_round_source_digits():
    values = row()
    values.unit_price = Decimal('9999999999999999.99')
    values.quantity = 10000000
    values.exchange_rate = Decimal('999999999999.999999')
    values.shipping = values.duties = Decimal('0')
    precision = getcontext().prec
    total, unit = quote_totals(values)
    assert str(total) == '99999999999999999800000000000000000.10'
    assert str(unit) == '9999999999999999980000000000.00'
    assert getcontext().prec == precision


def test_cent_half_even_semantics_are_preserved_and_global_context_is_not_mutated():
    values = row()
    values.unit_price, values.quantity, values.exchange_rate = Decimal('1.005'), 1, Decimal('1')
    values.shipping = values.duties = Decimal('0')
    with localcontext() as context:
        context.prec = 6
        assert quote_totals(values) == (Decimal('1.00'), Decimal('1.00'))
        assert context.prec == 6


def test_undefined_legacy_quantity_does_not_invent_a_unit_cost():
    values = row()
    values.quantity = 0
    assert quote_totals(values) == (Decimal('0.03'), None)
