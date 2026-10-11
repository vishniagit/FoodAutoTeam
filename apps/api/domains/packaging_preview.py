"""Stateless source-bound internal carton previews; never approves a label."""
import hashlib
from decimal import Decimal
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field
from ..security import require,db_session
from ..services.packaging import source
from ..services.packaging_geometry import geometry,svg

router=APIRouter(prefix='/packaging-preview',tags=['packaging'])
class PreviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    sku_id:str=Field(min_length=1,max_length=64)
    sku_version:int=Field(ge=1,strict=True)
    food_version:int=Field(ge=0,strict=True)
    width_mm:Decimal=Field(default=Decimal('90'),ge=40,le=300,max_digits=6,decimal_places=2)
    depth_mm:Decimal=Field(default=Decimal('60'),ge=30,le=200,max_digits=6,decimal_places=2)
    height_mm:Decimal=Field(default=Decimal('150'),ge=60,le=400,max_digits=6,decimal_places=2)
    glue_mm:Decimal=Field(default=Decimal('15'),ge=5,le=30,max_digits=4,decimal_places=2)
    flap_mm:Decimal=Field(default=Decimal('30'),ge=5,le=150,max_digits=5,decimal_places=2)
    bleed_mm:Decimal=Field(default=Decimal('3'),ge=0,le=10,max_digits=4,decimal_places=2)
    safe_mm:Decimal=Field(default=Decimal('4'),ge=2,le=20,max_digits=4,decimal_places=2)
    sheet_width_mm:Decimal=Field(default=Decimal('420'),ge=100,le=1000,max_digits=6,decimal_places=2)
    sheet_height_mm:Decimal=Field(default=Decimal('297'),ge=100,le=1000,max_digits=6,decimal_places=2)


def build(db,user,body):
    snapshot=source(db,user['tenant_id'],body.sku_id,lock=True)
    if snapshot['sku']['status']=='archived':raise HTTPException(409,'Товар в архиве')
    if snapshot['sku']['version']!=body.sku_version or snapshot['food']['version']!=body.food_version:raise HTTPException(409,'Товар или спецификация изменились. Обновите источники.')
    drawing=geometry(snapshot,*(getattr(body,key) for key in ('width_mm','depth_mm','height_mm','glue_mm','flap_mm','bleed_mm','safe_mm','sheet_width_mm','sheet_height_mm')))
    return snapshot,drawing


def metadata(snapshot,drawing):
    return {'status':'internal_draft','factory_approved':False,'legal_validation':False,'cmyk':False,'gs1_assignment_verified':False,'datamatrix_generated':False,'source_versions':{'sku':snapshot['sku']['version'],'food':snapshot['food']['version']},'technical_complete':snapshot['food']['technical_complete'],'missing_fields':snapshot['food']['missing_fields'],'dimensions_mm':{'width':str(drawing['width']),'height':str(drawing['height'])},'barcode':drawing['barcode'],'sheet_rotation':False,'bleed_mm':str(drawing['bleed']),'safe_mm':str(drawing['safe']),'legend':{'red':'линия реза прототипа','blue':'линия сгиба прототипа','gray':'безопасная зона'},'limitations':['Параметры внутреннего прототипа; допуски и раскрой проверяет производство.','EAN взят из каталога: присвоение GS1 и качество сканирования не проверены.','Внешняя производственная, юридическая и предпечатная проверка требуется отдельно.']}


@router.post('')
def preview(body:PreviewInput,response:Response,user=Depends(require('design.read')),db=Depends(db_session)):
    snapshot,drawing=build(db,user,body);image=svg(drawing)
    response.headers['Cache-Control']='no-store'
    return {**metadata(snapshot,drawing),'svg':image,'svg_sha256':hashlib.sha256(image.encode()).hexdigest(),'panels':drawing['panels'],'glue_tab':drawing['glue_tab'],'flaps':drawing['flaps'],'drawing':{key:drawing[key] for key in ('width','height','cuts','folds','rects','texts','panels')}}


@router.post('/pdf')
def preview_pdf(body:PreviewInput,user=Depends(require('design.read')),db=Depends(db_session)):
    snapshot,drawing=build(db,user,body)
    from ..services.packaging_geometry import pdf
    data=pdf(drawing)
    return Response(data,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="carton-internal-draft.pdf"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Packaging-Status':'internal-draft','X-Source-SKU-Version':str(snapshot['sku']['version']),'X-Source-Food-Version':str(snapshot['food']['version'])})
