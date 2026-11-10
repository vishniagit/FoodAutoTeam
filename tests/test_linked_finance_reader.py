"""Synthetic linked sources: selected XML, layout drift and immutable evidence."""
from datetime import date
from io import BytesIO
from zipfile import ZipFile,ZIP_STORED
import pytest
from test_cash_import import row,header
from test_unit_cost_workbook import xlsx
from apps.api.services.calculation_import import read_file,read_linked_file,semantic_errors
from apps.api.services.cash_import import parse_statement,read_linked_statement,statement_date
from apps.api.services.pnl_sales_import import preview


def source_book():
    return {'sheets':[
        {'name':'затраты факт','rows':[header(),row(2,A='октябрь 2026',B='аренда',E='2026-10-09',F='100',I='900')]},
        {'name':'план затрат','rows':[row(1,C='ПРОГНОЗ'),row(2,B='Затраты',C='октябрь 2026'),
            row(3,B='аренда',C='100'),row(4,B='неизвестная статья',C='40'),row(5,B='Общие затраты факт',C='140'),
            row(6,B='ОБЩИЕ ПРОДАЖИ факт/прогноз',C='1000'),row(7,B='Остаток денег',C='900000')]},
        {'name':'ДДС','rows':[row(1,A='Сводка')]},
        {'name':'Посторонний лист','rows':[row(1,A='Неподключённые данные')]}]}


def test_linked_large_media_are_not_read_and_manual_upload_limit_is_unchanged(tmp_path):
    out=BytesIO(xlsx(source_book()))
    with ZipFile(out,'a',compression=ZIP_STORED) as archive:archive.writestr('xl/media/unused.jpg',b'x'*(11*1024*1024))
    content=out.getvalue();path=tmp_path/'synthetic.xlsx';path.write_bytes(content)
    with pytest.raises(ValueError,match='10 МБ'):read_file(content,'synthetic.xlsx')
    book=read_linked_file(path)
    assert [sheet['name'] for sheet in book['sheets']]==['затраты факт','план затрат','ДДС']
    parsed=read_linked_statement(path,'stable-source',as_of=date(2026,11,9))
    plans=[item for item in parsed['operations'] if item['source']['purpose']=='plan']
    assert len(plans)==2 and sum(int(item['amount'].split('.')[0]) for item in plans)==140
    assert parsed['profile_metadata']['plan_article_column']=='B'
    report=next(item for item in parsed['reports'] if item.get('posting')=='monthly_plan_only')
    assert report['expense_stop_row']==5 and report['control_totals'][0]['complete']
    assert plans[1]['source']['label']=='неизвестная статья'
    assert preview(book,'2026-10','synthetic')['rows'][0]['amount']=='1000.00'


def test_missing_selected_sheet_unknown_profile_and_size_fail_closed(tmp_path):
    path=tmp_path/'source.xlsx';path.write_bytes(xlsx(source_book()))
    with pytest.raises(ValueError,match='missing_sheet'):read_linked_file(path,selected_sheets=['missing'])
    with pytest.raises(ValueError,match='профиль'):read_linked_statement(path,'source',profile='unknown')
    with path.open('wb') as stream:stream.truncate(64*1024*1024+1)
    with pytest.raises(ValueError,match='64 МБ'):read_linked_file(path)


def test_all_date_formats_preserve_an_implausible_year_and_require_review():
    for value in ('2025-01-15','15.01.2025','45672'):
        parsed,issue=statement_date(value,date(2026,1,1))
        assert parsed==date(2025,1,15) and issue=='date_period_mismatch'
    book={'sheets':[{'name':'затраты факт','rows':[header(),row(2,A='январь 2026',B='аренда',E='45672',F='100',I='900')]}]}
    result=parse_statement(book,'source',as_of=date(2026,11,9))
    item=result['operations'][0]
    assert item['paid_on']=='2025-01-15' and item['review']
    assert item['source']['raw_payment_date']=='45672'
    assert not result['accounts'][0]['opening_verified']


def test_cached_string_errors_are_detected_and_auxiliary_errors_do_not_block_expenses():
    book=source_book()
    book['sheets'][0]['rows'][1]['cells'].append({'cell':'G2','v':'#REF!','formula':'#REF!+1'})
    book['sheets'][1]['rows'].append(row(8,C='#REF!'))
    assert len(semantic_errors(book))==2
    parsed=parse_statement(book,'source')
    payment=next(item for item in parsed['semantic_errors'] if item['cell']=='G2')
    auxiliary=next(item for item in parsed['semantic_errors'] if item['cell']=='C8')
    assert payment['blocking'] and payment['scope']=='payment'
    assert not auxiliary['blocking'] and auxiliary['scope']=='auxiliary'


def test_missing_boundary_and_ambiguous_article_columns_reject_linked_profile():
    book=source_book();plan=book['sheets'][1]
    plan['rows']=[entry for entry in plan['rows'] if entry['r'] not in (5,6)]
    with pytest.raises(ValueError,match='граница'):parse_statement(book,'source',profile='team_finance_v1')
    plan['rows'][1]['cells'].append({'cell':'A2','v':'Статья'})
    with pytest.raises(ValueError,match='Неоднозначная'):parse_statement(book,'source')


def test_monthly_forecast_remains_a_plan_after_its_calendar_month_has_passed():
    before=parse_statement(source_book(),'same-source',as_of=date(2026,9,1))
    after=parse_statement(source_book(),'same-source',as_of=date(2026,11,9))
    def plans(parsed):return [item for item in parsed['operations'] if item['source']['sheet']=='план затрат']
    assert all(item['planned'] and item['paid_on'] is None for item in plans(before)+plans(after))
    assert [item['source_key'] for item in plans(before)]==[item['source_key'] for item in plans(after)]
