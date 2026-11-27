"""Moscow calendar cutoffs for provisional operational sales and orders."""
from datetime import timedelta

from . import calc_settings
from .marketplace_reports import today


NOTE = 'Данные дополняются'


def cutoffs(db, tenant, at=None):
    at = at or today()
    days = {provider: calc_settings.get(db, tenant, 'sync.settle_days', provider) for provider in calc_settings.PROVIDERS}
    return {provider: at-timedelta(days=lag+1 if lag else 0) for provider, lag in days.items()}


def cutoff(limits, provider=None):
    return limits[provider] if provider in limits else min(limits.values())


def mature(window, limits, provider=None):
    end = min(window.until, cutoff(limits, provider))
    return window.model_copy(update={'until': end}) if window.since <= end else None
