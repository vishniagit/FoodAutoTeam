"""Shared limits of WB's supplier orders and sales statistics."""

# GET /api/v1/supplier/{orders,sales}, flag=0: nominal 80,000-row page.
# Reference: https://dev.wildberries.ru/openapi/reports
# Recheck attempted 2026-10-21; the official site returned an anti-bot challenge.
# Keep the existing sales limit; do not alter the shared category cooldown.
WB_STATISTICS_PAGE = 80000
