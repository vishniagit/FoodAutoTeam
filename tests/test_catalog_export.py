import base64
from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.domains import sku_matrix
from apps.api.models import Base, SKU
from apps.api.security import actor
from apps.api.services.catalog_export import MIME, workbook as export_workbook
from apps.api.services.sku_matrix import SML, workbook


def body(identity='one', version=3):
    return {'items': [{'sku_id': identity, 'version': version}]}


def decoded(response):
    assert response.status_code == 200, response.text
    parsed = workbook(base64.b64encode(response.content).decode(), 'Каталог')
    return {'headers': list(parsed['headers'].values()), 'rows': [{'cells': {parsed['headers'][column]: value
        for column, value in cells.items()}} for _, cells, _ in parsed['records']]}


def test_500_repetitive_long_rows_survive_import_zip_guards():
    from types import SimpleNamespace
    products = [SimpleNamespace(id=str(i), code=f'ZERO-{i:04}', name='Я'*200, category='Категория',
        brand='B'*120, ean=None, stock=0, status='draft', version=1, price=Decimal('0.01')) for i in range(500)]
    exported = export_workbook(products)
    parsed = workbook(base64.b64encode(exported).decode(), 'Каталог')
    assert len(parsed['records']) == 500 and parsed['records'][-1][1][2] == 'ZERO-0499'
