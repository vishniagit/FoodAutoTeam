'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,EmptyState,ErrorState,Skeleton,Select} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {useSession} from '../workspace/AppShell';
type Offer={id:string;provider:string;name:string;article:string;external_sku:string;version:number;suggestions:{id:string;name:string;code:string}[]};
export function Unmatched(){
 const user=useSession(),[offset,setOffset]=useState(0),[editing,setEditing]=useState<Offer|null>(null);
 const query=useQuery({queryKey:['unmatched',offset],queryFn:({signal})=>api<{items:Offer[];has_more:boolean}>('/v2/products/unmatched?offset='+offset,'GET',undefined,{signal})});
 return <><EntityHeader title="Сопоставление с площадками" description="Сопоставьте предложения WB, Ozon и Яндекс Маркета с внутренним каталогом. Похожие названия — подсказка; связь сохраняется после вашего подтверждения."/>
  {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data.items.length?<>
   <p className="fat-muted">На странице: {query.data.items.length}. Страница {Math.floor(offset/50)+1}{query.data.has_more?' · есть ещё предложения':''}.</p>
   <div className="fat-grid">{query.data.items.map(o=><section className="fat-panel" data-ui="record-card" key={o.id}><Badge tone={o.provider}>{o.provider==='wb'?'WB':o.provider==='ym'?'Яндекс Маркет':'Ozon'}</Badge><h2 data-ui="record-title">{o.name||o.article||'Предложение без названия'}</h2><p className="fat-muted">Артикул: {o.article||'не указан'} · SKU площадки: {o.external_sku}</p><p className="fat-muted">{o.suggestions.length?'Похожих товаров: '+o.suggestions.length+'. Проверьте состав и число единиц.':'Точная связь не найдена. Найдите товар по названию или артикулу.'}</p>{user.permissions.includes('catalog.write')&&<Button variant="secondary" onClick={()=>setEditing(o)}>Сопоставить</Button>}</section>)}</div>
   <div className="fat-pagination"><Button variant="secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-50))}>Назад</Button><Button variant="secondary" disabled={!query.data.has_more} onClick={()=>setOffset(offset+50)}>Далее</Button></div>
  </>:<EmptyState title="Все предложения сопоставлены" description="Новые предложения попадут сюда после загрузки каталога, если система не найдёт точную связь." href="/settings/integrations" label="Проверить загрузки"/>}
  <GuardedDialog open={!!editing} title="Сопоставить предложение" onOpenChange={open=>{if(!open)setEditing(null)}}>{editing&&<LinkForm offer={editing} done={()=>{setEditing(null);void query.refetch()}}/>}</GuardedDialog>
 </>;
}
function LinkForm({offer,done}:{offer:Offer;done:()=>void}){
 const client=useQueryClient(),[sku,setSku]=useState<CatalogValue|null>(null),[valid,setValid]=useState(true),[factor,setFactor]=useState('1'),[packaging,setPackaging]=useState('single');
 const count=Number(factor),validCount=Number.isInteger(count)&&count>=1&&count<=10000;
 const mutation=useMutation({mutationFn:()=>api('/v2/products/unmatched/'+offer.id,'PATCH',{sku_id:sku?.id,version:offer.version,unit_factor:count,packaging}),onSuccess:()=>{for(const key of ['unmatched','products','day','product','product-tab','supply-recommendations'])void client.invalidateQueries({queryKey:[key]});done()}});
 return <GuardedForm draft={{sku,factor,packaging}} busy={mutation.isPending} error={mutation.error} reviewHref="/products/quality" onSubmit={e=>{e.preventDefault();if(sku&&valid&&validCount)return mutation.mutateAsync()}}>
  <p><Badge tone={offer.provider}>{offer.provider==='wb'?'WB':offer.provider==='ym'?'Яндекс Маркет':'Ozon'}</Badge> <strong>{offer.name||offer.article}</strong></p><p className="fat-muted">Артикул: {offer.article||'не указан'} · SKU: {offer.external_sku}</p>
  {offer.suggestions.length>0&&<details className="fat-disclosure"><summary>Похожие товары · {offer.suggestions.length}</summary><p className="fat-muted">Проверьте товар перед выбором. Совпадение названия не подтверждает упаковку.</p>{offer.suggestions.map(s=><p key={s.id}><Button type="button" variant="secondary" size="small" onClick={()=>setSku(s)}>{s.code} · {s.name}</Button></p>)}</details>}
  <ContextHelp help={{id:'product.mapping'}}/><CatalogField label="Внутренний товар" value={sku} onChange={setSku} onValidityChange={setValid}/>
  <HelpField help={{id:'product.unit-factor'}}>Единиц товара в предложении<input aria-label="Единиц товара в предложении" required type="number" min={1} max={10000} step={1} value={factor} onChange={e=>setFactor(e.target.value)}/><small className="fat-muted">Например, набор из 3 упаковок соответствует 3 единицам внутреннего товара.</small></HelpField>
  <Select help={{id:'product.packaging'}} label="Упаковка" value={packaging} onChange={e=>setPackaging(e.target.value)}><option value="single">Штука</option><option value="pack">Упаковка</option><option value="bundle">Комплект</option></Select>
  {mutation.error&&<ErrorState error={mutation.error}/>}
  <div className="fat-block-actions"><Button type="submit" disabled={!sku||!valid||!validCount||mutation.isPending}>Подтвердить связь</Button><Link className="fat-link" href="/products" target="_blank">Проверить каталог</Link></div>
 </GuardedForm>;
}

import {ContextHelp,HelpField} from '../../ui/ContextHelp';
