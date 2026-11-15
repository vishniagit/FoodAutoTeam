from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.models import Audit
from apps.api.services import xlsx_export as xl
from test_platform_api_core import engine, populated, offline  # noqa: F401


def test_literal_strings_money_xml_percent_and_moscow(engine, populated, monkeypatch):
    instant = datetime(2026, 11, 15, 22, 30, tzinfo=timezone.utc)
    monkeypatch.setattr(xl, 'now', lambda: instant)
    book = xl.workbook()
    texts = ['=SUM(A1)', '+cmd', '-10% скидка', '@name']
    xl.sheet(book, 'Данные', [[text, Decimal('1367416.32'), Decimal('12.34'), instant, date(2026, 11, 15)] for text in texts],
             list(range(5)), kinds={1: 'money', 2: 'percent'})
    with Session(engine) as db:
        result = xl.finish(db, {'tenant_id': 'pa1', 'id': 'person'}, book,
                           xl.filename('финансы', 'журнал', '2026-11'), [('Период', '2026-11')],
                           action='test.exported', filters={'provider': 'wb', 'q': '=искать'})
    assert isinstance(result.content, bytes)
    reopened = load_workbook(BytesIO(result.content))
    ws = reopened['Данные']
    assert [ws.cell(i, 1).value for i in range(2, 6)] == texts
    assert all(ws.cell(i, 1).data_type == 's' for i in range(2, 6))
    assert ws['B2'].value == 1367416.32 and ws['B2'].number_format == xl.MONEY
    assert ws['C2'].value == 12.34 and ws['C2'].number_format == xl.PERCENT
    assert ws['D2'].value == datetime(2026, 11, 16, 1, 30)
    conditions = dict(reopened[xl.CONDITIONS].values)
    assert conditions['Автор'] == 'Менеджер'
    assert conditions['Время МСК'] == datetime(2026, 11, 16, 1, 30)
    assert conditions['Фильтры'] == 'Площадка: WB; Поиск: =искать'
    # Inspect the packaged OOXML as well as the optional LibreOffice render,
    # so CI without office software still checks the serialized style. Excel grammar uses comma grouping and a dot for decimals;
    # ru-RU renders 1367416.32 as 1 367 416,32 ₽.
    with ZipFile(BytesIO(result.content)) as archive:
        ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        styles = ET.fromstring(archive.read('xl/styles.xml'))
        assert xl.MONEY in [v.attrib['formatCode'] for v in styles.findall('s:numFmts/s:numFmt', ns)]
        data = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        cell = data.find('.//s:c[@r="B2"]', ns)
        assert cell.attrib['t'] == 'n' and cell.find('s:v', ns).text == '1367416.32'
        assert data.find('.//s:f', ns) is None


@pytest.mark.parametrize('failure', ['rows', 'bytes'])
def test_rejected_export_is_422_and_not_audited(engine, populated, monkeypatch, failure):
    book = xl.workbook()
    xl.sheet(book, 'Данные', [['=literal', Decimal('1.01')]], ['name', 'money'], kinds={'money': 'money'})
    monkeypatch.setattr(xl, 'MAX_ROWS' if failure == 'rows' else 'MAX_BYTES', 0 if failure == 'rows' else 10)
    with Session(engine) as db:
        with pytest.raises(HTTPException) as exc:
            xl.finish(db, {'tenant_id': 'pa1', 'id': 'person'}, book, 'test.xlsx', [], action='test.exported')
        assert exc.value.status_code == 422 and 'Выгрузка превышает' in exc.value.detail
        assert db.scalar(select(Audit).where(Audit.action == 'test.exported')) is None


def test_sheet_bounds_generators_across_multiple_sheets(monkeypatch):
    monkeypatch.setattr(xl, 'MAX_ROWS', 2)
    book = xl.workbook()
    xl.sheet(book, 'Один', [[1]], ['n'])
    consumed = []
    def rows():
        for i in range(100):
            consumed.append(i)
            yield [i]
    with pytest.raises(HTTPException):
        xl.sheet(book, 'Два', rows(), ['n'])
    assert consumed == [0, 1]


def test_every_journal_kind_has_a_russian_display_name():
    from apps.api.services.cash_import import KINDS
    for kind in KINDS:
        assert xl.human(kind) != kind


def test_money_displays_in_russian_libreoffice(tmp_path):
    import os
    import shutil
    import subprocess
    office = shutil.which('libreoffice')
    if office is None:
        pytest.skip('LibreOffice отсутствует; формат проверяется отдельным XML-тестом')
    profile = tmp_path/'profile'
    (profile/'user').mkdir(parents=True)
    (profile/'user/registrymodifications.xcu').write_text('''<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry"><item oor:path="/org.openoffice.Setup/L10N"><prop oor:name="ooSetupSystemLocale" oor:op="fuse"><value>ru-RU</value></prop></item></oor:items>''')
    book = xl.workbook()
    page = xl.sheet(book, 'Деньги', [[Decimal('1367416.32')]], ['amount'], kinds={'amount': 'money'})
    page.column_dimensions['A'].width = 32
    source = tmp_path/'golden.xlsx'
    book.save(source)
    output = tmp_path/'output'
    output.mkdir()
    runtime = tmp_path/'runtime'
    runtime.mkdir(mode=0o700)
    result = subprocess.run([office, '-env:UserInstallation='+profile.as_uri(), '--headless', '--convert-to',
        'csv:Text - txt - csv (StarCalc):59,34,76,1,,1049,false,true,true,false,false,0',
        '--outdir', str(output), str(source)], capture_output=True, text=True, timeout=30,
        env={**os.environ, 'TMPDIR': str(tmp_path), 'XDG_CACHE_HOME': str(tmp_path/'cache'),
             'XDG_RUNTIME_DIR': str(runtime), 'GSETTINGS_BACKEND': 'memory'})
    assert result.returncode == 0, result.stderr
    rendered = (output/'golden.csv').read_text(encoding='utf-8-sig').replace('\u00a0', ' ').replace('\u202f', ' ')
    assert '1 367 416,32 ₽' in rendered
