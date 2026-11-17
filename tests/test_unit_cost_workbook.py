"""Regression for the changed team workbook and read-only cost reconciliation."""
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client
from test_calculation_center import sku, ROOT
from test_unit_cost_upload import read, preview, apply, second
from apps.api.main import app
from apps.api.models import SKU
from apps.api.calculation_models import CalculationImport, ProductCostVersion, CalculationSourceRow
from apps.api.services.calculation_import import NS, normalize, read_file
from apps.api.services.unit_cost_workbook import detect
from apps.api.services.unit_cost_review import financial_checks


def row(line, values):
    return {'r': line, 'cells': [{'cell': col+str(line), **(value if isinstance(value, dict) else {'v': str(value)})} for col, value in values.items()]}


def workbook(old=False):
    name_col, cost_col, price_col = ('I', 'O', 'J') if old else ('N', 'T', 'O')
    return {'sheets': [{'name': 'юнит прогноз вбозон', 'rows': [
        row(1, {'B': 'Код SKU' if old else ' ', 'D': 'Статус', name_col: 'Наименование', cost_col: 'Себестоимость', price_col: 'Цена на МП'}),
        row(5, {'B': 'CALC-1', 'D': 'активный', name_col: 'Сгущёнка 2 шт.', cost_col: {'v': '376', 'formula': '(181+7)*2'}, price_col: '1470'}),
    ]}]}


def xlsx(book):
    result = BytesIO()
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    with ZipFile(result, 'w') as z:
        meta = ET.Element(NS+'workbook'); sheets = ET.SubElement(meta, NS+'sheets')
        rels = ET.Element('Relationships', xmlns='http://schemas.openxmlformats.org/package/2006/relationships')
        for i, sheet in enumerate(book['sheets'], 1):
            ET.SubElement(sheets, NS+'sheet', name=sheet['name'], sheetId=str(i), attrib={'{'+rel+'}id': 'rId'+str(i)})
            ET.SubElement(rels, 'Relationship', Id='rId'+str(i), Target=f'worksheets/sheet{i}.xml', Type=rel+'/worksheet')
            root = ET.Element(NS+'worksheet'); data = ET.SubElement(root, NS+'sheetData')
            for entry in sheet['rows']:
                r = ET.SubElement(data, NS+'row', r=str(entry['r']))
                for c in entry['cells']:
                    cell = ET.SubElement(r, NS+'c', r=c['cell'], t='str')
                    if c.get('v') is not None: ET.SubElement(cell, NS+'v').text = c['v']
                    if 'formula' in c: ET.SubElement(cell, NS+'f').text = c['formula']
            z.writestr(f'xl/worksheets/sheet{i}.xml', ET.tostring(root))
        z.writestr('xl/workbook.xml', ET.tostring(meta))
        z.writestr('xl/_rels/workbook.xml.rels', ET.tostring(rels))
    return result.getvalue()


@pytest.mark.parametrize('old', [False, True])
def test_both_import_paths_read_cost_not_selling_price_and_keep_formula(old):
    book = read_file(xlsx(workbook(old)), 'unit.xlsx')
    sheet = detect(book)[0]; entry = sheet['rows'][0]
    evidence = next(r for r in normalize(book) if r['kind'] == 'cost')
    assert entry['cost'] == evidence['cost'] == '376'
    assert evidence['name'] == entry['name'] == 'Сгущёнка 2 шт.'
    assert evidence['cost_cell'] == entry['cost_cell'] == ('O5' if old else 'T5')
    assert evidence['formulas'][entry['cost_cell']] == entry['formula'] == '(181+7)*2'


def test_primary_is_selected_before_stale_secondary_and_unknown_primary_fails_closed():
    book = workbook(); book['sheets'].insert(0, {'name': 'Юнит Инт маг', 'rows': [
        row(1, {'B': 'Код SKU', 'I': 'Наименование', 'M': 'Себестоимость'}), row(2, {'B': 'CALC-1', 'I': 'Сгущёнка', 'M': '390'})]})
    assert detect(book)[0]['rows'][0]['cost'] == '376'
    book['sheets'][1]['rows'][0]['cells'] = [c for c in book['sheets'][1]['rows'][0]['cells'] if c['cell'] != 'T1']
    for reader in (detect, normalize):
        with pytest.raises(ValueError, match='Не распознаны колонки основного листа'): reader(book)


def test_unrelated_repeated_headers_are_evidence_but_ambiguous_cost_sheets_are_rejected():
    book=workbook();unrelated={'name':'Бюджет','rows':[row(1,{'A':'Наименование','B':'Наименование','C':'Себестоимость','D':'Себестоимость'})]}
    book['sheets'].append(unrelated)
    assert detect(book)[0]['rows'][0]['cost']=='376'
    assert any(r['sheet']=='Бюджет' and r['kind']=='evidence' for r in normalize(book))
    unrelated['rows'][0]['cells'].extend(row(1,{'E':'Код SKU'})['cells'])
    with pytest.raises(ValueError,match='Неоднозначные колонки'):detect(book)


@pytest.mark.parametrize('heading',['Закупочная цена','Себестоимость закупочная у поставщика'])
def test_purchase_price_is_a_component_candidate_and_cannot_publish_as_full_cost(client,heading):
    sku(client);book=workbook()
    next(cell for cell in book['sheets'][0]['rows'][0]['cells'] if cell['cell']=='T1')['v']=heading
    sheet=detect(book)[0];entry=sheet['rows'][0]
    assert sheet['cost_basis']=='purchase_component' and entry['cost'] is None
    assert entry['purchase_price']=='376' and entry['source_cost']=='376'
    candidate=next(item for item in normalize(book) if item['kind']=='candidate')
    assert candidate['purchase_price']=='376' and candidate['cost'] is None and candidate['issues']
    report=preview(client,sheet)
    assert report['items'][0]['state']=='invalid' and report['items'][0]['cost'] is None
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(ProductCostVersion))==0


def test_missing_formula_cache_is_not_evaluated_and_cost_error_is_invalid(client):
    sku(client); book = workbook()
    next(c for c in book['sheets'][0]['rows'][1]['cells'] if c['cell']=='T5')['v'] = None
    sheet = detect(read_file(xlsx(book), 'unit.xlsx'))[0]
    result = preview(client, sheet)['items'][0]
    assert result['state'] == 'invalid' and result['cost'] is None and result['issues']
    assert result['formula'] == '(181+7)*2'


def test_same_price_different_products_and_case_variants_cannot_be_published(client):
    sku(client)
    sheet = read(client, 'Код SKU;Наименование;Себестоимость\nCALC-1;Вино;281\ncalc-1;Мохито;281\n')
    report = preview(client, sheet)
    assert [r['state'] for r in report['items']] == ['conflict', 'conflict']
    assert apply(client, sheet, report, ['CALC-1']).status_code == 422
    sheet = read(client, 'Код SKU;Наименование;Себестоимость\nUNKNOWN-1;Вино;281\nunknown-1;Мохито;281\n')
    assert [r['state'] for r in preview(client, sheet)['items']] == ['conflict', 'conflict']


def test_whole_workbook_review_finds_secondary_candidates_and_does_not_write(client):
    identity = sku(client); other = second('CALC-2', 'Чай')
    with Session(app.state.engine) as db:
        db.get(SKU, identity).cost = Decimal('390'); db.commit()
    book = workbook(); book['sheets'].append({'name': 'Черновик', 'rows': [row(1, {'A': 'Код SKU','B': 'Наименование','C': 'Себестоимость'}),row(2, {'A': 'CALC-2','B': 'Чай','C': '244'})]})
    response = client.post(ROOT+'/unit-costs/read-file', params={'filename':'unit.xlsx'}, content=xlsx(book))
    assert response.status_code == 200, response.text
    review = response.json()['review']
    assert any(r['code']=='CALC-1' for r in review['changed'])
    candidate = next(r for r in review['missing'] if r['code']=='CALC-2')['candidates'][0]
    assert (candidate['sheet'],candidate['line'],candidate['cost'],candidate['confirmed']) == ('Черновик',2,'244',False)
    assert not review['prices_confirmed']
    with Session(app.state.engine) as db:
        assert db.get(SKU,identity).cost == Decimal('390') and db.get(SKU,other).cost == 0
        assert db.scalar(select(func.count()).select_from(ProductCostVersion)) == 0
        assert db.scalar(select(func.count()).select_from(CalculationImport)) == 0


def test_apply_requires_date_and_changed_cost_keeps_earlier_history(client):
    identity = sku(client)
    sheet = read(client, 'Код SKU;Себестоимость\nCALC-1;390\n')
    report = preview(client, sheet)
    assert apply(client,sheet,report,['CALC-1'],effective_on=None).status_code == 422
    assert apply(client,sheet,report,['CALC-1']).status_code == 201
    changed = read(client, 'Код SKU;Себестоимость\nCALC-1;376\n')
    report = preview(client, changed, '2026-10-29')
    assert apply(client,changed,report,['CALC-1']).status_code == 201
    with Session(app.state.engine) as db:
        versions = list(db.scalars(select(ProductCostVersion).where(ProductCostVersion.sku_id==identity).order_by(ProductCostVersion.effective_on)))
        assert [(str(v.effective_on),v.unit_cost) for v in versions] == [('2026-01-01',Decimal('390')),('2026-10-29',Decimal('376'))]


def test_upload_preserves_original_cost_formula_and_shows_legacy_cost(client):
    identity = sku(client)
    with Session(app.state.engine) as db:
        db.get(SKU, identity).cost = Decimal('390'); db.commit()
    sheet = detect(workbook())[0]
    report = preview(client, sheet)
    assert report['items'][0]['state']=='changed' and report['items'][0]['current']=='390.000000'
    assert apply(client,sheet,report,['CALC-1']).status_code == 201
    with Session(app.state.engine) as db:
        source = db.scalar(select(CalculationSourceRow))
        assert source.payload['cost_cell']=='T5' and source.payload['formulas']=={'T5':'(181+7)*2'}
        assert db.get(SKU, identity).cost==Decimal('376')
        from datetime import date
        from apps.api.services.product_cost_history import DatedCosts
        dated=DatedCosts(db,'demo',[identity]);product=db.get(SKU,identity)
        assert dated.value(product,date(2025,12,31))==Decimal('390')
        # Owner decision 17.11.2026: a return without a sale date is priced at the cost on the return date.
        assert dated.value(product,date(2026,1,2),returned=True)==Decimal('376')
        assert identity in dated.return_estimated


def test_existing_quick_cost_register_keeps_legacy_price_before_the_first_dated_edit(client):
    from datetime import timedelta
    from apps.api.services.calculation_center import business_today
    from apps.api.services.product_cost_history import DatedCosts
    identity=sku(client)
    with Session(app.state.engine) as db:
        product=db.get(SKU,identity);product.cost=Decimal('390');db.commit();version=product.version
    response=client.post('/v2/products/costs',json={'items':[{'id':identity,'version':version,'cost':'376'}]})
    assert response.status_code==200 and response.json()['saved']==1,response.text
    with Session(app.state.engine) as db:
        today=business_today(db,'demo');product=db.get(SKU,identity);dated=DatedCosts(db,'demo',[identity])
        assert dated.value(product,today-timedelta(days=1))==Decimal('390')
        assert dated.value(product,today)==Decimal('376')


def test_preview_does_not_backdate_without_explicit_history_choice(client,monkeypatch):
    from datetime import date
    from apps.api.services import unit_cost_upload as upload
    sku(client); sheet = read(client,'Код SKU;Себестоимость\nCALC-1;376\n')
    monkeypatch.setattr(upload.center,'business_today',lambda *_:date(2026,10,30))
    monkeypatch.setattr(upload,'history_start',lambda *_:date(2026,7,14))
    body={'sheet':sheet['name'],'rows':sheet['rows']}
    assert client.post(ROOT+'/unit-costs/preview',json=body).json()['effective_on']=='2026-10-30'
    history=client.post(ROOT+'/unit-costs/preview',json={**body,'whole_history':True}).json()
    assert history['effective_on']=='2026-07-14'
    assert apply(client,sheet,history,['CALC-1'],effective_on=None,whole_history=True).status_code==201


def test_review_cli_saves_only_evidence_and_repeated_import_is_idempotent(client,tmp_path,monkeypatch):
    import sys
    from scripts.review_unit_costs import main
    identity=sku(client)
    with Session(app.state.engine) as db:
        db.get(SKU,identity).cost=Decimal('390');db.commit()
    source=tmp_path/'unit.xlsx';source.write_bytes(xlsx(workbook()))
    config=tmp_path/'database.env';config.write_text('DATABASE_URL='+str(app.state.engine.url))
    report=tmp_path/'review.json';export=tmp_path/'review.csv'
    monkeypatch.setattr(sys,'argv',['review_unit_costs',str(source),'--database-env',str(config),'--tenant','demo',
        '--source','https://example.com/team-unit','--save-review','--json',str(report),'--csv',str(export)])
    main();main()
    assert export.exists() and report.exists()
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(CalculationImport))==1
        assert db.scalar(select(func.count()).select_from(ProductCostVersion))==0
        assert db.get(SKU,identity).cost==Decimal('390')
        source=db.scalar(select(CalculationSourceRow).where(CalculationSourceRow.kind=='cost'))
        assert source.status=='review' and source.payload['cost']=='376'


def test_manual_correction_can_be_reviewed_then_applied_without_losing_original(client):
    identity=sku(client)
    sheet=read(client,'Код SKU;Наименование;Себестоимость\nTYPO-1;Сгущёнка;390\n')
    sheet['rows'][0].update(code='CALC-1',cost='376',correction_note='Исправлены код и упаковка')
    body={'sheet':sheet['name'],'rows':sheet['rows'],'name':'Оперативные правки','source_ref':'Расчёт команды'}
    reviewed=client.post(ROOT+'/unit-costs/review',json=body)
    assert reviewed.status_code==201,reviewed.text
    assert reviewed.json()['prices_confirmed'] is False
    assert client.post(ROOT+'/unit-costs/review',json=body).json()['unchanged']
    with Session(app.state.engine) as db:
        assert db.get(SKU,identity).cost==0
        assert db.scalar(select(func.count()).select_from(ProductCostVersion))==0
        source=db.scalar(select(CalculationSourceRow).where(CalculationSourceRow.kind=='cost'))
        assert source.status=='review' and source.payload['raw']['code']=='TYPO-1'
        assert source.payload['raw']['cost']=='390'
        assert source.payload['manual_correction']=={'code':'CALC-1','cost':'376','note':'Исправлены код и упаковка'}
    report=preview(client,sheet)
    assert report['items'][0]['edited']
    assert apply(client,sheet,report,['CALC-1']).status_code==201
    with Session(app.state.engine) as db:
        assert db.get(SKU,identity).cost==Decimal('376')
        version=db.scalar(select(ProductCostVersion).where(ProductCostVersion.sku_id==identity))
        assert version.snapshot['source_payload']['raw']['code']=='TYPO-1'
        assert version.snapshot['source_payload']['manual_correction']['note']=='Исправлены код и упаковка'


def test_unchanged_localized_value_is_not_a_manual_correction_and_edit_requires_new_preview(client):
    sku(client);sheet=read(client,'Код SKU;Себестоимость\nCALC-1;281,5\n')
    report=preview(client,sheet)
    assert not report['items'][0]['edited']
    sheet['rows'][0]['cost']='300'
    assert apply(client,sheet,report,['CALC-1']).status_code==409
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(ProductCostVersion))==0


def test_concurrent_registered_cost_change_requires_a_fresh_preview(client):
    identity=sku(client);sheet=read(client,'Код SKU;Себестоимость\nCALC-1;376\n')
    report=preview(client,sheet)
    with Session(app.state.engine) as db:
        product=db.get(SKU,identity);product.cost=Decimal('400');product.version+=1;db.commit()
    assert apply(client,sheet,report,['CALC-1']).status_code==409
    with Session(app.state.engine) as db: assert db.get(SKU,identity).cost==Decimal('400')


def test_review_retry_stays_idempotent_after_catalog_rename(client):
    identity=sku(client);sheet=read(client,'Код SKU;Себестоимость\nCALC-1;376\n')
    body={'sheet':sheet['name'],'rows':sheet['rows'],'name':'Ручная правка','source_ref':'Звонок поставщику'}
    saved=client.post(ROOT+'/unit-costs/review',json=body).json()
    with Session(app.state.engine) as db:
        product=db.get(SKU,identity);product.name='Другое название';product.version+=1;db.commit()
    repeated=client.post(ROOT+'/unit-costs/review',json=body)
    assert repeated.status_code==201 and repeated.json()['id']==saved['id'] and repeated.json()['unchanged']


def financial_book():
    book = workbook()
    headers = {'Y':'Размещение товаров на витрине.', 'Z':'Хранение', 'AA':'Эквайринг; 2%', 'AB':'Доставка', 'AC':'Продвижение, 10%',
        'AD':'Итого комиссия вб', 'AF':'Логистика до фф', 'AG':'ФФ ВБ', 'AJ':'Вал прибыль', 'AR':'Цена Озон МП',
        'AT':'Размещение товаров на витрине; 40%', 'AU':'Эквайринг; 2%', 'AV':'Доставка', 'AW':'Последняя миля', 'AX':'Продвижение, 10%',
        'AY':'Итого комиссии Озон, руб.', 'BB':'ФФ Озон ФБО', 'BC':'ВП Итого', 'BR':'Коммерческие затраты, % от выручки'}
    values = {'Y':'514.5','Z':'16.8','AA':'29.4','AB':'102','AC':'73.5','AD':'662.7','AF':'6.8','AG':'45','AJ':'379.5',
        'AR':'1600','AT':'640','AU':'32','AV':'153','AW':'25','AX':'80','AY':'850','BB':'45','BC':'322.2','BR':{'v':None,'formula':'$BR$93'}}
    book['sheets'][0]['rows'][0]['cells'].extend(row(1,headers)['cells'])
    book['sheets'][0]['rows'][1]['cells'].extend(row(5,values)['cells'])
    return book


def test_ads_checks_subtract_once_and_missing_fulfillment_stays_unknown():
    book = financial_book(); checks = financial_checks(book,detect(book))
    ads = {r['provider']:r['reviewed'] for r in checks if r['kind']=='ads_omitted'}
    assert ads == {'wb':'306.00','ozon':'242.20'}
    assert any(r['kind']=='overhead_reference' for r in checks)
    for c in book['sheets'][0]['rows'][1]['cells']:
        if c['cell']=='AY5':c['v']='930'
        if c['cell']=='BC5':c['v']='242.2'
    assert not any(r['kind']=='ads_omitted' and r['provider']=='ozon' for r in financial_checks(book,detect(book)))
    book['sheets'][0]['rows'][1]['cells'] = [c for c in book['sheets'][0]['rows'][1]['cells'] if c['cell']!='BB5']
    checks = financial_checks(book,detect(book))
    assert any(r['kind']=='missing_fulfillment' and r['provider']=='ozon' for r in checks)


def test_bundle_difference_is_only_a_review_question():
    book = workbook(); book['sheets'][0]['rows'] += [
        row(6,{'B':'BAR-1','N':'Батончики кокос','T':'381'}),row(7,{'B':'BAR-2','N':'Батончики кранч','T':'411'}),
        row(8,{'B':'SET-1','N':'набор батончиков 1 кокоса+1 кранч','T':'798'})]
    check = next(c for c in financial_checks(book,detect(book)) if c['kind']=='bundle_components')
    assert check['reported']=='798.00' and check['reviewed']=='792.00'
    assert detect(book)[0]['rows'][-1]['cost']=='798'
