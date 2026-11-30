"""Independent review of order limits, redaction and shared-source allocation."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_api import client as client

from apps.api.calculation_models import CalculationRecord as Record
from apps.api.main import app as main_app
from apps.api.opex_models import OpexEntry
from apps.api.services import b2b_orders as service
from apps.api.workspace_models import InventoryIssue


@pytest.mark.parametrize('changes', [
    {'quantity': True}, {'quantity': 1.0}, {'quantity': 0}, {'quantity': 1000001},
    {'unit_price': True}, {'unit_price': 0.1}, {'unit_price': '0'},
    {'unit_price': '0.001'}, {'unit_price': 'NaN'}, {'unit_price': 'Infinity'},
    {'unit_price': '1000000000.01'},
])
def test_review_line_rejects_inexact_unbounded_or_nonfinite_values(changes):
    with pytest.raises(ValidationError):
        service.LineInput.model_validate({'sku_id': 'synthetic', 'sku_version': 1,
                                         'quantity': 1, 'unit_price': '0.01', **changes})
