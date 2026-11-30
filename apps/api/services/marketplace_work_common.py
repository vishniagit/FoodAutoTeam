"""Shared helpers for marketplace capture and readouts."""
import hashlib
import json
import os
from datetime import timedelta, timezone


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def instant(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def coverage(jobs, since, until, *, allow_report_only=False):
    def complete(row):
        scope = (getattr(row, 'result', None) or {}).get('coverage_scope')
        if scope == 'partial': return False
        scoped = scope == 'report_only'
        if row.status == 'imported':
            return allow_report_only and scoped
        return row.status == 'done' and (allow_report_only or not scoped)
    intervals = sorted((max(row.since, since), min(row.until, until)) for row in jobs
                       if complete(row) and row.since <= until and row.until >= since)
    cursor = since
    for left, right in intervals:
        if left > cursor: return False
        cursor = max(cursor, right+timedelta(days=1))
    return cursor > until


def account_key(provider):
    if provider == 'ym': return os.getenv('YANDEX_BUSINESS_ID', '').strip() or 'unconfigured'
    return os.getenv(provider.upper()+'_ACCOUNT_ID', '').strip() or (os.getenv('OZON_CLIENT_ID', '').strip() if provider == 'ozon' else 'primary') or 'primary'
