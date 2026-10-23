import type {CatalogOption} from '../../components/PagedCatalogPicker';
import type {User} from '../../lib/types';
import {defaultPackaging,defaultProductCard,packagingPayload,type CreativeKind,type PackagingForm,type Reference} from './packagingStudio';

export type DraftAttempt={request_id:string;payload:ReturnType<typeof packagingPayload>;engine:'api'|'codex'};
export type PackagingDraft={version:1;sku_id:string;saved_at:number;form:PackagingForm;references:Reference[];pending:DraftAttempt|null};
const prefixes={packaging:'foodautoteam:packaging-draft:v1:',cards:'foodautoteam:product-card-draft:v1:'};
const enums={mode:['create','refine'],packaging:['pouch','box','jar','bottle','label'],style:['minimal','natural','premium','bright'],deliverable:['mockup','artwork','product_card']};
const strings={instructions:1600,palette:120,material:80,preserve:240,front_text:300};
const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value);
const identifier=(value:unknown):value is string=>typeof value==='string'&&value.length>0&&value.length<=100&&!/[\s/\\?#]/.test(value);

export function packagingDraftKey(user:User,sku?:string,kind:CreativeKind='packaging'){
 return user.id&&user.tenant_id&&sku?prefixes[kind]+[user.tenant_id,user.id,sku].map(encodeURIComponent).join(':'):null;
}
export function hasPackagingWork(form:PackagingForm,references:Reference[]){
 return references.length>0||Object.entries(form.deliverable==='product_card'?defaultProductCard:defaultPackaging).some(([key,value])=>form[key as keyof PackagingForm]!==value);
}
function draftForm(value:unknown):PackagingForm|null{
 if(!object(value))return null;
 for(const [key,options] of Object.entries(enums))if(!options.includes(value[key] as string))return null;
 for(const [key,max] of Object.entries(strings))if(typeof value[key]!=='string'||value[key].length>max)return null;
 if(![1,2,3].includes(value.variants as number))return null;
 for(const key of ['width_mm','height_mm'])if(value[key]!==null&&(typeof value[key]!=='number'||!Number.isFinite(value[key])||Math.abs(value[key])>1e6))return null;
 if(value.deliverable==='product_card'&&(!['hero','features','lifestyle'].includes(value.card_kind as string)||typeof value.audience!=='string'||value.audience.length>160))return null;
 if(value.keep_brand_logo!==undefined&&typeof value.keep_brand_logo!=='boolean')return null;
 return {...Object.fromEntries(Object.keys(value.deliverable==='product_card'?defaultProductCard:defaultPackaging).map(key=>[key,value[key]===null?Number.NaN:value[key]])),...(value.keep_brand_logo?{keep_brand_logo:true}:{})} as PackagingForm;
}
export function parsePackagingDraft(raw:string,sku:string,kind:CreativeKind='packaging'):PackagingDraft|null{
 try{
  if(raw.length>30000)return null;
  const value:unknown=JSON.parse(raw);if(!object(value)||value.version!==1||value.sku_id!==sku||typeof value.saved_at!=='number'||!Number.isFinite(value.saved_at)||value.saved_at<=0||value.saved_at>Date.now()+60000)return null;
  const form=draftForm(value.form);if(!form||(form.deliverable==='product_card')!==(kind==='cards')||!Array.isArray(value.references)||value.references.length>3)return null;
  const references:Reference[]=[];
  for(const row of value.references){
   if(!object(row)||!identifier(row.id)||typeof row.name!=='string'||row.name.length>300)return null;
   if(typeof row.width!=='number'||typeof row.height!=='number'||!Number.isFinite(row.width)||!Number.isFinite(row.height)||row.width<1||row.height<1||row.width>20000||row.height>20000)return null;
   references.push({id:row.id,name:row.name,width:row.width,height:row.height,image_url:'/api/design/assets/'+encodeURIComponent(row.id)+'/image'});
  }
  if(new Set(references.map(row=>row.id)).size!==references.length)return null;
  let pending:DraftAttempt|null=null;
  if(value.pending!=null){
   const request=value.pending;
   if(!object(request)||!['api','codex'].includes(request.engine as string)||typeof request.request_id!=='string'||!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(request.request_id)||!object(request.payload))return null;
   const payload=request.payload,attemptForm=draftForm(payload);
   if(!attemptForm||payload.sku_id!==sku||!Number.isSafeInteger(payload.sku_version)||(payload.sku_version as number)<1||!Array.isArray(payload.source_asset_ids)||JSON.stringify(payload.source_asset_ids)!==JSON.stringify(references.map(row=>row.id)))return null;
   const normalized=packagingPayload({id:sku,version:payload.sku_version,status:'active'} as CatalogOption,attemptForm,references);
   if(JSON.stringify(packagingPayload({id:sku,version:payload.sku_version,status:'active'} as CatalogOption,form,references))!==JSON.stringify(normalized))return null;
   pending={request_id:request.request_id,engine:request.engine as DraftAttempt['engine'],payload:normalized};
  }else if(Date.now()-value.saved_at>7*24*60*60*1000)return null;
  return {version:1,sku_id:sku,saved_at:value.saved_at,form,references,pending};
 }catch{return null}
}
export async function readPackagingDraft(key:string,sku:string,kind:CreativeKind='packaging'){
 try{const raw=sessionStorage.getItem(key),draft=raw?parsePackagingDraft(raw,sku,kind):null;if(raw&&!draft)sessionStorage.removeItem(key);return {draft,available:true}}
 catch{return {draft:null,available:false}}
}
export function savePackagingDraft(key:string|null,sku:string|undefined,form:PackagingForm,references:Reference[],pending:DraftAttempt|null=null){
 if(!key||!sku)return true;
 try{
  if(!pending&&!hasPackagingWork(form,references)){sessionStorage.removeItem(key);return true}
  const draft:PackagingDraft={version:1,sku_id:sku,saved_at:Date.now(),form,references:references.map(row=>({...row,image_url:null})),pending};
  sessionStorage.setItem(key,JSON.stringify(draft));return true;
 }catch{return false}
}
export function generationInProgress(error:Error|null){return (error as {status?:number}|null)?.status===409&&/уже выполняется генерация/i.test(error?.message??'')}
