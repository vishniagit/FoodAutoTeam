'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import list from './SupplyOperations.module.css';
import {SupplyDialog as Dialog,SupplySummary,SupplyToolbar,useSupplyGuard,useSupplyScope,supplyMatches} from './SupplyWorkspace';
import styles from './Suppliers.module.css';
import own from './Shipments.module.css';
type Step={action:string;label:string;at:string;units:number|null;observed_on:string|null;final:boolean;document:string;note:string};
type Plan={id:string;version:number;status:string;stage:string;next:string;late:boolean;gap:boolean;task_id:string|null;sku_id:string;sku_name:string;sku_code:string;sku_version:number|null;source_current:boolean;
 channel:'WB'|'Ozon';account_label:string;origin_label:string;destination_label:string;declared_slot:string|null;planned_on:string;planned_units:number;sent_units:number;accepted_units:number;actions:Kind[];history:Step[]};
type Data={items:Plan[];statuses:{key:string;label:string;count:number}[];accounts:{channel:string;label:string}[];products:{id:string;name:string;code:string;version:number}[];today:string;can:{write:boolean}};
type Kind='sent'|'accepted'|'revise'|'cancel';
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={sent:'warning',final:'success',cancelled:'error'};
const OPEN=['planned','sent'];
const LABELS:Record<Kind,string>={sent:'Отправили',accepted:'Приняли',revise:'Изменить',cancel:'Отменить'};
const TITLES:Record<Kind,string>={sent:'Отметить отправку',accepted:'Отметить приёмку',revise:'Изменить план',cancel:'Отменить план'};
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
const when=(x:string)=>new Date(x).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'});
const key=()=>crypto.randomUUID();
/** Shares of the plan already sent and accepted, in whole percent, for the progress bar. */
export function progress(p:{planned_units:number;sent_units:number;accepted_units:number}){const of=(n:number)=>p.planned_units?Math.min(100,Math.round(n*100/p.planned_units)):0;return {sent:of(p.sent_units),accepted:of(p.accepted_units)};}
/** Units the next record should default to: the rest of the plan to send, the rest of what was sent to accept. */
export function remaining(p:{planned_units:number;sent_units:number;accepted_units:number},kind:'sent'|'accepted'){return kind==='sent'?p.planned_units-p.sent_units:p.sent_units-p.accepted_units;}
type Ask={plan:Plan;kind:Kind};
/** Shipments to marketplace warehouses: what is planned, sent and accepted. */
export function Shipments(props:{sku?:string;units?:number}={}){const scope=useSupplyScope();return <ShipmentsWorkspace key={scope+'|'+(props.sku??'all')} {...props}/>;}
function ShipmentsWorkspace({sku,units}:{sku?:string;units?:number}={}){const scope=useSupplyScope(),client=useQueryClient();const [view,setView]=useState('open'),[search,setSearch]=useState(''),[channel,setChannel]=useState('all');const [create,setCreate]=useState(!!sku);const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['shipments',scope],queryFn:()=>api<Data>('/v2/supply/shipments')});
 const refresh=()=>void client.invalidateQueries({queryKey:['shipments']});
 const header=<EntityHeader title="Журнал отгрузок на площадки" description="Отгрузки на склады маркетплейсов: что запланировано, отправлено и принято" action={query.data?.can.write?<Button onClick={()=>setCreate(true)}>Новая поставка</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,count=(k:string)=>d.items.filter(p=>p.status===k).length,attention=(p:Plan)=>p.late||p.gap;
 const shown=d.items.filter(p=>(view==='all'||(view==='attention'?attention(p):view==='open'?OPEN.includes(p.status):p.status===view))&&(channel==='all'||p.channel===channel)&&supplyMatches(search,p.sku_name,p.sku_code,p.channel,p.account_label,p.origin_label,p.destination_label));
 const views=[['open','В работе',count('planned')+count('sent')],['attention','Требуют внимания',d.items.filter(attention).length],['planned','Запланированы',count('planned')],['sent','Отправлены',count('sent')],['final','Принятые',count('final')],['cancelled','Отменённые',count('cancelled')],['all','Все',d.items.length]] as const;
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>} 
  <SupplySummary items={[{label:'В работе',value:count('planned')+count('sent')},{label:'Требуют внимания',value:d.items.filter(attention).length,tone:'error'},{label:'Ожидают приёмки, шт.',value:d.items.filter(p=>p.status==='sent').reduce((sum,p)=>sum+Math.max(0,p.sent_units-p.accepted_units),0),tone:'warning'}]}/>
  <SupplyToolbar label="Поиск поставки" placeholder="Товар, кабинет или склад" search={search} onSearch={setSearch} view={view} onView={setView} views={views} shown={shown.length} total={d.items.length} initialView="open" extraActive={channel!=='all'} reset={()=>{setSearch('');setView('open');setChannel('all')}}><label>Площадка<select value={channel} onChange={e=>setChannel(e.target.value)}><option value="all">Все площадки</option><option>WB</option><option>Ozon</option></select></label></SupplyToolbar>
  <details className={own.flowHelp}><summary>Что меняют отметки отправки и приёмки</summary><p className="fat-muted">Поставка создаётся и подтверждается в кабинете площадки, здесь команда ведёт её учёт: сколько собрали, отправили и сколько приняли. Остатки на складе от этих отметок не меняются. Сколько везти на склады Ozon, подсказывает <Link className="fat-link" href="/supply/ozon">расчёт отправки на Ozon</Link>.</p></details>
  {shown.length?<ul className={list.list}>{shown.map(p=>{const bar=progress(p);return <li key={p.id} className={list.item}>
   <div className={list.body}>
    <div className={list.head}><strong>{p.sku_name}</strong><Badge tone={p.late||p.gap?'error':TONE[p.status]??'neutral'}>{p.late?'Срок прошёл':p.gap?'Принято с расхождением':p.stage}</Badge></div>
    <small className={list.meta}><span>{p.sku_code}</span><span>{p.channel} · {p.account_label}</span><span>{p.origin_label} → {p.destination_label}</span><span>Отгрузка {day(p.planned_on)}</span>{p.declared_slot&&<span>{p.declared_slot}</span>}</small>
    <div className={own.bar} role="img" aria-label={`План ${p.planned_units} шт., отправлено ${p.sent_units}, принято ${p.accepted_units}`}><span className={own.sent} style={{width:bar.sent+'%'}}/><span className={own.accepted} style={{width:bar.accepted+'%'}}/></div>
    <small className={own.counts}><span>План <b>{p.planned_units}</b></span><span>Отправлено <b>{p.sent_units}</b></span><span>Принято <b>{p.accepted_units}</b></span></small>
    <details className={styles.quotes}><summary>История · {p.history.length}</summary><ul className={styles.history}>{p.history.map((h,i)=><li key={i}><b>{h.label}</b>{h.units!==null&&<> {h.units} шт.</>}{h.final&&<> · приёмка завершена</>} · {h.observed_on?day(h.observed_on):when(h.at)} · {h.document}: {h.note}</li>)}</ul></details>
    {p.next&&<p className={list.next}>Дальше: {p.next}{p.task_id&&<> · <Link className="fat-link" href={'/tasks/'+p.task_id}>задача по расхождению</Link></>}</p>}
   </div>
   <div className={list.actions}>{p.actions.map(k=><Button key={k} variant={k==='sent'||k==='accepted'?'primary':'secondary'} onClick={()=>setAsk({plan:p,kind:k})}>{LABELS[k]}</Button>)}</div>
  </li>;})}</ul>:<EmptyState title={d.items.length?'Поставок по этому фильтру нет':'Поставок пока нет'} description="Заведите поставку, когда решили, что и куда везти: товар, склад площадки, день отгрузки и количество." action={d.items.length?<Button variant="secondary" onClick={()=>{setSearch('');setView('all');setChannel('all');}}>Показать все поставки</Button>:undefined}/>}
  <Dialog open={create&&d.can.write} onOpenChange={setCreate} title="Новая поставка">{create&&d.can.write&&<PlanForm data={d} sku={sku} units={units} done={()=>{setCreate(false);setView('open');refresh();}}/>}</Dialog>
  <Dialog open={!!ask} onOpenChange={open=>{if(!open)setAsk(null);}} title={ask?TITLES[ask.kind]:''}>{ask&&(ask.kind==='revise'?<PlanForm data={d} plan={ask.plan} done={()=>{setAsk(null);refresh();}}/>:<FactForm {...ask} today={d.today} done={()=>{setAsk(null);refresh();}}/>)}</Dialog>
 </>;}
function Grounds({v,set,cancel}:{v:{document:string;note:string};set:(k:'document'|'note')=>(e:{target:{value:string}})=>void;cancel?:boolean}){
 return <><label>Документ<input value={v.document} onChange={set('document')} required minLength={3} maxLength={200} placeholder="Номер поставки в кабинете или накладной"/></label>
  <label>{cancel?'Почему отменяем':'Комментарий'}<textarea rows={2} value={v.note} onChange={set('note')} required minLength={3} maxLength={2000}/></label>
  <p className="fat-muted">Без ссылок и символов «?» и «@»: в учёт попадает только номер документа.</p></>;}
function PlanForm({data,plan,sku,units,done}:{data:Data;plan?:Plan;sku?:string;units?:number;done:()=>void}){
 const [v,setV]=useState(()=>({sku_id:plan?.sku_id??(data.products.some(p=>p.id===sku)?sku!:data.products[0]?.id??''),channel:plan?.channel??'WB',account:plan?.account_label??data.accounts.find(a=>a.channel==='WB')?.label??'',origin:plan?.origin_label??'',destination:plan?.destination_label??'',
  slot:plan?.declared_slot??'',day:plan?.planned_on??data.today,units:String(plan?.planned_units??(units&&units>0?units:'')),document:'',note:''}));
 const [requestKey,setRequestKey]=useState(key);
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>{setRequestKey(key());setV({...v,[k]:e.target.value});};
 const save=useMutation({mutationFn:()=>{const p=data.products.find(x=>x.id===v.sku_id);
  const body={sku_id:v.sku_id,sku_version:plan?plan.sku_version:p?.version,channel:v.channel,account_label:v.account.trim(),origin_label:v.origin.trim(),destination_label:v.destination.trim(),declared_slot:v.slot.trim()||null,
   planned_on:v.day,planned_units:Number(v.units),source_ref:v.document.trim(),source_note:v.note.trim(),idempotency_key:requestKey};
  return plan?api('/shipment-plans/'+plan.id,'PUT',{...body,version:plan.version}):api('/shipment-plans','POST',body);},onSuccess:done});
 useSupplyGuard(v,save.isPending);
 if(!plan&&!data.products.length)return <p>Нет товаров для поставки: <Link className="fat-link" href="/products">Товары</Link>.</p>;
 return <form onSubmit={e=>{e.preventDefault();if(!save.isPending)save.mutate();}}><fieldset className={list.fields} disabled={save.isPending}>
  {plan?<p><b>{plan.sku_name}</b> · {plan.sku_code}</p>:<label>Товар<select value={v.sku_id} onChange={set('sku_id')} required>{data.products.map(p=><option key={p.id} value={p.id}>{p.name} · {p.code}</option>)}</select></label>}
  <div className={styles.pair}><label>Площадка<select value={v.channel} onChange={e=>{setRequestKey(key());setV({...v,channel:e.target.value as 'WB'|'Ozon',account:data.accounts.find(a=>a.channel===e.target.value)?.label??''});}}><option>WB</option><option>Ozon</option></select></label>
   <label>Кабинет<input value={v.account} onChange={set('account')} required maxLength={120} list="shipment-accounts"/><datalist id="shipment-accounts">{data.accounts.filter(a=>a.channel===v.channel).map(a=><option key={a.label} value={a.label}/>)}</datalist></label></div>
  <div className={styles.pair}><label>Откуда<input value={v.origin} onChange={set('origin')} required maxLength={200} placeholder="Свой склад или фулфилмент"/></label><label>Склад площадки<input value={v.destination} onChange={set('destination')} required maxLength={200} placeholder="Например: Коледино"/></label></div>
  <div className={styles.three}><label>День отгрузки<input type="date" value={v.day} onChange={set('day')} required/></label><label>Количество, шт.<input type="number" min={plan?.sent_units||1} max={10000000} value={v.units} onChange={set('units')} required/></label><label>Слот приёмки<input value={v.slot} onChange={set('slot')} maxLength={200} placeholder="Необязательно"/></label></div>
  <Grounds v={v} set={set}/>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{plan?'Сохранить':'Создать поставку'}</Button></fieldset></form>;}
function FactForm({plan,kind,today,done}:Ask&{today:string;done:()=>void}){
 const fact=kind==='sent'||kind==='accepted';
 const [v,setV]=useState(()=>({units:fact?String(remaining(plan,kind)):'',day:today,final:false,old:false,document:'',note:''}));
 const [requestKey,setRequestKey]=useState(key);
 const set=(k:'units'|'day'|'document'|'note')=>(e:{target:{value:string}})=>{setRequestKey(key());setV({...v,[k]:e.target.value});};
 const units=Number(v.units),left=kind==='accepted'?remaining(plan,'accepted'):0,short=kind==='accepted'&&v.final&&units<left;
 const save=useMutation({mutationFn:()=>{const base={version:plan.version,sku_version:plan.sku_version,source_ref:v.document.trim(),source_note:v.note.trim(),idempotency_key:requestKey};
  return api('/shipment-plans/'+plan.id+'/'+(kind==='cancel'?'cancel':kind),'POST',fact?{...base,units,observed_on:v.day,accepted_final:kind==='accepted'&&v.final,acknowledge_historical_basis:kind==='accepted'&&v.old}:base);},onSuccess:done});
 useSupplyGuard(v,save.isPending);
 return <form onSubmit={e=>{e.preventDefault();if(!save.isPending)save.mutate();}}><fieldset className={list.fields} disabled={save.isPending}>
  <p><b>{plan.sku_name}</b> · {plan.destination_label} · план {plan.planned_units} шт., отправлено {plan.sent_units}, принято {plan.accepted_units}</p>
  {fact&&<div className={styles.pair}><label>{kind==='sent'?'Отправили, шт.':'Приняли, шт.'}<input type="number" min={kind==='accepted'&&v.final?0:1} max={kind==='sent'?remaining(plan,'sent'):left} value={v.units} onChange={set('units')} required/></label>
   <label>Когда<input type="date" max={today} value={v.day} onChange={set('day')} required/></label></div>}
  {kind==='accepted'&&<><label className={own.check}><input type="checkbox" checked={v.final} onChange={e=>{setRequestKey(key());setV({...v,final:e.target.checked});}}/>Приёмка завершена, больше по этой поставке ничего не примут</label>
   {short&&<p className={own.warn}>Принято меньше отправленного на {left-units} шт. Логисту будет поставлена задача сверить расхождение с площадкой.</p>}
   {!plan.source_current&&<label className={own.check}><input type="checkbox" checked={v.old} onChange={e=>{setRequestKey(key());setV({...v,old:e.target.checked});}} required/>Карточка товара изменилась после отправки — подтверждаю, что приняли то, что отправляли</label>}</>}
  {kind==='cancel'&&<p className="fat-muted">Отменить можно, пока ничего не отправлено. Запись об отмене останется в истории.</p>}
  <Grounds v={v} set={set} cancel={kind==='cancel'}/>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{kind==='cancel'?'Отменить поставку':'Сохранить'}</Button></fieldset></form>;}
