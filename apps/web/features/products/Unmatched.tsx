'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,EmptyState,ErrorState,Skeleton,Select} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import workspace from './ProductWorkspace.module.css';
import {useSession} from '../workspace/AppShell';
type Offer={id:string;provider:string;name:string;article:string;external_sku:string;version:number;suggestions:{id:string;name:string;code:string}[]};
const PROVIDER=(p:string)=>p==='wb'?'WB':p==='ym'?'Яндекс Маркет':'Ozon';
export function Unmatched(){
 const user=useSession(),[offset,setOffset]=useState(0),[editing,setEditing]=useState<Offer|null>(null);
 const columns:ColumnDef<Offer>[]=[
  {id:'provider',header:'Площадка',cell:({row:{original:o}})=><Badge tone={o.provider}>{PROVIDER(o.provider)}</Badge>},
  {id:'name',header:'Предложение',cell:({row:{original:o}})=><span className={workspace.name}><strong data-ui="record-title">{o.name||o.article||'Предложение без названия'}</strong><small className={workspace.sub}>Артикул: {o.article||'не указан'} · SKU площадки: {o.external_sku}</small></span>},
  {id:'hint',header:'Подсказка',cell:({row:{original:o}})=><span className={workspace.note}>{o.suggestions.length?'Похожих товаров: '+o.suggestions.length+'. Проверьте состав и число единиц.':'Точная связь не найдена. Найдите товар по названию или артикулу.'}</span>},
  ...(user.permissions.includes('catalog.write')?[{id:'link',header:()=><span className="fat-sr">Действие</span>,cell:({row:{original:o}})=><Button variant="secondary" size="small" onClick={()=>setEditing(o)}>Сопоставить</Button>} satisfies ColumnDef<Offer>]:[]),
 ];
 const query=useQuery({queryKey:['unmatched',offset],queryFn:({signal})=>api<{items:Offer[];has_more:boolean}>('/v2/products/unmatched?offset='+offset,'GET',undefined,{signal})});
 return <><EntityHeader title="Сопоставление с площадками" description="Сопоставьте предложения WB, Ozon и Яндекс Маркета с внутренним каталогом. Похожие названия — подсказка; связь сохраняется после вашего подтверждения."/>
  {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data.items.length?<>
   <p className={workspace.count}>{offset||query.data.has_more?`Страница ${Math.floor(offset/50)+1} · на странице: ${query.data.items.length}${query.data.has_more?' · есть ещё предложения':''}`:`Предложений без связи: ${query.data.items.length}`}</p>
   <DataTable data={query.data.items} columns={columns} label="Предложения без связи с каталогом" rowId={o=>o.id} sortable={false} stickyHeader={false} mobileCards rowProps={()=>({'data-ui':'record-card'})}/>
   {(offset>0||query.data.has_more)&&<div className="fat-pagination"><Button variant="secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-50))}>Назад</Button><Button variant="secondary" disabled={!query.data.has_more} onClick={()=>setOffset(offset+50)}>Далее</Button></div>}
  </>:<EmptyState title="Все предложения сопоставлены" description="Новые предложения попадут сюда после загрузки каталога, если система не найдёт точную связь." href="/settings/integrations" label="Проверить загрузки"/>}
  <GuardedDialog open={!!editing} title="Сопоставить предложение" onOpenChange={open=>{if(!open)setEditing(null)}}>{editing&&<LinkForm offer={editing} done={()=>{setEditing(null);void query.refetch()}}/>}</GuardedDialog>
 </>;
}
function LinkForm({offer,done}:{offer:Offer;done:()=>void}){
 const client=useQueryClient(),[sku,setSku]=useState<CatalogValue|null>(null),[valid,setValid]=useState(true),[factor,setFactor]=useState('1'),[packaging,setPackaging]=useState('single');
 const count=Number(factor),validCount=Number.isInteger(count)&&count>=1&&count<=10000;
 const mutation=useMutation({mutationFn:()=>api('/v2/products/unmatched/'+offer.id,'PATCH',{sku_id:sku?.id,version:offer.version,unit_factor:count,packaging}),onSuccess:()=>{for(const key of ['unmatched','products','day','product','product-tab','supply-recommendations'])void client.invalidateQueries({queryKey:[key]});done()}});
 return <GuardedForm draft={{sku,factor,packaging}} busy={mutation.isPending} error={mutation.error} reviewHref="/products/quality" onSubmit={e=>{e.preventDefault();if(sku&&valid&&validCount)return mutation.mutateAsync()}}>
  <p><Badge tone={offer.provider}>{PROVIDER(offer.provider)}</Badge> <strong>{offer.name||offer.article}</strong></p><p className="fat-muted">Артикул: {offer.article||'не указан'} · SKU: {offer.external_sku}</p>
  {offer.suggestions.length>0&&<details className="fat-disclosure"><summary>Похожие товары · {offer.suggestions.length}</summary><p className="fat-muted">Проверьте товар перед выбором. Совпадение названия не подтверждает упаковку.</p>{offer.suggestions.map(s=><p key={s.id}><Button type="button" variant="secondary" size="small" onClick={()=>setSku(s)}>{s.code} · {s.name}</Button></p>)}</details>}
  <ContextHelp help={{id:'product.mapping'}}/><CatalogField label="Внутренний товар" value={sku} onChange={setSku} onValidityChange={setValid}/>
  <HelpField help={{id:'product.unit-factor'}}>Единиц товара в предложении<input aria-label="Единиц товара в предложении" required type="number" min={1} max={10000} step={1} value={factor} onChange={e=>setFactor(e.target.value)}/><small className="fat-muted">Например, набор из 3 упаковок соответствует 3 единицам внутреннего товара.</small></HelpField>
  <Select help={{id:'product.packaging'}} label="Упаковка" value={packaging} onChange={e=>setPackaging(e.target.value)}><option value="single">Штука</option><option value="pack">Упаковка</option><option value="bundle">Комплект</option></Select>
  {mutation.error&&<ErrorState error={mutation.error}/>}
  <div className="fat-block-actions"><Button type="submit" disabled={!sku||!valid||!validCount||mutation.isPending}>Подтвердить связь</Button><Link className="fat-link" href="/products" target="_blank">Проверить каталог</Link></div>
 </GuardedForm>;
}

import {ContextHelp,HelpField} from '../../ui/ContextHelp';
