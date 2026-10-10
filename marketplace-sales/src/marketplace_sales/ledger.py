"""Amounts are stored as integer kopecks; imports are idempotent."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import sqlite3


@dataclass(frozen=True)
class Sale:
    marketplace: str
    external_id: str
    sku: str
    sold_at: str
    quantity: int
    amount: str
    kind: str = "sale"

    def values(self):
        if self.marketplace not in {"wb", "ozon"} or self.kind not in {"sale", "return"}:
            raise ValueError("marketplace: wb/ozon; kind: sale/return")
        if not self.external_id or not self.sku:
            raise ValueError("external_id and sku are required")
        date.fromisoformat(self.sold_at)
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int) or self.quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        try:
            value = Decimal(self.amount)
            if not value.is_finite() or value < 0 or value * 100 != (value * 100).to_integral_value():
                raise ValueError("amount must be non-negative with at most two decimal places")
            cents = int(value * 100)
        except InvalidOperation as exc:
            raise ValueError("invalid amount") from exc
        return (self.marketplace, self.external_id, self.sku, self.kind,
                self.sold_at, self.quantity, cents)


class Ledger:
    def __init__(self, path="sales.sqlite3"):
        self.connection = sqlite3.connect(path)
        self.connection.execute("""CREATE TABLE IF NOT EXISTS sales (
            marketplace TEXT NOT NULL, external_id TEXT NOT NULL,
            sku TEXT NOT NULL, kind TEXT NOT NULL, sold_at TEXT NOT NULL,
            quantity INTEGER NOT NULL, amount INTEGER NOT NULL,
            PRIMARY KEY (marketplace, external_id, sku, kind))""")

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def import_sales(self, sales):
        # Validate the entire batch before changing the database.
        rows = [sale.values() for sale in sales]
        with self.connection:
            self.connection.executemany("""INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (marketplace, external_id, sku, kind) DO UPDATE SET
                sold_at=excluded.sold_at, quantity=excluded.quantity, amount=excluded.amount""", rows)
        return len(rows)

    def summary(self, since="0001-01-01", until="9999-12-31"):
        date.fromisoformat(since)
        date.fromisoformat(until)
        if since > until:
            raise ValueError("since must not be after until")
        rows = self.connection.execute("""SELECT marketplace,
            SUM(CASE WHEN kind='sale' THEN quantity ELSE -quantity END),
            SUM(CASE WHEN kind='sale' THEN amount ELSE -amount END)
            FROM sales WHERE sold_at BETWEEN ? AND ? GROUP BY marketplace""", (since, until))
        return [{"marketplace": m, "net_quantity": q,
                 "net_amount_rub": format(Decimal(a) / 100, ".2f")} for m, q, a in rows]
