"""Existing report-cache keys and payloads, shared with the application DB."""
from sqlalchemy import Column, Table, Text
from .models import Base


def table(name, keys, values):
    return Table(name, Base.metadata,
                 *(Column(key, Text, primary_key=True) for key in keys),
                 *(Column(value, Text, nullable=False) for value in values))


reports = table('marketplace_reports', ('tenant', 'account', 'provider', 'since', 'until'), ('payload',))
limits = table('marketplace_report_limits', ('tenant', 'account', 'provider'), ('next_retry_at',))
names = table('marketplace_product_names', ('tenant', 'account', 'provider', 'sku'), ('name', 'article'))
