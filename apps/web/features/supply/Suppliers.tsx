'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {SearchInput} from '../../ui/SearchInput';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from './Suppliers.module.css';
import {ManufacturerProfile} from '../discovery/ManufacturerProfile';
import {useConfirm} from '../../ui/Confirm';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Quote={id:string;sku_id:string;sku_name:string;sku_code:string;quantity:number;unit_price:string;currency:string;unit_rub:string|null;total_rub:string;rate_date:string;source:string};
type Supplier={id:string;name:string;country:string;language:string;lead_days:number;moq:number;pack_size:number;status:string;status_label:string;version:number;next:string;
 moves:{status:string;label:string}[];quality:string|null;received:number;quotes:Quote[];samples:{open:number;accepted:number;rejected:number};orders:{open:number;sum:string;all:number};contract:string|null};
type Data={items:Supplier[];statuses:{key:string;label:string;count:number}[];products:{id:string;name:string;code:string}[];can:{write:boolean;samples:boolean}};
const quoteColumns:ColumnDef<Quote>[]=[
 {id:'sku',header:'Товар',meta:{help:{id:'supply-suppliers.638867d5'}},cell:({row:{original:q}})=><>{q.sku_name}<small>{q.sku_code}</small></>},
 {id:'quantity',header:'Партия',meta:{help:{id:'supply-suppliers.f52b7237'}},cell:({row:{original:q}})=><>{q.quantity} шт.</>},
 {id:'price',header:'Цена',meta:{help:{id:'supply-suppliers.367e2792'}},cell:({row:{original:q}})=><>{q.unit_price} {q.currency}</>},
 {id:'unit',header:'Полная за ед.',meta:{help:{id:'supply-suppliers.78638dc5'}},cell:({row:{original:q}})=><><b>{q.unit_rub} ₽</b><small>всего {q.total_rub} ₽</small></>},
 {id:'source',header:'Источник',meta:{help:{id:'supply-suppliers.8290a3db'}},cell:({row:{original:q}})=><>{q.source}<small>курс на {new Date(q.rate_date).toLocaleDateString('ru-RU')}</small></>},
];
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={active:'success',blocked:'error',contract:'warning',evaluation:'warning'};
const decimal=(x:string)=>x.replace(/\s/g,'').replace(',','.');
const rub=(x:number)=>x.toLocaleString('ru-RU',{maximumFractionDigits:2})+' ₽';
/** Full cost of one unit in rubles: price at the rate plus delivery, duties, taxes and certification spread over the batch. */
export function unitCost(v:{quantity:string;unit_price:string;exchange_rate:string;shipping:string;duties:string;tax:string;certification:string}){
 const n=(x:string)=>Number(decimal(x||'0'));const q=n(v.quantity);if(!(q>0)||!(n(v.unit_price)>0)||!(n(v.exchange_rate)>0))return null;
 const total=n(v.unit_price)*q*n(v.exchange_rate)+n(v.shipping)+n(v.duties)+n(v.tax)+n(v.certification);return Number.isFinite(total)?Math.round(total/q*100)/100:null;}
/** Suppliers from first contact to regular work: stage, terms, quotes, samples, orders. */
export function Suppliers({focus}:{focus?:string}={}){
 const confirm=useConfirm();const client=useQueryClient();const [status,setStatus]=useState('');const [q,setQ]=useState('');const [create,setCreate]=useState(false);const [terms,setTerms]=useState<Supplier|null>(null);const [quote,setQuote]=useState<Supplier|null>(null);
 const query=useQuery({queryKey:['suppliers'],queryFn:()=>api<Data>('/v2/supply/suppliers')});
 const refresh=()=>void client.invalidateQueries({queryKey:['suppliers']});
 const act=useMutation({mutationFn:(run:()=>Promise<unknown>)=>run(),onSettled:refresh});
 const header=<EntityHeader title="Поставщики" description="От первого контакта до постоянной работы: стадия, условия, предложения, образцы и заказы" action={query.data?.can.write&&!focus?<Button onClick={()=>setCreate(true)}>Новый поставщик</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,words=q.trim().toLowerCase().split(/\s+/).filter(Boolean),shown=d.items.filter(i=>focus?i.id===focus:(!status||i.status===status)&&words.every(word=>(i.name+' '+i.country).toLowerCase().includes(word)));
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>} 
  {focus?<Link className="fat-button fat-button-secondary" href="/supply/suppliers">← Все поставщики</Link>:<div className="fat-chips" role="group" aria-label="Стадия"><button className="fat-control" aria-pressed={!status} onClick={()=>setStatus('')}>Все · {d.items.length}</button>
   {d.statuses.filter(s=>s.count||s.key===status).map(s=><button className="fat-control" key={s.key} aria-pressed={status===s.key} onClick={()=>setStatus(s.key)}>{s.label} · {s.count}</button>)}</div>}
  {!focus&&<div data-ui="filters"><SearchInput type="search" label="Поиск поставщика" value={q} onValueChange={setQ} placeholder="Название или страна"/><span className="fat-muted">Найдено: {shown.length} из {d.items.length}</span></div>}
  {act.error&&<ErrorState error={act.error}/>}
  {shown.length?<ul className={list.list}>{shown.map(s=><li key={s.id} className={list.item}>
   <div className={list.body}>
    <div className={list.head}>{focus?<strong>{s.name}</strong>:<Link className="fat-link" href={'/supply/suppliers/'+s.id}><strong>{s.name}</strong></Link>}<Badge tone={TONE[s.status]??'neutral'}>{s.status_label}</Badge></div>
    <small className={list.meta}><span>{s.country}</span><span>Срок поставки {s.lead_days} дн.</span><span>Мин. партия {s.moq} шт.</span><span>Кратность {s.pack_size}</span>
     <span>{s.quality?`Годных при приёмке ${s.quality} % из ${s.received} шт.`:'Приёмок ещё не было'}</span><Link className="fat-link" href={'/supply/sourcing?supplier='+s.id}>Товары поставщика</Link><Link className="fat-link" href={'/supply/contracts?supplier='+s.id}>{s.contract?'Договор: '+s.contract:'Договоры'}</Link></small>
    <small className={list.meta}>
     <span>Предложений: {s.quotes.length}</span>
     {d.can.samples?<Link className="fat-link" href="/products/samples">Образцы: в работе {s.samples.open}, принято {s.samples.accepted}</Link>:<span>Образцы: в работе {s.samples.open}, принято {s.samples.accepted}</span>}
     <Link className="fat-link" href={'/supply/orders?supplier='+s.id}>{s.orders.open?`Открытых заказов ${s.orders.open} на ${s.orders.sum} ₽`:`Заказов всего ${s.orders.all}`}</Link></small>
    {s.quotes.length>0&&<details className={styles.quotes} open={!!focus}><summary>Предложения · за единицу с доставкой и пошлинами</summary>
     <DataTable data={s.quotes} columns={quoteColumns} label="Предложения поставщика" stickyColumn="sku" sortable={false} rowId={q=>q.id}/></details>}
    {s.next&&<p className={list.next}>Дальше: {s.next}</p>}
   </div>
   {d.can.write&&<div className={list.actions}>
    {s.moves.filter(m=>m.status!=='blocked').map(m=><Button key={m.status} variant="secondary" disabled={act.isPending} onClick={()=>act.mutate(()=>api('/suppliers/'+s.id,'PATCH',{version:s.version,status:m.status}))}>{m.label}</Button>)}
    {s.status!=='blocked'&&<Button variant="secondary" onClick={()=>setQuote(s)}>Добавить КП</Button>}
    <Button variant="secondary" onClick={()=>setTerms(s)}>Условия</Button>
    {s.moves.some(m=>m.status==='blocked')&&<Button variant="secondary" disabled={act.isPending} onClick={async()=>{if(await confirm({title:`Заблокировать «${s.name}»?`,description:'Новые заказы и образцы у него оформить будет нельзя.',confirmLabel:'Заблокировать',danger:true}))act.mutate(()=>api('/suppliers/'+s.id,'PATCH',{version:s.version,status:'blocked'}));}}>Заблокировать</Button>}
   </div>}
  </li>)}</ul>:<EmptyState action={focus?undefined:d.items.length?<Button variant="secondary" onClick={()=>{setStatus('');setQ('');}}>Показать всех поставщиков</Button>:d.can.write?<Button onClick={()=>setCreate(true)}>Добавить первого поставщика</Button>:undefined} href={focus?'/supply/suppliers':undefined} label="Все поставщики" title={focus?'Поставщик не найден':d.items.length?'Поставщики по фильтру не найдены':'Поставщиков пока нет'} description="Заведите поставщика: название и страну, срок поставки, минимальную партию и кратность упаковки."/>}
  {focus&&shown.length>0&&<ManufacturerProfile supplier={focus} canWrite={d.can.write}/>}
  <Dialog open={create} onOpenChange={setCreate} title="Новый поставщик">{create&&<CreateForm done={()=>{setCreate(false);refresh();}}/>}</Dialog>
  <Dialog open={!!terms} onOpenChange={open=>{if(!open)setTerms(null);}} title={'Условия · '+(terms?.name??'')}>{terms&&<TermsForm supplier={terms} done={()=>{setTerms(null);refresh();}}/>}</Dialog>
  <Dialog open={!!quote} onOpenChange={open=>{if(!open)setQuote(null);}} title={'Коммерческое предложение · '+(quote?.name??'')}>{quote&&<QuoteForm supplier={quote} products={d.products} done={()=>{setQuote(null);refresh();}}/>}</Dialog>
 </>;}
function Fields({v,set}:{v:{country:string;language:string;lead_days:string;moq:string;pack_size:string};set:(k:'country'|'language'|'lead_days'|'moq'|'pack_size')=>(e:{target:{value:string}})=>void}){
 return <><div className={styles.pair}><label>Страна<input value={v.country} onChange={set('country')} required minLength={2} maxLength={100}/></label><label>Язык переписки<input value={v.language} onChange={set('language')} required minLength={2} maxLength={60}/></label></div>
  <div className={styles.three}><label>Срок поставки, дн.<input type="number" min={1} max={365} value={v.lead_days} onChange={set('lead_days')} required/></label>
   <label>Мин. партия, шт.<input type="number" min={1} max={1000000} value={v.moq} onChange={set('moq')} required/></label>
   <label>Кратность<input type="number" min={1} max={1000000} value={v.pack_size} onChange={set('pack_size')} required/></label></div>
  <p className="fat-muted">Заказ поставщику проверяется по этим условиям: количество не меньше минимальной партии и кратно упаковке.</p></>;}
function CreateForm({done}:{done:()=>void}){const [v,setV]=useState({name:'',country:'Россия',language:'Русский',lead_days:'14',moq:'1',pack_size:'1'});const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>api('/suppliers','POST',{name:v.name.trim(),country:v.country.trim(),language:v.language.trim(),lead_days:Number(v.lead_days),moq:Number(v.moq),pack_size:Number(v.pack_size)}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} unsafeCreate reviewHref="/supply/suppliers" onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}><label>Название<input value={v.name} onChange={set('name')} required minLength={3} maxLength={200} placeholder="Например: ООО «Кондитерская фабрика»"/></label>
  <Fields v={v} set={set}/>{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Добавить</Button></GuardedForm>;}
function TermsForm({supplier,done}:{supplier:Supplier;done:()=>void}){const [v,setV]=useState({country:supplier.country,language:supplier.language,lead_days:String(supplier.lead_days),moq:String(supplier.moq),pack_size:String(supplier.pack_size)});
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>api('/v2/supply/suppliers/'+supplier.id,'PUT',{version:supplier.version,country:v.country.trim(),language:v.language.trim(),lead_days:Number(v.lead_days),moq:Number(v.moq),pack_size:Number(v.pack_size)}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref="/supply/suppliers" onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}><Fields v={v} set={set}/>{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Сохранить</Button></GuardedForm>;}
function QuoteForm({supplier,done}:{supplier:Supplier;products:Data['products'];done:()=>void}){
 const [product,setProduct]=useState<CatalogValue|null>(null),[productValid,setProductValid]=useState(false);
 const [v,setV]=useState(()=>({sku_id:'',quantity:String(supplier.moq),unit_price:'',currency:'RUB',exchange_rate:'1',shipping:'',duties:'',tax:'',certification:'',rate_date:new Date().toISOString().slice(0,10),source:''}));
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});const unit=unitCost(v);
 const save=useMutation({mutationFn:()=>api('/supplier-quotes','POST',{supplier_id:supplier.id,sku_id:v.sku_id,quantity:Number(v.quantity),unit_price:decimal(v.unit_price),currency:v.currency,exchange_rate:v.currency==='RUB'?'1':decimal(v.exchange_rate),
  shipping:decimal(v.shipping||'0'),duties:decimal(v.duties||'0'),tax:decimal(v.tax||'0'),certification:decimal(v.certification||'0'),rate_date:v.rate_date,source:v.source.trim()}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} unsafeCreate reviewHref="/supply/suppliers" onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <CatalogField label="Товар" value={product} onChange={value=>{setProduct(value);setV({...v,sku_id:value?.id??''})}} onValidityChange={setProductValid}/>
  <div className={styles.three}><label>Партия, шт.<input type="number" min={1} value={v.quantity} onChange={set('quantity')} required/></label><label>Цена за ед.<input inputMode="decimal" value={v.unit_price} onChange={set('unit_price')} required/></label>
   <Select label="Валюта" value={v.currency} onChange={e=>setV({...v,currency:e.target.value,exchange_rate:e.target.value==='RUB'?'1':v.exchange_rate})}>{['RUB','USD','CNY','EUR'].map(c=><option key={c}>{c}</option>)}</Select></div>
  {v.currency!=='RUB'&&<div className={styles.pair}><label>Курс, ₽ за 1 {v.currency}<input inputMode="decimal" value={v.exchange_rate} onChange={set('exchange_rate')} required/></label><DateInput label="Курс на дату" value={v.rate_date} onChange={set('rate_date')} required/></div>}
  <div className={styles.pair}><label>Доставка за партию, ₽<input inputMode="decimal" value={v.shipping} onChange={set('shipping')} placeholder="0"/></label><label>Пошлины, ₽<input inputMode="decimal" value={v.duties} onChange={set('duties')} placeholder="0"/></label></div>
  <div className={styles.pair}><label>Налоги, ₽<input inputMode="decimal" value={v.tax} onChange={set('tax')} placeholder="0"/></label><label>Сертификация, ₽<input inputMode="decimal" value={v.certification} onChange={set('certification')} placeholder="0"/></label></div>
  <label>Откуда предложение<input value={v.source} onChange={set('source')} required minLength={3} maxLength={2000} placeholder="Например: письмо от 10.10, прайс-лист"/></label>
  <p role="status" className={styles.total}>{unit===null?'Укажите партию, цену и курс':`Полная стоимость единицы: ${rub(unit)}`}</p>
  {supplier.moq>1&&Number(v.quantity)<supplier.moq&&<p className="fat-muted">Партия меньше минимальной у поставщика ({supplier.moq} шт.) — заказать такой объём не получится.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!v.sku_id||!productValid||unit===null}>Сохранить предложение</Button></GuardedForm>;}
