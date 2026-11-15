"""Semantic golden contract: stable cell types/formats, metadata and audit."""
from base64 import b64decode
from datetime import datetime
from io import BytesIO
from urllib.parse import unquote

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.models import Audit
from apps.api.services.xlsx_export import MONEY


def golden(response, engine, action):
    assert response.status_code == 200, response.text[:2000]
    if 'json' in response.headers['content-type']:
        content = b64decode(response.json()['content_base64'])
        filename = response.json()['filename']
    else:
        content = response.content
        disposition = response.headers['content-disposition']
        filename = unquote(disposition.split("filename*=UTF-8''")[1])
        assert response.headers['cache-control'] == 'no-store'
    assert filename.endswith('.xlsx') and len(filename.split('-')) >= 3
    book = load_workbook(BytesIO(content))
    conditions = dict(book['Условия выгрузки'].values)
    assert conditions['Автор'] and conditions['Фильтры']
    assert isinstance(conditions['Время МСК'], datetime)
    assert any(key.startswith('Период') for key in conditions)
    count = sum(max(0, page.max_row - 1) for page in book if page.title != 'Условия выгрузки')
    assert conditions['Количество строк'] == count
    for page in book:
        for row in page:
            for cell in row:
                if isinstance(cell.value, str):
                    assert cell.data_type == 's', (page.title, cell.coordinate)
                if '₽' in cell.number_format:
                    assert cell.number_format == MONEY
    with Session(engine) as db:
        audit = db.scalars(select(Audit).where(Audit.action == action).order_by(Audit.created_at.desc())).first()
        assert audit is not None
        assert audit.detail['filename'] == filename
        assert audit.detail['row_count'] == count
        assert 'filters' in audit.detail
        assert audit.detail['sheets'] == book.sheetnames
    return book
