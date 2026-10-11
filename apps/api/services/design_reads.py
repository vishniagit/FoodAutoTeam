"""Bounded design metadata; no images, writes or invented revision histories."""
import json
import re
from urllib.parse import quote
from fastapi import HTTPException
from sqlalchemy import select,func,cast,String
from sqlalchemy.orm import load_only
from ..models import SKU
from ..workspace_models import BrandPreset,DesignAsset,DesignProject
MAX_BYTES=2*1024*1024
PROJECT_FIELDS=('id','tenant_id','created_at','updated_at','sku_id','preset_id','source_asset_id','result_asset_id','title','status','version')
ASSET_FIELDS=('id','tenant_id','created_at','sku_id','name','kind','width','height','sha256')
PRESET_FIELDS=('id','tenant_id','created_at','name','version','font')

def query(model,fields,user,extra=()):
    return select(model).options(load_only(*(getattr(model,key) for key in (*fields,*extra)),raiseload=True)).where(model.tenant_id==user['tenant_id'])

def owned(db,user,model,identity,fields,extra=()):
    row=db.scalar(query(model,fields,user,extra).where(model.id==identity))
    if row is None:raise HTTPException(404,'Объект дизайнера не найден')
    return row

def image_url(identity):
    if not isinstance(identity,str) or not 1<=len(identity)<=128 or any(ord(c)<32 or ord(c)==127 for c in identity):return None
    return '/api/design/assets/'+quote(identity,safe='')+'/image'

def skus(db,user,identities):
    return {row.id:row for row in db.execute(select(SKU.id,SKU.code,SKU.name,SKU.category,SKU.version,SKU.status).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_(identities)))} if identities else {}

def project_rows(db,user,rows):
    if not rows:return []
    products=skus(db,user,{r.sku_id for r in rows})
    presets={r.id:r for r in db.execute(select(BrandPreset.id,BrandPreset.name,BrandPreset.version).where(BrandPreset.tenant_id==user['tenant_id'],BrandPreset.id.in_({r.preset_id for r in rows})))}
    assets={r.id:r for r in db.execute(select(DesignAsset.id,DesignAsset.sku_id,DesignAsset.width,DesignAsset.height,DesignAsset.sha256).where(DesignAsset.tenant_id==user['tenant_id'],DesignAsset.id.in_({r.source_asset_id for r in rows}|{r.result_asset_id for r in rows})))}
    result=[]
    for row in rows:
        sku=products.get(row.sku_id);preset=presets.get(row.preset_id);source=assets.get(row.source_asset_id);render=assets.get(row.result_asset_id)
        source_ok=sku is not None and source is not None and source.sku_id==row.sku_id
        render_ok=sku is not None and render is not None and render.sku_id==row.sku_id
        item={key:getattr(row,key) for key in ('id','title','status','version','created_at','updated_at')}
        item.update(sku_id=row.sku_id if sku else None,sku_code=sku.code if sku else None,sku_name=sku.name if sku else None,category=sku.category if sku else None,sku_version=sku.version if sku else None,preset_id=preset.id if preset else None,preset_name=preset.name if preset else None,current_preset_version=preset.version if preset else None,source_asset_id=source.id if source_ok else None,source_sha256=source.sha256 if source_ok else None,result_asset_id=render.id if render_ok else None,result_sha256=render.sha256 if render_ok else None,width=render.width if render_ok else None,height=render.height if render_ok else None,image_url=image_url(render.id) if render_ok else None,parent_links_complete=sku is not None and preset is not None and source_ok and render_ok,published_external=False)
        result.append(item)
    return result

def asset_rows(db,user,rows,detail=False):
    products=skus(db,user,{r.sku_id for r in rows});result=[]
    for row in rows:
        sku=products.get(row.sku_id)
        item={key:getattr(row,key) for key in ('id','name','kind','width','height','sha256','created_at')}
        item.update(sku_id=row.sku_id if sku else None,sku_code=sku.code if sku else None,sku_name=sku.name if sku else None,category=sku.category if sku else None,sku_version=sku.version if sku else None,image_url=image_url(row.id),parent_links_complete=sku is not None)
        if detail:item.update(rights=row.rights,rights_basis='manual_unverified_usage_statement')
        result.append(item)
    return result

def preset_rows(rows,detail=False):
    return [{key:getattr(row,key) for key in ('id','name','font','version','created_at',*(('background','accent','text_color') if detail else ()))} for row in rows]

def bounded(value):
    try:size=len(json.dumps(value,ensure_ascii=False,default=str,allow_nan=False).encode('utf-8'))
    except (TypeError,ValueError,UnicodeError):raise HTTPException(422,'Содержимое проекта не подтверждено') from None
    if size>MAX_BYTES:raise HTTPException(422,'Карточка дизайнера превышает 2 МиБ; частичная выдача запрещена')
    return value

def project_detail(db,user,row):
    result=project_rows(db,user,[row])[0]
    size=db.scalar(select(func.length(cast(DesignProject.settings,String))).where(DesignProject.tenant_id==user['tenant_id'],DesignProject.id==row.id))
    if size is None or size>MAX_BYTES:raise HTTPException(422,'Настройки проекта превышают предел или отсутствуют; частичная выдача запрещена')
    settings=db.scalar(select(DesignProject.settings).where(DesignProject.tenant_id==user['tenant_id'],DesignProject.id==row.id));bounded(settings)
    if not isinstance(settings,dict) or set(settings)!={'composition','preset'} or not isinstance(settings['composition'],dict) or set(settings['composition'])!={'headline','caption','layout'} or not isinstance(settings['preset'],dict):raise HTTPException(422,'Структура сохранённых настроек проекта не подтверждена')
    composition=settings['composition'];preset=settings['preset']
    if not isinstance(composition['headline'],str) or not 1<=len(composition['headline'])<=120 or not isinstance(composition['caption'],str) or len(composition['caption'])>240 or composition['layout'] not in ('portrait','square'):raise HTTPException(422,'Сохранённая композиция не поддерживается')
    expected={'id','name','background','accent','text_color','font','version'}
    if set(preset)!=expected or type(preset['version']) is not int or preset['version']<1:raise HTTPException(422,'Сохранённый пресет не подтверждён')
    if not isinstance(preset['id'],str) or not 1<=len(preset['id'])<=128 or not isinstance(preset['name'],str) or not 2<=len(preset['name'])<=200 or preset['font'] not in ('Arial','Georgia') or any(not isinstance(preset[key],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',preset[key]) for key in ('background','accent','text_color')):raise HTTPException(422,'Сохранённые параметры пресета не поддерживаются')
    snapshot=preset if result['preset_id'] is not None and preset['id']==result['preset_id'] else None
    from ..design_revision_models import DesignProjectRevision
    captured=db.scalar(select(DesignProjectRevision.id).where(DesignProjectRevision.tenant_id==user['tenant_id'],DesignProjectRevision.project_id==row.id).limit(1)) is not None
    result.update(brief=row.brief,settings={'composition':composition,'preset':snapshot},saved_preset_version=preset['version'] if snapshot else None,preset_matches_current_version=snapshot is not None and preset['version']==result['current_preset_version'],settings_basis='saved_project_composition_and_preset_snapshot',history={'available':captured,'reason':'captured_cas_versions_only_legacy_not_reconstructed' if captured else 'no_captured_history','render_assets_saved_separately':True})
    return bounded(result)
