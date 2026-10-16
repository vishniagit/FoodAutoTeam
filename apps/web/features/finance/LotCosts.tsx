'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {LotSplit,SplitHistory} from './LotSplit';
import list from '../products/Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Basis={receipt_id:string;receipt_version:number;lot:string;order_id:string;order_version:number;sku_id:string;sku_code:string;sku_name:string;supplier_name:string;received:number;defective:number;unit_purchase_cost:string;existing_cost_id:string|null;quarantined?:boolean};
type Charge={kind:'freight'|'duty'|'tax'|'certification';amount:string;source_ref:string};
type Cost={id:string;receipt_id:string;effective_on:string;base_cost_source:string;charges:Charge[];note:string;status:'draft'|'finalized';version:number;total_cost:string;unit_cost:string;basis_current:boolean;calculation:{purchase_cost:string;additional_cost:string}};
const KIND:Record<Charge['kind'],string>={freight:'Доставка',duty:'Пошлина',tax:'Налог (НДС на ввоз и др.)',certification:'Сертификация'};
const rub=(x:string|number)=>Number(x).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2})+' ₽';
/** Unit cost as the server counts it: purchase for all received units plus charges, divided by received units, rounded to kopecks. */
export function unit(received:number,purchase:string,charges:{amount:string}[]){if(received<=0)return null;const cents=Math.round(Number(purchase)*100)*received+charges.reduce((s,c)=>s+Math.round(Number(c.amount||0)*100),0);return {total:cents/100,unit:Math.round(cents/received)/100};}
/** How much the full cost is above the purchase price, in whole percent. */
export function markup(purchase:string,unitCost:string){const p=Number(purchase);return p>0?Math.round((Number(unitCost)-p)*100/p):null;}
/** Full cost of each received lot: purchase price plus delivery, duties, taxes and certification. */
export function LotCosts(){const user=useSession(),client=useQueryClient();const [view,setView]=useState('todo');const [ask,setAsk]=useState<{basis:Basis;cost:Cost|null}|null>(null);const [split,setSplit]=useState(false);
 const options=useQuery({queryKey:['lot-cost-options'],queryFn:()=>api<Basis[]>('/lot-costs/options')});
 const costs=useQuery({queryKey:['lot-costs'],queryFn:()=>api<Cost[]>('/lot-costs')});
 const refresh=()=>{void client.invalidateQueries({queryKey:['lot-cost-options']});void client.invalidateQueries({queryKey:['lot-costs']});void client.invalidateQueries({queryKey:['lot-allocations']});};
 const write=user.permissions.includes('finance.write');
 const fix=useMutation({mutationFn:({b,c}:{b:Basis;c:Cost})=>api('/lot-costs/'+c.id+'/finalize','POST',{version:c.version,receipt_version:b.receipt_version,order_version:b.order_version}),onSuccess:refresh});
 const header=<EntityHeader title="Себестоимость партий" description="Полная стоимость единицы в каждой партии: закупка плюс доставка, пошлины, налоги и сертификация" action={<div className="fat-row">{write&&(options.data?.length??0)>=2&&<Button variant="secondary" onClick={()=>setSplit(true)}>Разнести общий счёт</Button>}<Link className="fat-button fat-button-secondary" href="/supply/lots">Партии и сроки</Link></div>}/>;
 if(options.isPending||costs.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(options.error||costs.error||!options.data||!costs.data)return <>{header}<SectionTabs/><ErrorState error={options.error??costs.error} retry={()=>{void options.refetch();void costs.refetch();}}/></>;
 const by=Object.fromEntries(costs.data.map(c=>[c.receipt_id,c]));
 const rows=options.data.map(b=>({b,c:by[b.receipt_id] as Cost|undefined}));
 const groups:[string,string,(r:{c?:Cost})=>boolean][]=[['todo','Не рассчитаны',r=>!r.c],['draft','Черновики',r=>r.c?.status==='draft'],['done','Зафиксированы',r=>r.c?.status==='finalized'],['all','Все',()=>true]];
 const shown=rows.filter(groups.find(g=>g[0]===view)![2]);
 return <>{header}<SectionTabs/>
  <div className="fat-chips" role="group" aria-label="Партии">{groups.map(([k,label,f])=><button className="fat-control" key={k} aria-pressed={view===k} onClick={()=>setView(k)}>{label} · {rows.filter(f).length}</button>)}</div>
  <p className="fat-muted">Расходы на партию делятся на все принятые единицы, включая брак. Черновик можно править, зафиксированную себестоимость — нет: её используют для учёта и экономики товара.</p>
  {fix.error&&<ErrorState error={fix.error}/>}
  {shown.length?<ul className={list.list}>{shown.map(({b,c})=>{const m=c?markup(b.unit_purchase_cost,c.unit_cost):null;return <li key={b.receipt_id} className={list.item}><div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={'/products/'+b.sku_id+'/economics'}><strong>{b.sku_name}</strong></Link><Badge tone={!c?'warning':c.status==='finalized'?'success':'neutral'}>{!c?'Не рассчитана':c.status==='finalized'?'Зафиксирована':'Черновик'}</Badge>{c&&!c.basis_current&&c.status==='draft'&&<Badge tone="error">Партия изменилась</Badge>}</div>
   <small className={list.meta}><span>Партия {b.lot}</span><span>{b.supplier_name}</span><span>Принято {b.received} шт.{b.defective>0&&`, брак ${b.defective}`}</span><span>Закупка {rub(b.unit_purchase_cost)} за шт.</span></small>
   {c&&<small className={own.counts}><span>Себестоимость <b>{rub(c.unit_cost)}</b> за шт.</span>{m!==null&&<span>выше закупки на <b>{m} %</b></span>}<span>Всего {rub(c.total_cost)}, из них расходы {rub(c.calculation.additional_cost)}</span></small>}
   {c&&c.charges.length>0&&<ul className={styles.history}>{c.charges.map((x,i)=><li key={i}>{KIND[x.kind]}: {rub(x.amount)} · {x.source_ref}</li>)}</ul>}
  </div><div className={list.actions}>{write&&!c&&<Button onClick={()=>setAsk({basis:b,cost:null})}>Рассчитать</Button>}
   {write&&c?.status==='draft'&&<><Button variant="secondary" onClick={()=>setAsk({basis:b,cost:c})}>Изменить</Button><Button disabled={fix.isPending||!c.basis_current} onClick={()=>{if(window.confirm('После фиксации расчёт нельзя изменить. Зафиксировать?'))fix.mutate({b,c});}}>Зафиксировать</Button></>}</div></li>;})}</ul>
   :<EmptyState title={rows.length?'Здесь пусто':'Партий пока нет'} description="Партии появляются при приёмке заказов поставщикам."/>}
  <SplitHistory/>
  <Dialog open={split} onOpenChange={setSplit} title="Общий счёт на несколько партий">{split&&<LotSplit lots={options.data} done={refresh}/>}</Dialog>
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={'Себестоимость партии '+(ask?.basis.lot??'')}>{ask&&<Form {...ask} done={()=>{setAsk(null);refresh();}}/>}</Dialog>
 </>;}
function Form({basis:b,cost:c,done}:{basis:Basis;cost:Cost|null;done:()=>void}){const today=new Date().toISOString().slice(0,10);
 const [v,setV]=useState(()=>({source:c?.base_cost_source??'',on:c?.effective_on??today,note:c?.note??'',charges:c?.charges??[{kind:'freight',amount:'',source_ref:''}] as Charge[]}));
 const filled=v.charges.filter(x=>x.amount!==''),calc=unit(b.received,b.unit_purchase_cost,filled),m=calc?markup(b.unit_purchase_cost,String(calc.unit)):null;
 const setCharge=(i:number,p:Partial<Charge>)=>setV({...v,charges:v.charges.map((x,j)=>j===i?{...x,...p}:x)});
 const save=useMutation({mutationFn:()=>{const body={receipt_id:b.receipt_id,receipt_version:b.receipt_version,order_version:b.order_version,currency:'RUB',effective_on:v.on,base_cost_source:v.source.trim(),
  charges:filled.map(x=>({kind:x.kind,amount:Number(x.amount).toFixed(2),source_ref:x.source_ref.trim()})),note:v.note.trim()};return c?api('/lot-costs/'+c.id,'PUT',{...body,version:c.version}):api('/lot-costs','POST',body);},onSuccess:done});
 return <form className={own.form} onSubmit={e=>{e.preventDefault();save.mutate();}}>
  <p><b>{b.sku_name}</b> · {b.supplier_name} · принято {b.received} шт. по {rub(b.unit_purchase_cost)}</p>
  <div className={styles.pair}><label>Откуда закупочная цена<input value={v.source} onChange={e=>setV({...v,source:e.target.value})} required minLength={3} maxLength={500} placeholder="Например: счёт поставщика 118 от 01.10"/></label>
   <label>Дата расчёта<input type="date" max={today} value={v.on} onChange={e=>setV({...v,on:e.target.value})} required/></label></div>
  <fieldset className={own.part}><legend>Расходы на партию</legend>{v.charges.map((x,i)=><div key={i} className={own.dev}><div className={styles.three}>
   <label>Статья<select value={x.kind} onChange={e=>setCharge(i,{kind:e.target.value as Charge['kind']})}>{Object.entries(KIND).map(([k,n])=><option key={k} value={k}>{n}</option>)}</select></label>
   <label>Сумма, ₽<input type="number" min={0} step={0.01} value={x.amount} onChange={e=>setCharge(i,{amount:e.target.value})}/></label>
   <label>Документ<input value={x.source_ref} onChange={e=>setCharge(i,{source_ref:e.target.value})} required={x.amount!==''} minLength={3} maxLength={500} placeholder="Счёт ТК, ДТ"/></label></div>
   <Button type="button" variant="secondary" onClick={()=>setV({...v,charges:v.charges.filter((_,j)=>j!==i)})}>Убрать</Button></div>)}
   {v.charges.length<50&&<Button type="button" variant="secondary" onClick={()=>setV({...v,charges:[...v.charges,{kind:'duty',amount:'',source_ref:''}]})}>Добавить расход</Button>}</fieldset>
  {calc&&<p className={own.counts}><span>Себестоимость <b>{rub(calc.unit)}</b> за шт.</span>{m!==null&&<span>выше закупки на <b>{m} %</b></span>}<span>всего {rub(calc.total)}</span></p>}
  <label>Комментарий<textarea rows={2} value={v.note} onChange={e=>setV({...v,note:e.target.value})} maxLength={2000}/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Сохранить черновик</Button></form>;}
