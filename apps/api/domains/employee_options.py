"""Bounded current employee choices; task/domain writes remain authoritative.

No SSO subjects or task workload rows are returned. A pagination bookmark is
not a snapshot: active status/roles are checked afresh on every page and write.
"""
from fastapi import APIRouter
from ..security import ROLES

router=APIRouter(prefix='/employee-options',tags=['employee-options'])
WORKING_ROLES=tuple(sorted(set(ROLES)-{'viewer'}))
MAX_ROLES=len(WORKING_ROLES)
