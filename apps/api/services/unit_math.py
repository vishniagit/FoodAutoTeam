"""Shared contribution and margin formula for actual and planned units."""
from decimal import Decimal

HUNDRED = Decimal(100)


def contribution(price, unit_cost, expenses):
    profit = price - unit_cost - expenses
    return profit, profit * HUNDRED / price if price else None


def marketplace_expenses(price, percent, fixed):
    return price * percent / HUNDRED + fixed
