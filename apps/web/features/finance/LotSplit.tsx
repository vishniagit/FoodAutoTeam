'use client';
import {useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
type Basis={receipt_id:string;receipt_version:number;lot:string;order_version:number;sku_name:string;received:number;unit_purchase_cost:string;existing_cost_id:string|null};
type Method='quantity'|'purchase_value'|'manual_weight';
type Charge={charge_id:string;kind:'freight'|'duty'|'tax'|'certification';method:Method;amount:string;source_ref:string};
type Result={totals:{purchase_cost:string;additional_cost:string;total_cost:string};charges:(Charge&{shares:{receipt_id:string;amount:string}[]})[];
 lots:{receipt_id:string;purchase_cost:string;additional_cost:string;total_cost:string;unit_calculation:{unit_cost_rounded:string}}[]};
type Preview={preview_hash:string;result:Result;possible_double_sourcing:boolean};
type Saved={id:string;created_at:string;effective_on:string;receipt_count:number;charge_count:number;totals:{additional_cost:string;total_cost:string}};
const KIND:Record<Charge['kind'],string>={freight:'Доставка',duty:'Пошлина',tax:'Налог (НДС на ввоз и др.)',certification:'Сертификация'};
const METHOD:Record<Method,string>={quantity:'По количеству штук',purchase_value:'По закупочной стоимости',manual_weight:'По массе партий'};
const rub=(x:string|number)=>Number(x).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2})+' ₽';
/** A lot's part of each shared charge, as charges for its own cost draft. Zero parts are left out. */
export function partsFor(result:Pick<Result,'charges'>,receipt:string){return result.charges.flatMap(c=>{const s=c.shares.find(x=>x.receipt_id===receipt);
 return s&&Number(s.amount)>0?[{kind:c.kind,amount:s.amount,source_ref:(c.source_ref+' · доля общего счёта').slice(0,500)}]:[];});}
/** Shared bills: one delivery or customs bill split over several lots. */
export function LotSplit({lots,done}:{lots:Basis[];done:()=>void}){const today=new Date().toISOString().slice(0,10);
 const [picked,setPicked]=useState<string[]>([]);const [weights,setWeights]=useState<Record<string,string>>({});
 const [v,setV]=useState({source:'',on:today,weightSource:'',charges:[{charge_id:'c1',kind:'freight',method:'quantity',amount:'',source_ref:''}] as Charge[]});
 const [preview,setPreview]=useState<Preview|null>(null);const [key]=useState(()=>crypto.randomUUID());const [saved,setSaved]=useState(false);const [moved,setMoved]=useState<{made:number;skipped:string[]}|null>(null);
 const chosen=lots.filter(l=>picked.includes(l.receipt_id)),weight=v.charges.some(c=>c.method==='manual_weight');
 const change=<T,>(f:(x:T)=>void)=>(x:T)=>{f(x);setPreview(null);};
 const setCharge=change((p:{i:number;c:Partial<Charge>})=>setV({...v,charges:v.charges.map((x,j)=>j===p.i?{...x,...p.c}:x)}));
 const body=()=>({receipts:chosen.map(l=>({receipt_id:l.receipt_id,receipt_version:l.receipt_version,order_version:l.order_version,...(weight?{weight_kg:(weights[l.receipt_id]??'').replace(',','.'),weight_source_ref:v.weightSource.trim()}:{})})),
  charges:v.charges.map(c=>({...c,amount:Number(c.amount.replace(',','.')).toFixed(2),source_ref:c.source_ref.trim()})),effective_on:v.on,currency:'RUB',base_cost_source:v.source.trim(),note:''});
 const count=useMutation({mutationFn:()=>api<Preview>('/lot-allocations/preview','POST',body()),onSuccess:setPreview});
 const save=useMutation({mutationFn:()=>api('/lot-allocations','POST',{...body(),preview_hash:preview!.preview_hash,idempotency_key:key}),onSuccess:()=>{setSaved(true);done();}});
 const move=useMutation({mutationFn:async()=>{let made=0;const skipped:string[]=[];for(const l of chosen){if(l.existing_cost_id){skipped.push(l.lot);continue;}
   await api('/lot-costs','POST',{receipt_id:l.receipt_id,receipt_version:l.receipt_version,order_version:l.order_version,currency:'RUB',effective_on:v.on,base_cost_source:v.source.trim(),
    charges:partsFor(preview!.result,l.receipt_id),note:'Расходы — доли общего счёта от '+new Date(v.on+'T12:00:00').toLocaleDateString('ru-RU')});made++;}
  return {made,skipped};},onSuccess:r=>{setMoved(r);done();}});
 const ready=chosen.length>=2&&v.source.trim().length>=3&&v.charges.every(c=>Number(c.amount.replace(',','.'))>0&&c.source_ref.trim().length>=3)&&(!weight||v.weightSource.trim().length>=3&&chosen.every(l=>Number((weights[l.receipt_id]??'').replace(',','.'))>0));
 const name=Object.fromEntries(lots.map(l=>[l.receipt_id,l]));
 if(saved)return <div className={own.form}><p className={own.okLine}>Расчёт сохранён: расходы {rub(preview!.result.totals.additional_cost)} разнесены на {chosen.length} партии.</p>
  {moved?<p>{moved.made?`Черновиков себестоимости создано: ${moved.made}.`:'Новых черновиков нет.'}{moved.skipped.length>0&&` У партий ${moved.skipped.join(', ')} расчёт уже был — добавьте им долю вручную, иначе расход посчитается дважды.`}</p>
   :<><p className="fat-muted">Доли можно сразу внести в себестоимость: для партий без расчёта появятся черновики с этими расходами. Партии, у которых расчёт уже есть, не трогаем.</p>
    {move.error&&<ErrorState error={move.error}/>}<Button disabled={move.isPending} onClick={()=>move.mutate()}>Внести доли в черновики</Button></>}</div>;
 return <form className={own.form} onSubmit={e=>{e.preventDefault();if(preview)save.mutate();else count.mutate();}}>
  <fieldset className={own.part}><legend>Партии в счёте · выбрано {chosen.length}</legend>
   {lots.length<2?<p>Нужно хотя бы две принятые партии.</p>:lots.map(l=><div key={l.receipt_id}><label className={own.check}><input type="checkbox" checked={picked.includes(l.receipt_id)} onChange={change((e:{target:{checked:boolean}})=>setPicked(e.target.checked?[...picked,l.receipt_id]:picked.filter(x=>x!==l.receipt_id)))}/>
    {l.sku_name} · партия {l.lot} · {l.received} шт.{l.existing_cost_id?' · расчёт уже есть':''}</label>
    {weight&&picked.includes(l.receipt_id)&&<label>Масса партии {l.lot}, кг<input inputMode="decimal" value={weights[l.receipt_id]??''} onChange={change((e:{target:{value:string}})=>setWeights({...weights,[l.receipt_id]:e.target.value}))}/></label>}</div>)}
   {weight&&<label>Откуда масса<input value={v.weightSource} onChange={change((e:{target:{value:string}})=>setV({...v,weightSource:e.target.value}))} maxLength={500} placeholder="Например: накладная ТК 5531"/></label>}</fieldset>
  <fieldset className={own.part}><legend>Расходы по счёту</legend>{v.charges.map((c,i)=><div key={c.charge_id} className={own.dev}><div className={styles.three}>
   <label>Статья<select value={c.kind} onChange={e=>setCharge({i,c:{kind:e.target.value as Charge['kind']}})}>{Object.entries(KIND).map(([k,n])=><option key={k} value={k}>{n}</option>)}</select></label>
   <label>Сумма, ₽<input inputMode="decimal" value={c.amount} onChange={e=>setCharge({i,c:{amount:e.target.value}})}/></label>
   <label>Как делить<select value={c.method} onChange={e=>setCharge({i,c:{method:e.target.value as Method}})}>{Object.entries(METHOD).map(([k,n])=><option key={k} value={k}>{n}</option>)}</select></label></div>
   <label>Документ<input value={c.source_ref} onChange={e=>setCharge({i,c:{source_ref:e.target.value}})} maxLength={500} placeholder="Счёт ТК, ДТ"/></label>
   {v.charges.length>1&&<Button type="button" variant="secondary" onClick={change(()=>setV({...v,charges:v.charges.filter((_,j)=>j!==i)}))}>Убрать</Button>}</div>)}
   {v.charges.length<50&&<Button type="button" variant="secondary" onClick={change(()=>setV({...v,charges:[...v.charges,{charge_id:'c'+(Math.max(...v.charges.map(c=>Number(c.charge_id.slice(1))))+1),kind:'duty',method:'purchase_value',amount:'',source_ref:''}]}))}>Добавить расход</Button>}</fieldset>
  <div className={styles.pair}><label>Откуда закупочные цены<input value={v.source} onChange={change((e:{target:{value:string}})=>setV({...v,source:e.target.value}))} maxLength={500} placeholder="Например: счета поставщиков по заказам"/></label>
   <label>Дата расчёта<input type="date" max={today} value={v.on} onChange={change((e:{target:{value:string}})=>setV({...v,on:e.target.value}))}/></label></div>
  <p className="fat-muted">По количеству — поровну на каждую принятую штуку, включая брак; по закупочной стоимости — дороже партия, больше доля (так обычно делят пошлину); по массе — для доставки тяжёлых партий. Копейки, которые не делятся, достаются партиям с наибольшим остатком.</p>
  {preview&&<div className={own.part} aria-label="Доли партий"><ul className={list.list}>{preview.result.lots.map(r=><li key={r.receipt_id} className={list.item}><div className={list.body}>
    <div className={list.head}><strong>{name[r.receipt_id]?.sku_name} · партия {name[r.receipt_id]?.lot}</strong></div>
    <small className={own.counts}><span>Доля расходов <b>{rub(r.additional_cost)}</b></span><span>Себестоимость <b>{rub(r.unit_calculation.unit_cost_rounded)}</b> за шт.</span><span>всего {rub(r.total_cost)}</span></small></div></li>)}</ul>
   <p className={own.counts}><span>Расходы <b>{rub(preview.result.totals.additional_cost)}</b></span><span>Закупка {rub(preview.result.totals.purchase_cost)}</span></p>
   {preview.possible_double_sourcing&&<p className={own.warn}>У части партий уже есть расчёт себестоимости. Проверьте, что этот счёт не внесён в них раньше.</p>}</div>}
  {(count.error||save.error)&&<ErrorState error={count.error??save.error}/>}
  <Button type="submit" disabled={!ready||count.isPending||save.isPending}>{preview?'Сохранить расчёт':'Рассчитать доли'}</Button></form>;}
/** Shared bills recorded earlier. */
export function SplitHistory(){const q=useQuery({queryKey:['lot-allocations'],queryFn:()=>api<{items:Saved[]}>('/lot-allocations?limit=10')});
 if(!q.data?.items.length)return null;
 return <section className="fat-panel"><h2>Общие счета</h2><ul className={styles.history}>{q.data.items.map(s=><li key={s.id}>{new Date(s.effective_on+'T12:00:00').toLocaleDateString('ru-RU')} · партий {s.receipt_count}, расходов {s.charge_count} · разнесено {rub(s.totals.additional_cost)}</li>)}</ul></section>;}
