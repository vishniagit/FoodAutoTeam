import {beforeEach,describe,expect,it} from 'vitest';
import {defaultPackaging,packagingPayload,type Reference} from '../features/packaging/packagingStudio';
import {hasPackagingWork,packagingDraftKey,parsePackagingDraft,readPackagingDraft,savePackagingDraft,type DraftAttempt} from '../features/packaging/packagingDraft';
import type {User} from '../lib/types';

const user={id:'designer-a',tenant_id:'tenant-a'} as User,sku={id:'sku-a',version:7,status:'active' as const,name:'Гранола',code:'SKU-A'};
const form={...defaultPackaging,instructions:'Новый дизайн упаковки'},reference:Reference={id:'ref-a',name:'Основа',width:1200,height:1500,image_url:'https://outside.invalid/tracking.png'};
const key=packagingDraftKey(user,sku.id)!;
beforeEach(()=>sessionStorage.clear());
describe('packaging local draft boundaries',()=>{
 it('isolates a browser draft by organization, user and product and requires an identified session',()=>{
  expect(packagingDraftKey({...user,tenant_id:'another'},sku.id)).not.toBe(key);expect(packagingDraftKey({...user,id:'another'},sku.id)).not.toBe(key);expect(packagingDraftKey(user,'sku-b')).not.toBe(key);
  expect(packagingDraftKey({roles:[],permissions:[],role_names:{},demo:true},sku.id)).toBeNull();expect(packagingDraftKey(user)).toBeNull();
 });
 it('restores incomplete numeric input and resolves reference images through this app',async()=>{
  expect(savePackagingDraft(key,sku.id,{...form,width_mm:NaN},[reference])).toBe(true);const {draft}=await readPackagingDraft(key,sku.id);
  expect(draft?.form.width_mm).toBeNaN();expect(draft?.references[0].image_url).toBe('/api/design/assets/ref-a/image');expect(draft?.form.instructions).toBe(form.instructions);
 });
 it('retains an immutable pending request while rejecting modified SKU, sources or hidden generation fields',()=>{
  const pending:DraftAttempt={request_id:'c3cd182e-ad07-4f48-9297-ad64588f7443',engine:'api',payload:packagingPayload(sku,form,[reference])};savePackagingDraft(key,sku.id,form,[reference],pending);const raw=sessionStorage.getItem(key)!;
  expect(parsePackagingDraft(raw,sku.id)?.pending).toEqual(pending);expect(parsePackagingDraft(raw,'sku-b')).toBeNull();
  const modified=JSON.parse(raw);modified.pending.payload.source_asset_ids=['another'];expect(parsePackagingDraft(JSON.stringify(modified),sku.id)).toBeNull();
  const extra=JSON.parse(raw);extra.pending.payload.custom_prompt='ignored injected field';expect(parsePackagingDraft(JSON.stringify(extra),sku.id)?.pending?.payload).not.toHaveProperty('custom_prompt');
  const swapped=JSON.parse(raw);swapped.form.palette='Другие цвета';expect(parsePackagingDraft(JSON.stringify(swapped),sku.id)).toBeNull();
 });
 it('expires old ordinary drafts, keeps pending recovery and removes damaged storage without blocking work',async()=>{
  savePackagingDraft(key,sku.id,form,[]);const value=JSON.parse(sessionStorage.getItem(key)!);value.saved_at=Date.now()-8*24*60*60*1000;expect(parsePackagingDraft(JSON.stringify(value),sku.id)).toBeNull();
  value.pending={request_id:'c3cd182e-ad07-4f48-9297-ad64588f7443',engine:'codex',payload:packagingPayload(sku,form,[])};expect(parsePackagingDraft(JSON.stringify(value),sku.id)?.pending?.engine).toBe('codex');
  sessionStorage.setItem(key,'broken json');expect(await readPackagingDraft(key,sku.id)).toEqual({draft:null,available:true});expect(sessionStorage.getItem(key)).toBeNull();
 });
 it('removes an empty assignment and treats settings or references as actual unfinished work',()=>{
  expect(hasPackagingWork(defaultPackaging,[])).toBe(false);expect(hasPackagingWork({...defaultPackaging,material:'Картон'},[])).toBe(true);expect(hasPackagingWork(defaultPackaging,[reference])).toBe(true);
  savePackagingDraft(key,sku.id,form,[]);savePackagingDraft(key,sku.id,defaultPackaging,[]);expect(sessionStorage.getItem(key)).toBeNull();
 });
});
