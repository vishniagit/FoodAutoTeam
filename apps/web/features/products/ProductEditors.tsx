'use client';
import {useState} from 'react';
import {useIsFetching,useMutation,useQueryClient,type QueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,ErrorState,Select} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {useSession} from '../workspace/AppShell';
import type {Product} from './types';
import {HelpHeading,HelpField} from '../../ui/ContextHelp';
function refresh(client:QueryClient,id:string){for(const key of [['product',id],['product-tab',id],['products'],['products-attention'],['products-fill'],['readiness'],['supply-recommendations']])void client.invalidateQueries({queryKey:key})}
export function EditProduct({product}:{product:Product}){
 const user=useSession(),[record,setRecord]=useState<Product|null>(null),fetching=useIsFetching({queryKey:['product',product.id]});
 if(!user.permissions.includes('catalog.write'))return null;
 return <>{product.status!=='archived'&&<Button variant="secondary" disabled={fetching>0} onClick={()=>{if(!fetching)setRecord(product)}}>Редактировать данные</Button>}<GuardedDialog open={!!record} onOpenChange={open=>{if(!open)setRecord(null)}} title="Данные товара">{record&&<ProductForm product={record} locked={product.status==='archived'} close={()=>setRecord(null)}/>}</GuardedDialog></>;
}
function ProductForm({product,close,locked}:{product:Product;close:()=>void;locked:boolean}){
 const [v,setV]=useState({name:product.name,brand:product.brand,category:product.category,ean:product.ean??''}),client=useQueryClient();
 const save=useMutation({mutationFn:()=>api('/v2/products/'+product.id+'/data','PATCH',{version:product.version,...v,is_bundle:product.is_bundle??false,ean:v.ean.trim()||null}),onSuccess:()=>{refresh(client,product.id);close()}});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={'/products/'+product.id+'/data'} onSubmit={e=>{e.preventDefault();if(!locked)return save.mutateAsync()}}>
  <p className="fat-muted">{product.code} · редактируется версия {product.version}</p>{locked&&<p role="status">Товар переведён в архив. Черновик сохранён в этом окне; запись недоступна.</p>}
  <label>Название<input value={v.name} minLength={3} maxLength={200} required onChange={e=>setV({...v,name:e.target.value})}/></label>
  <label>Категория<input value={v.category} minLength={2} maxLength={100} required onChange={e=>setV({...v,category:e.target.value})}/></label>
  <label>Бренд<input value={v.brand} maxLength={120} onChange={e=>setV({...v,brand:e.target.value})}/></label>
  <HelpField help={{id:'product.ean'}}>Штрихкод EAN-13<input value={v.ean} inputMode="numeric" maxLength={13} pattern="[0-9]{13}" title="13 цифр" onChange={e=>setV({...v,ean:e.target.value})}/></HelpField>
  <p className="fat-muted">Тип: {product.is_bundle?'комплект из нескольких товаров':'один товар'}. Компоненты меняются в блоке «Состав комплекта».</p>
  {save.error&&<ErrorState error={save.error}/>}<Button disabled={save.isPending||locked} type="submit">Сохранить</Button>
 </GuardedForm>;
}
type Offer=NonNullable<Product['offers']>[number];
export function OfferPackaging({offer,sku}:{offer:Offer;sku:string}){
 const user=useSession(),[record,setRecord]=useState<Offer|null>(null);
 if(!user.permissions.includes('catalog.write'))return null;
 return <><Button type="button" variant="secondary" size="small" onClick={()=>setRecord(offer)}>Подтвердить упаковку</Button><GuardedDialog open={!!record} onOpenChange={open=>{if(!open)setRecord(null)}} title="Упаковка предложения">{record&&<PackagingForm offer={record} sku={sku} done={()=>setRecord(null)}/>}</GuardedDialog></>;
}
function PackagingForm({offer,sku,done}:{offer:Offer;sku:string;done:()=>void}){
 const client=useQueryClient(),[factor,setFactor]=useState(String(offer.unit_factor??1)),[packaging,setPackaging]=useState(offer.packaging??'single');
 const count=Number(factor),valid=Number.isInteger(count)&&count>=1&&count<=10000;
 const save=useMutation({mutationFn:()=>api('/v2/products/unmatched/'+offer.id,'PATCH',{sku_id:sku,version:offer.version,unit_factor:count,packaging}),onSuccess:()=>{refresh(client,sku);for(const key of ['sales','finance','warehouse-stock'])void client.invalidateQueries({queryKey:[key]});done()}});
 return <GuardedForm draft={{factor,packaging}} busy={save.isPending} error={save.error} reviewHref={'/products/'+sku+'/channels'} onSubmit={e=>{e.preventDefault();if(valid)return save.mutateAsync()}}>
  <p className="fat-muted">{offer.article||offer.external_sku} · версия связи {offer.version}</p>
  <HelpField help={{id:'product.unit-factor'}}>Единиц товара в предложении<input required type="number" min={1} max={10000} step={1} value={factor} onChange={e=>setFactor(e.target.value)}/></HelpField>
  <Select help={{id:'product.packaging'}} label="Тип упаковки" value={packaging} onChange={e=>setPackaging(e.target.value)}><option value="single">Штука</option><option value="pack">Упаковка</option><option value="bundle">Комплект</option></Select>
  <p className="fat-muted">Количество относится к одной карточке площадки. Для набора из трёх упаковок укажите 3.</p>
  {save.error&&<ErrorState error={save.error}/>}<Button disabled={save.isPending||!valid} type="submit">Подтвердить</Button>
 </GuardedForm>;
}
type Component={component_id:string;name:string;quantity:number};
export function BundleEditor({product,components}:{product:Product;components:Component[]}){
 const user=useSession(),[record,setRecord]=useState<{product:Product;components:Component[]}|null>(null);
 const fetching=useIsFetching({queryKey:['product',product.id]})+useIsFetching({queryKey:['product-tab',product.id]});
 const writable=user.permissions.includes('catalog.write')&&product.status!=='archived';
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-editors.4e935f6e'}}>Состав комплекта <Badge>{components.length}</Badge></HelpHeading>
  {components.length?<ul className="fat-list">{components.map(r=><li key={r.component_id}><strong>{r.name}</strong><span>{r.quantity} шт.</span></li>)}</ul>:<p className="fat-muted">Компоненты не заданы. Добавьте их, если этот товар продаётся как комплект.</p>}
  {writable&&<Button variant="secondary" disabled={fetching>0} onClick={()=>setRecord({product,components})}>{components.length?'Изменить состав':'Настроить комплект'}</Button>}
  <GuardedDialog open={!!record} onOpenChange={open=>{if(!open)setRecord(null)}} title="Состав комплекта">{record&&<BundleForm product={record.product} components={record.components} done={()=>setRecord(null)}/>}</GuardedDialog>
 </section>;
}
function BundleForm({product,components,done}:{product:Product;components:Component[];done:()=>void}){
 const client=useQueryClient(),[rows,setRows]=useState(components.map(r=>({...r,quantity:String(r.quantity)}))),[selected,setSelected]=useState<CatalogValue|null>(null),[selectionValid,setSelectionValid]=useState(true);
 const valid=rows.every(r=>Number.isInteger(Number(r.quantity))&&Number(r.quantity)>=1&&Number(r.quantity)<=10000);
 const save=useMutation({mutationFn:()=>api('/v2/products/'+product.id+'/bundle','PUT',{version:product.version,components:rows.map(r=>({component_id:r.component_id,quantity:Number(r.quantity)}))}),onSuccess:()=>{refresh(client,product.id);done()}});
 return <GuardedForm draft={{rows,selected}} busy={save.isPending} error={save.error} reviewHref={'/products/'+product.id+'/data'} onSubmit={e=>{e.preventDefault();if(valid)return save.mutateAsync()}}>
  <p className="fat-muted">{product.code} · редактируется версия {product.version}. Повторный товар и сам комплект добавлять нельзя.</p>
  <ul className="fat-list">{rows.map((r,i)=><li key={r.component_id}><strong>{r.name}</strong><div className="fat-row"><HelpField help={{id:'product.component-quantity',context:{value:r.quantity,unit:'number'}}}>Количество: {r.name}<input required type="number" min={1} max={10000} step={1} value={r.quantity} onChange={e=>setRows(old=>old.map((row,index)=>index===i?{...row,quantity:e.target.value}:row))}/></HelpField><Button type="button" variant="secondary" onClick={()=>setRows(old=>old.filter(row=>row.component_id!==r.component_id))}>Удалить</Button></div></li>)}</ul>
  <CatalogField label="Добавить товар в комплект" value={selected} onChange={setSelected} onValidityChange={setSelectionValid} exclude={[product.id,...rows.map(r=>r.component_id)]}/>
  <Button type="button" variant="secondary" disabled={!selected||!selectionValid} onClick={()=>{if(selected&&selectionValid){setRows(old=>[...old,{component_id:selected.id,name:selected.name,quantity:'1'}]);setSelected(null)}}}>Добавить</Button>
  {!rows.length&&<p className="fat-muted">Пустой состав сохранит товар без компонентов комплекта.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button disabled={save.isPending||!valid} type="submit">Сохранить состав</Button>
 </GuardedForm>;
}
