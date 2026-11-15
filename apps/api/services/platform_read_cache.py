"""Legacy financial projections use the same private shared screen cache."""
from .platform_ops_cache import cached as screen_cached, clear
from .platform_watermarks import version as stamp


def cached(db, user, name, compute):
    return screen_cached(db, user, name, compute)
