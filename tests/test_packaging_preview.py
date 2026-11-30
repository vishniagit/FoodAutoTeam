from decimal import Decimal
import xml.etree.ElementTree as ET
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from apps.api.domains.platform_v3 import router as platform_router
from apps.api.models import SKU,Base,Audit
from apps.api.food_models import FoodSpecification
from apps.api.domains.packaging_preview import router
from apps.api.domains.food_specs import SpecInput
from apps.api.security import actor,db_session
from apps.api.services.packaging_geometry import geometry,svg,ean13,pdf


def snapshot(**sku):
    return {'sku':{'id':'sku','name':'Гранола','brand':'Бренд','code':'GRANOLA','ean':'4006381333931','version':1,'status':'active',**sku},'food':{**SpecInput(version=0).model_dump(),'technical_complete':False,'missing_fields':['ingredients']}}


def drawing(data=None,**changes):
    values={'width':'90','depth':'60','height':'150','glue':'15','flap':'30','bleed':'3','safe':'4','sheet_width':'420','sheet_height':'297',**changes}
    return geometry(data or snapshot(),*values.values())


def test_decimal_dimensions_panel_sequence_and_barcode_quiet_space():
    result=drawing(width='90.25')
    assert result['width']==Decimal('321.50') and result['height']==216
    assert [panel['name'] for panel in result['panels']]==['front','side_right','back','side_left']
    assert [panel['width'] for panel in result['panels']]==[Decimal('90.25'),Decimal('60'),Decimal('90.25'),Decimal('60')]
    assert result['barcode']['width_mm']=='37.29'
    bars=[rect for rect in result['rects'] if rect['kind']=='ean_bar'];front=result['panels'][0]['safe']
    assert min(rect['x'] for rect in bars)-front['x']==Decimal('3.63')
    assert max(rect['x']+rect['width'] for rect in bars)<=front['x']+Decimal('34.98')
    assert all(rect['width']==Decimal('.33') for rect in bars)
    assert len(ean13('4006381333931'))==95
    assert ean13('4006381333931').startswith('101000110101001110101111')


@pytest.mark.parametrize('changes',[{'sheet_width':'300'},{'sheet_height':'210'},{'flap':'61'},{'safe':'46'},{'height':'40'},{'width':'40'}])
def test_unfit_geometry_or_text_rejects(changes):
    with pytest.raises(HTTPException) as error:drawing(**changes)
    assert error.value.status_code==422


@pytest.mark.parametrize('ean',['4006381333932','123','４００６３８１３３３９３１','<svg/>'])
def test_invalid_existing_ean_rejects(ean):
    with pytest.raises(HTTPException):drawing(snapshot(ean=ean))


def test_missing_ean_has_no_fake_bars_or_generated_code():
    result=drawing(snapshot(ean=None));assert result['barcode'] is None
    assert not any(rect['kind']=='ean_bar' for rect in result['rects'])
    assert any(text['text']=='EAN не задан в каталоге' for text in result['texts'])


def test_svg_escapes_source_and_uses_physical_dimensions_and_vector_bars():
    image=svg(drawing(snapshot(name='<script>alert(1)</script>')))
    root=ET.fromstring(image);assert root.attrib['width']=='321mm' and root.attrib['height']=='216mm'
    assert '<script>' not in image and '&lt;script&gt;' in image
    assert '<image' not in image and '<foreignObject' not in image
    assert 'stroke="none"' in image


def test_no_source_text_truncation_or_illegal_controls():
    data=snapshot();data['food']['ingredients']='Ж'*4000
    with pytest.raises(HTTPException):drawing(data)
    with pytest.raises(HTTPException):drawing(snapshot(name='BAD\x00'))


@pytest.fixture
def api_client(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'preview.db'),connect_args={'check_same_thread':False});Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='org',code='BOX',name='Гранола',category='food',brand='Бренд',ean='4006381333931',price=Decimal('100'),cost=Decimal('30'),stock=0,channels=[],status='active',version=1));db.commit()
    application=FastAPI();application.include_router(platform_router)
    user={'id':'person','tenant_id':'org','roles':['designer'],'demo':False}
    application.dependency_overrides[actor]=lambda:user
    def session():
        with Session(engine) as db:yield db
    application.dependency_overrides[db_session]=session
    with TestClient(application) as client:yield client,user,engine
    engine.dispose()


def body(**changes):return {'sku_id':'sku','sku_version':1,'food_version':0,**changes}


def test_preview_uses_sources_versions_and_never_approves_or_writes(api_client):
    client,user,engine=api_client
    first=client.post('/v3/packaging/preview',json=body());assert first.status_code==200,first.text
    result=first.json();assert result['source_versions']=={'sku':1,'food':0}
    assert result['status']=='internal_draft' and not result['factory_approved'] and not result['cmyk'] and not result['legal_validation'] and not result['gs1_assignment_verified']
    assert first.headers['cache-control']=='no-store'
    assert set(result['drawing'])=={'width','height','cuts','folds','rects','texts','panels'}
    assert len(result['drawing']['panels'])==4
    assert any(row['kind']=='ean_bar' for row in result['drawing']['rects'])
    assert any('Гранола' in row['text'] for row in result['drawing']['texts'])
    assert client.post('/v3/packaging/preview',json=body()).json()['svg_sha256']==result['svg_sha256']
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Audit))==0


@pytest.mark.parametrize('role,expected',[('designer',200),('head',200),('admin',200),('product_manager',200),('buyer',403),('finance',403),('viewer',403)])
def test_design_read_roles(api_client,role,expected):
    client,user,_=api_client;user['roles']=[role]
    assert client.post('/v3/packaging/preview',json=body()).status_code==expected


def test_tenant_and_source_versions(api_client):
    client,user,engine=api_client
    user['tenant_id']='other';assert client.post('/v3/packaging/preview',json=body()).status_code==404
    user['tenant_id']='org';assert client.post('/v3/packaging/preview',json=body(sku_version=2)).status_code==409
    assert client.post('/v3/packaging/preview',json=body(food_version=1)).status_code==409
    with Session(engine) as db:
        row=db.get(SKU,'sku');row.status='archived';db.commit()
    assert client.post('/v3/packaging/preview',json=body()).status_code==409


@pytest.mark.parametrize('changes',[{'sku_version':True},{'sku_version':'1'},{'width_mm':'NaN'},{'width_mm':'Infinity'},{'glue_mm':0},{'safe_mm':0},{'html':'<script>'},{'width_mm':'90.001'}])
def test_bounded_strict_input(api_client,changes):
    client,_,_=api_client;assert client.post('/v3/packaging/preview',json=body(**changes)).status_code==422


def test_pdf_real_vector_backend_embeds_font_and_preserves_physical_page(api_client):
    import re
    import base64
    import zlib
    client,_,_=api_client;response=client.post('/v3/packaging/preview/pdf',json=body())
    assert response.status_code==200,response.text
    data=response.content
    assert data.startswith(b'%PDF-') and response.headers['content-type']=='application/pdf'
    assert response.headers['x-packaging-status']=='internal-draft'
    assert response.headers['x-source-sku-version']=='1' and response.headers['x-source-food-version']=='0'
    assert b'/FontFile2' in data and b'/ToUnicode' in data and b'/Subtype /Image' not in data
    box=re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)\s+([0-9.]+)\s*\]',data)
    assert box
    assert float(box[1])==pytest.approx(321*72/25.4,abs=.001)
    assert float(box[2])==pytest.approx(216*72/25.4,abs=.001)
    streams=[]
    for match in re.finditer(rb'stream\r?\n(.*?)endstream',data,re.S):
        header=data[data.rfind(b'<<',0,match.start()):match.start()];stream=match[1].strip()
        if b'/ASCII85Decode' in header:stream=base64.a85decode(stream,adobe=True)
        if b'/FlateDecode' in header:stream=zlib.decompress(stream)
        streams.append(stream)
    assert any(b' re f' in stream or b' re f*' in stream for stream in streams)  # actual vector bar rectangles
    assert any(b'0413' in stream for stream in streams)  # embedded Cyrillic ToUnicode mapping
    assert client.post('/v3/packaging/preview/pdf',json=body()).content==data  # invariant PDF output


def test_pdf_rejects_missing_glyph_without_substituting_source():
    with pytest.raises(HTTPException) as error:pdf(drawing(snapshot(name='Гранола '+chr(0x1f9ea))))
    assert error.value.status_code==422
