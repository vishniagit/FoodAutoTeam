"""Shared default freshness for actionable marketplace stock snapshots."""
from datetime import timezone
from zoneinfo import ZoneInfo

STOCK_FRESH_MINUTES = 120


def business_day(at):
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(ZoneInfo('Europe/Moscow')).date()
