"""Shared router for the v2 workspace endpoints."""
from fastapi import APIRouter


router = APIRouter(prefix='/v2',tags=['workspace-v2'])
