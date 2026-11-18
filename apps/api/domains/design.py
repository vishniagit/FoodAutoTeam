from ..security import effective_roles
import base64
import binascii
import hashlib
import struct
import zlib
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select,update
from sqlalchemy.orm import defer
from ..models import SKU
from ..workspace_models import DesignAsset, DesignProject, BrandPreset
from ..security import db_session, require
from ..services.operations import owned, claim, exception_task, resolve_task
from ..services.audit import log
from ..services.approval_gates import consume_gate
from ..services.design_revisions import capture_observed_current,capture_transition

router=APIRouter(prefix='/design',tags=['design'])


def png_info(data, *, max_bytes=8*1024*1024):
    if len(data)>max_bytes or data[:8]!=b'\x89PNG\r\n\x1a\n': raise HTTPException(422,f'Нужен PNG до {max_bytes//1024//1024} МБ')
    pos=8; pixels=[]; width=height=bpp=None; ended=False
    try:
        while pos<len(data):
            size=struct.unpack('>I',data[pos:pos+4])[0]; kind=data[pos+4:pos+8]
            value=data[pos+8:pos+8+size]; crc=struct.unpack('>I',data[pos+8+size:pos+12+size])[0]
            if len(value)!=size or zlib.crc32(kind+value)&0xffffffff!=crc: raise ValueError()
            if pos==8 and kind!=b'IHDR': raise ValueError()
            if kind==b'IHDR':
                if width is not None or size!=13: raise ValueError()
                width,height,depth,color,compression,filtering,interlace=struct.unpack('>IIBBBBB',value)
                if not 32<=width<=4096 or not 32<=height<=4096 or width*height>4000000 or depth!=8 or color not in (2,6) or compression or filtering or interlace: raise ValueError()
                bpp=3 if color==2 else 4
            elif kind==b'IDAT': pixels.append(value)
            elif kind==b'IEND':
                if size: raise ValueError()
                ended=True;pos+=12;break
            elif kind==b'acTL': raise ValueError()
            pos+=size+12
        if not ended or pos!=len(data) or not pixels or not width: raise ValueError()
        expected=height*(width*bpp+1); decoder=zlib.decompressobj()
        raw=decoder.decompress(b''.join(pixels),expected+1)
        if len(raw)!=expected or not decoder.eof or decoder.unused_data or any(raw[i]>4 for i in range(0,expected,width*bpp+1)): raise ValueError()
        return width,height
    except (ValueError,struct.error,zlib.error): raise HTTPException(422,'Некорректный PNG; загрузите изображение через редактор')


def decode_png(value):
    if not value.startswith('data:image/png;base64,'): raise HTTPException(422,'Ожидается PNG')
    try: data=base64.b64decode(value.split(',',1)[1],validate=True)
    except (binascii.Error, ValueError): raise HTTPException(422,'Некорректные данные изображения')
    width,height=png_info(data)
    return data,width,height


class PresetInput(BaseModel):
    name: str=Field(min_length=2,max_length=200)
    background: str=Field(default='#F3F1E9',pattern=r'^#[0-9a-fA-F]{6}$')
    accent: str=Field(default='#25644B',pattern=r'^#[0-9a-fA-F]{6}$')
    text_color: str=Field(default='#20392C',pattern=r'^#[0-9a-fA-F]{6}$')
    font: Literal['Arial','Georgia']='Arial'


@router.get('/presets')
def presets(user=Depends(require('design.read')),db=Depends(db_session)):
    return [{k:getattr(p,k) for k in ('id','name','background','accent','text_color','font','version')} for p in db.scalars(select(BrandPreset).where(BrandPreset.tenant_id==user['tenant_id']).order_by(BrandPreset.name))]


@router.post('/presets',status_code=201)
def preset_create(body: PresetInput,user=Depends(require('design.write')),db=Depends(db_session)):
    p=BrandPreset(tenant_id=user['tenant_id'],**body.model_dump());db.add(p);db.flush()
    log(db,user,'design.preset_created',{'id':p.id});db.commit()
    return {'id':p.id,'version':p.version}


class AssetInput(BaseModel):
    sku_id: str
    name: str=Field(min_length=2,max_length=200)
    rights: str=Field(min_length=3,max_length=2000)
    png: str=Field(max_length=11200000)


def make_asset(db,user,body,kind='source'):
    data,width,height=decode_png(body.png)
    a=DesignAsset(tenant_id=user['tenant_id'],sku_id=body.sku_id,name=body.name,rights=body.rights,kind=kind,data=data,width=width,height=height,sha256=hashlib.sha256(data).hexdigest(),creator=user['id'])
    db.add(a);db.flush();return a


@router.post('/assets',status_code=201)
def asset_create(body: AssetInput,user=Depends(require('design.write')),db=Depends(db_session)):
    owned(db,SKU,body.sku_id,user['tenant_id']);a=make_asset(db,user,body)
    log(db,user,'design.asset_created',{'id':a.id,'sku_id':a.sku_id,'sha256':a.sha256});db.commit()
    return {'id':a.id,'width':a.width,'height':a.height}


@router.get('/assets')
def assets(sku_id: str|None=None,user=Depends(require('design.read')),db=Depends(db_session)):
    query=select(DesignAsset).options(defer(DesignAsset.data)).where(DesignAsset.tenant_id==user['tenant_id'])
    if sku_id: query=query.where(DesignAsset.sku_id==sku_id)
    return [{k:getattr(a,k) for k in ('id','sku_id','name','kind','rights','width','height','sha256','creator','created_at')} for a in db.scalars(query.order_by(DesignAsset.created_at.desc()))]


@router.get('/assets/{asset_id}/image')
def asset_image(asset_id: str,user=Depends(require('design.read')),db=Depends(db_session)):
    a=owned(db,DesignAsset,asset_id,user['tenant_id'])
    return Response(a.data,media_type='image/png',headers={'Content-Disposition':f'inline; filename="{a.id}.png"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


class Composition(BaseModel):
    headline: str=Field(min_length=1,max_length=120)
    caption: str=Field(default='',max_length=240)
    layout: Literal['portrait','square']='portrait'


class ProjectInput(BaseModel):
    sku_id: str
    preset_id: str
    preset_version: int=Field(ge=1)
    source_asset_id: str
    title: str=Field(min_length=3,max_length=200)
    brief: str=Field(default='',max_length=4000)
    composition: Composition
    png: str=Field(max_length=11200000)


def project_values(db,user,body):
    owned(db,SKU,body.sku_id,user['tenant_id'])
    p=owned(db,BrandPreset,body.preset_id,user['tenant_id'])
    if p.version!=body.preset_version: raise HTTPException(409,'Пресет изменился; пересоберите макет')
    a=owned(db,DesignAsset,body.source_asset_id,user['tenant_id'])
    if a.sku_id!=body.sku_id: raise HTTPException(422,'Исходное фото относится к другому товару')
    combined=body.title+' '+body.composition.headline+' '+body.composition.caption
    if any(s in combined.casefold() for s in ('лечит','излечивает','гарантирует похудение')): raise HTTPException(422,'Удалите запрещённые обещания')
    result=make_asset(db,user,AssetInput(sku_id=body.sku_id,name=body.title[:175]+' · версия '+str(getattr(body,'version',0)+1),rights='Композиция; права исходника: '+a.rights[:1900],png=body.png),'render')
    expected=(1200,1500) if body.composition.layout=='portrait' else (1200,1200)
    if (result.width,result.height)!=expected: raise HTTPException(422,'Размер PNG не соответствует выбранному шаблону')
    return {'sku_id':body.sku_id,'preset_id':p.id,'source_asset_id':a.id,'result_asset_id':result.id,'title':body.title,'brief':body.brief,'settings':{'composition':body.composition.model_dump(),'preset':{k:getattr(p,k) for k in ('id','name','background','accent','text_color','font','version')}}}


@router.post('/projects',status_code=201)
def project_create(body: ProjectInput,user=Depends(require('design.write')),db=Depends(db_session)):
    serialize_design_write(db,user)
    row=DesignProject(tenant_id=user['tenant_id'],**project_values(db,user,body));db.add(row);db.flush()
    capture_transition(db,row,user,'created')
    log(db,user,'design.project_created',{'id':row.id,'result_asset_id':row.result_asset_id});db.commit()
    return {'id':row.id,'version':row.version}


class ProjectEdit(ProjectInput):
    version: int=Field(ge=1)


@router.put('/projects/{project_id}')
def project_edit(project_id: str,body: ProjectEdit,user=Depends(require('design.write')),db=Depends(db_session)):
    serialize_design_write(db,user)
    row=owned(db,DesignProject,project_id,user['tenant_id'])
    if 'editor' in (row.settings or {}): raise HTTPException(409,'Этот проект редактируется в новом редакторе платформы')
    if row.sku_id!=body.sku_id: raise HTTPException(422,'Создайте отдельный проект для другого SKU')
    lock_observed_sources(db,row)
    capture_observed_current(db,row)
    claim(db,row,body.version)
    for key,value in project_values(db,user,body).items(): setattr(row,key,value)
    row.status='draft';row.approved_by=None
    resolve_task(db,user['tenant_id'],'design_review',row.id)
    capture_transition(db,row,user,'edited')
    log(db,user,'design.project_updated',{'id':row.id,'version':row.version,'result_asset_id':row.result_asset_id});db.commit()
    return {'version':row.version,'status':row.status}


@router.get('/projects')
def projects(user=Depends(require('design.read')),db=Depends(db_session)):
    return [{k:getattr(r,k) for k in ('id','sku_id','preset_id','source_asset_id','result_asset_id','title','brief','settings','status','approved_by','version','updated_at')} for r in db.scalars(select(DesignProject).where(DesignProject.tenant_id==user['tenant_id']).order_by(DesignProject.updated_at.desc()))]


class Decision(BaseModel):
    version: int=Field(ge=1)
    action: Literal['submit','approve','reject']
    comment: str=Field(default='',max_length=2000)


@router.patch('/projects/{project_id}')
def decision(project_id: str,body: Decision,user=Depends(require('design.write')),db=Depends(db_session)):
    serialize_design_write(db,user)
    row=owned(db,DesignProject,project_id,user['tenant_id'])
    if body.action!='submit' and not effective_roles(user)&{'product_manager','head','admin'}: raise HTTPException(403,'Макет утверждает продакт-менеджер')
    if body.action=='submit' and row.status not in ('draft','rejected'): raise HTTPException(422,'Макет уже отправлен')
    if body.action!='submit' and row.status!='review': raise HTTPException(422,'Макет не на согласовании')
    if body.action=='reject' and not body.comment.strip(): raise HTTPException(422,'Укажите причину возврата')
    lock_observed_sources(db,row)
    capture_observed_current(db,row)
    execution=consume_gate(db,user,'design_project',row,'approve') if body.action=='approve' else None
    claim(db,row,body.version);row.status={'submit':'review','approve':'approved','reject':'rejected'}[body.action]
    row.approved_by=user['id'] if body.action=='approve' else None
    if body.action=='submit': exception_task(db,user['tenant_id'],'design_review',row.id,'Согласовать изображение: '+row.title,'product_manager')
    else: resolve_task(db,user['tenant_id'],'design_review',row.id)
    capture_transition(db,row,user,{'submit':'submitted','approve':'approved','reject':'rejected'}[body.action],body.comment,execution)
    log(db,user,'design.decision',{'id':row.id,'status':row.status,'comment':body.comment,'version':row.version});db.commit()
    return {'status':row.status,'version':row.version,'published':False}


def serialize_design_write(db,user):
    # SQLite acquires its writer lease before any source/approval reads.
    if db.get_bind().dialect.name=='sqlite':
        db.execute(update(DesignProject).where(DesignProject.tenant_id==user['tenant_id'],DesignProject.id=='',False).values(version=DesignProject.version))


def lock_observed_sources(db,row):
    # Same project -> SKU -> preset order as edit; immutable assets need no lock.
    # Missing legacy parents remain unknown instead of blocking a valid workflow.
    db.scalar(select(SKU.id).where(SKU.id==row.sku_id,SKU.tenant_id==row.tenant_id).with_for_update())
    db.scalar(select(BrandPreset.id).where(BrandPreset.id==row.preset_id,BrandPreset.tenant_id==row.tenant_id).with_for_update())
