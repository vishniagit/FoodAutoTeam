'use client';
import {GuardedDialog as Dialog,GuardedForm,useFormGuard} from '../../ui/FormGuard';
import {useEffect,useRef,useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Skeleton,Select,DateInput} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
import moduleStyles from './FinanceModules.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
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
type Transfer={made:string[];skipped:string[];failed:{lot:string;message:string}[]};
/** Re-read committed costs on every retry, including a previous response lost in transit. */
export async function transferSplit(lots:Basis[],result:Result,allocation:string,on:string,source:string,signal?:AbortSignal):Promise<Transfer>{
 const existing=await api<{receipt_id:string;note:string}[]>('/lot-costs');
 const note='Распределение общего счёта '+allocation;
 const outcome:Transfer={made:[],skipped:[],failed:[]};
 for(const lot of lots){
  if(signal?.aborted)break;
  const current=existing.find(c=>c.receipt_id===lot.receipt_id);
  if(current){(current.note===note?outcome.made:outcome.skipped).push(lot.lot);continue;}
  try{await api('/lot-costs','POST',{receipt_id:lot.receipt_id,receipt_version:lot.receipt_version,order_version:lot.order_version,currency:'RUB',effective_on:on,base_cost_source:source.trim(),charges:partsFor(result,lot.receipt_id),note},signal?{signal}:undefined);outcome.made.push(lot.lot)}
  catch(error){outcome.failed.push({lot:lot.lot,message:(error as Error).message});}
 }
 return outcome;
}
/** Shared bills: one delivery or customs bill split over several lots. */
export function LotSplit({lots,done}:{lots:Basis[];done:()=>void}){const today=new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
 const [observedLots]=useState(lots);const transferAbort=useRef<AbortController|null>(null),transferLock=useRef(false);
 useEffect(()=>()=>transferAbort.current?.abort(),[]);
 const [picked,setPicked]=useState<string[]>([]);const [weights,setWeights]=useState<Record<string,string>>({});
 const [v,setV]=useState({source:'',on:today,weightSource:'',charges:[{charge_id:'c1',kind:'freight',method:'quantity',amount:'',source_ref:''}] as Charge[]});
 const [preview,setPreview]=useState<Preview|null>(null);const [key]=useState(()=>crypto.randomUUID());const [saved,setSaved]=useState<string|null>(null);const [moved,setMoved]=useState<Transfer|null>(null);
 const [attempt,setAttempt]=useState<ReturnType<typeof body>&{preview_hash:string;idempotency_key:string}|null>(null);
 const chosen=observedLots.filter(l=>picked.includes(l.receipt_id)),weight=v.charges.some(c=>c.method==='manual_weight');
 const change=<T,>(f:(x:T)=>void)=>(x:T)=>{f(x);setPreview(null);};
 const setCharge=change((p:{i:number;c:Partial<Charge>})=>setV({...v,charges:v.charges.map((x,j)=>j===p.i?{...x,...p.c}:x)}));
 const body=()=>({receipts:chosen.map(l=>({receipt_id:l.receipt_id,receipt_version:l.receipt_version,order_version:l.order_version,...(weight?{weight_kg:(weights[l.receipt_id]??'').replace(',','.'),weight_source_ref:v.weightSource.trim()}:{})})),
  charges:v.charges.map(c=>({...c,amount:c.amount.replace(',','.'),source_ref:c.source_ref.trim()})),effective_on:v.on,currency:'RUB',base_cost_source:v.source.trim(),note:''});
 const count=useMutation({mutationFn:()=>api<Preview>('/lot-allocations/preview','POST',body()),onSuccess:setPreview});
 const save=useMutation({mutationFn:(payload:NonNullable<typeof attempt>)=>api<{id:string}>('/lot-allocations','POST',payload),onSuccess:r=>{setSaved(r.id);done();}});
 const move=useMutation({mutationFn:()=>{const controller=new AbortController();transferAbort.current=controller;return transferSplit(chosen,preview!.result,saved!,v.on,v.source,controller.signal)},onSuccess:r=>{setMoved(r);done();}});
 const validMoney=(value:string)=>/^\d{1,16}(\.\d{1,2})?$/.test(value.replace(',','.'))&&Number(value.replace(',','.'))>0;
 const ready=chosen.length>=2&&chosen.length<=50&&!!v.on&&v.on<=today&&v.source.trim().length>=3&&v.charges.every(c=>validMoney(c.amount)&&c.source_ref.trim().length>=3)&&(!weight||v.weightSource.trim().length>=3&&chosen.every(l=>/^\d{1,12}(\.\d{1,6})?$/.test((weights[l.receipt_id]??'').replace(',','.'))&&Number((weights[l.receipt_id]??'').replace(',','.'))>0));
 useFormGuard(null,count.isPending||save.isPending||move.isPending,true);
 const name=Object.fromEntries(observedLots.map(l=>[l.receipt_id,l]));
 if(saved)return <div className={moduleStyles.form}><p className={moduleStyles.notice} data-tone="success">Расчёт сохранён: расходы {rub(preview!.result.totals.additional_cost)} распределены на {chosen.length} партии.</p>
  <p className={moduleStyles.muted}>Распределение хранится отдельно. Чтобы включить доли в себестоимость, создайте черновики для партий без расчёта. Уже существующие расчёты не перезаписываются.</p>
  {moved&&<><p role="status">Доли внесены в партии: {moved.made.join(', ')||'нет'}.</p>{moved.skipped.length>0&&<p>Расчёт уже существует у партий: {moved.skipped.join(', ')}. Проверьте его состав перед ручным добавлением долей.</p>}{moved.failed.length>0&&<ul role="alert">{moved.failed.map(item=><li key={item.lot}>{item.lot}: {item.message}</li>)}</ul>}</>}
  {move.error&&<ErrorState error={move.error}/>}<Button disabled={move.isPending||!!moved&&!moved.failed.length} onClick={async()=>{if(transferLock.current)return;transferLock.current=true;try{await move.mutateAsync()}catch{/* Keep the failed transfer visible. */}finally{transferLock.current=false}}}>{move.isPending?'Перенос долей…':moved?.failed.length?'Повторить для оставшихся':'Внести доли в черновики'}</Button>
  {moved?.failed.length?<p className={moduleStyles.muted}>Повтор проверит уже сохранённые партии и продолжит перенос без повторного добавления расходов.</p>:null}</div>;
 return <GuardedForm draft={{v,picked,weights}} busy={count.isPending||save.isPending} error={save.error} reviewHref="/finance/lot-costs" className={moduleStyles.form} onSubmit={e=>{e.preventDefault();if(!ready)return;if(preview){const payload=attempt??{...body(),preview_hash:preview.preview_hash,idempotency_key:key};setAttempt(payload);return save.mutateAsync(payload)}else return count.mutateAsync();}}>
  <fieldset disabled={count.isPending||save.isPending||!!attempt} className={moduleStyles.form}>
  <fieldset className={own.part}><legend>Партии в счёте · выбрано {chosen.length}</legend>
   {observedLots.length<2?<p>Нужно хотя бы две принятые партии.</p>:observedLots.map(l=><div key={l.receipt_id}><label className={moduleStyles.check}><input type="checkbox" checked={picked.includes(l.receipt_id)} onChange={change((e:{target:{checked:boolean}})=>setPicked(e.target.checked?[...picked,l.receipt_id]:picked.filter(x=>x!==l.receipt_id)))}/>
    <span>{l.sku_name} · партия {l.lot} · {l.received} шт.{l.existing_cost_id?' · расчёт уже есть':''}</span></label>
    {weight&&picked.includes(l.receipt_id)&&<label>Масса партии {l.lot}, кг<input inputMode="decimal" value={weights[l.receipt_id]??''} onChange={change((e:{target:{value:string}})=>setWeights({...weights,[l.receipt_id]:e.target.value}))}/></label>}</div>)}
   {weight&&<label>Откуда масса<input value={v.weightSource} onChange={change((e:{target:{value:string}})=>setV({...v,weightSource:e.target.value}))} maxLength={500} placeholder="Например: накладная ТК 5531"/></label>}</fieldset>
  <fieldset className={own.part}><legend>Расходы по счёту</legend>{v.charges.map((c,i)=><div key={c.charge_id} className={own.dev}><div className={styles.three}>
   <Select label="Статья" value={c.kind} onChange={e=>setCharge({i,c:{kind:e.target.value as Charge['kind']}})}>{Object.entries(KIND).map(([k,n])=><option key={k} value={k}>{n}</option>)}</Select>
   <label>Сумма, ₽<input inputMode="decimal" value={c.amount} onChange={e=>setCharge({i,c:{amount:e.target.value}})}/></label>
   <Select label="Как делить" value={c.method} onChange={e=>setCharge({i,c:{method:e.target.value as Method}})}>{Object.entries(METHOD).map(([k,n])=><option key={k} value={k}>{n}</option>)}</Select></div>
   <label>Документ<input value={c.source_ref} onChange={e=>setCharge({i,c:{source_ref:e.target.value}})} maxLength={500} placeholder="Счёт ТК, ДТ"/></label>
   {v.charges.length>1&&<Button type="button" variant="secondary" onClick={change(()=>setV({...v,charges:v.charges.filter((_,j)=>j!==i)}))}>Убрать</Button>}</div>)}
   {v.charges.length<50&&<Button type="button" variant="secondary" onClick={change(()=>setV({...v,charges:[...v.charges,{charge_id:'c'+(Math.max(...v.charges.map(c=>Number(c.charge_id.slice(1))))+1),kind:'duty',method:'purchase_value',amount:'',source_ref:''}]}))}>Добавить расход</Button>}</fieldset>
  <div className={styles.pair}><label>Откуда закупочные цены<input value={v.source} onChange={change((e:{target:{value:string}})=>setV({...v,source:e.target.value}))} maxLength={500} placeholder="Например: счета поставщиков по заказам"/></label>
   <DateInput label="Дата расчёта" max={today} value={v.on} onChange={change((e:{target:{value:string}})=>setV({...v,on:e.target.value}))}/></div>
  <p className="fat-muted">По количеству — поровну на каждую принятую штуку, включая брак; по закупочной стоимости — дороже партия, больше доля (так обычно делят пошлину); по массе — для доставки тяжёлых партий. Копейки, которые не делятся, достаются партиям с наибольшим остатком.</p>
  {preview&&<div className={own.part} aria-label="Доли партий"><ul className={list.list}>{preview.result.lots.map(r=><li key={r.receipt_id} className={list.item}><div className={list.body}>
    <div className={list.head}><strong>{name[r.receipt_id]?.sku_name} · партия {name[r.receipt_id]?.lot}</strong></div>
    <small className={own.counts}><span>Доля расходов <b>{rub(r.additional_cost)}</b></span><span>Себестоимость <b>{rub(r.unit_calculation.unit_cost_rounded)}</b> за шт.</span><span>всего {rub(r.total_cost)}</span></small></div></li>)}</ul>
   <p className={own.counts}><span>Расходы <b>{rub(preview.result.totals.additional_cost)}</b></span><span>Закупка {rub(preview.result.totals.purchase_cost)}</span></p>
   {preview.possible_double_sourcing&&<p className={own.warn}>У части партий уже есть расчёт себестоимости. Проверьте, что этот счёт не внесён в них раньше.</p>}</div>}
  </fieldset>
  {(count.error||save.error)&&<ErrorState error={count.error??save.error}/>}
  {attempt&&save.error&&<p className={moduleStyles.muted}>Повтор отправляет неизменённый расчёт с тем же ключом. При конфликте версии закройте окно и обновите список партий перед новым расчётом.</p>}
  <Button type="submit" disabled={!ready||count.isPending||save.isPending}>{count.isPending?'Расчёт…':save.isPending?'Сохранение…':save.error?'Повторить сохранение':preview?'Сохранить расчёт':'Рассчитать доли'}</Button></GuardedForm>;}
/** Shared bills recorded earlier. */
export function SplitHistory({write=false,done=()=>{}}:{write?:boolean;done?:()=>void}={}){const [selected,setSelected]=useState<string|null>(null);const q=useQuery({queryKey:['lot-allocations'],queryFn:()=>api<{items:Saved[]}>('/lot-allocations?limit=10')});
 if(q.error&&!q.data)return <section className={moduleStyles.panel} data-help-anchor><HelpHeading as="h2" help={{id:'finance-lot-split.62cce3af'}}>Общие счета</HelpHeading><ErrorState error={q.error} retry={()=>{void q.refetch()}}/></section>;
 if(!q.data?.items.length)return null;
 return <section className={moduleStyles.panel} data-ui="panel" data-help-anchor><HelpHeading as="h2" help={{id:'finance-lot-split.62cce3af'}}>Общие счета</HelpHeading><p className={moduleStyles.muted}>Последние 10 распределений. Откройте счёт, чтобы проверить доли или продолжить перенос в черновики.</p><ul className={moduleStyles.breakdown}>{q.data.items.map(item=><li key={item.id}><span>{new Date(item.effective_on+'T12:00:00').toLocaleDateString('ru-RU')} · {rub(item.totals.additional_cost)}<small>Партий: {item.receipt_count} · статей: {item.charge_count}</small></span><Button size="small" variant="secondary" onClick={()=>setSelected(item.id)}>Открыть счёт</Button></li>)}</ul><Dialog open={!!selected} onOpenChange={open=>{if(!open)setSelected(null)}} title="Распределение общего счёта">{selected&&<SavedSplit identity={selected} write={write} done={done}/>}</Dialog></section>;}
function SavedSplit({identity,write,done}:{identity:string;write:boolean;done:()=>void}){
 const [outcome,setOutcome]=useState<Transfer|null>(null);const transferAbort=useRef<AbortController|null>(null),transferLock=useRef(false);
 useEffect(()=>()=>transferAbort.current?.abort(),[]);
 const q=useQuery({queryKey:['lot-allocation',identity],queryFn:()=>api<{id:string;effective_on:string;base_cost_source:string;bases:Basis[];result:Result;basis_current:{all_current:boolean}}>('/lot-allocations/'+identity)});
 const move=useMutation({mutationFn:()=>{const row=q.data!,controller=new AbortController();transferAbort.current=controller;return transferSplit(row.bases,row.result,row.id,row.effective_on,row.base_cost_source,controller.signal)},onSuccess:result=>{setOutcome(result);done()}});
 useFormGuard(null,move.isPending,true);
 if(q.isPending)return <Skeleton/>;
 if(q.error||!q.data)return <ErrorState error={q.error} retry={()=>{void q.refetch()}}/>;
 const row=q.data,names=Object.fromEntries(row.bases.map(b=>[b.receipt_id,b]));
 return <div className={moduleStyles.form}><p className={moduleStyles.muted}>{row.effective_on} · закупка: {row.base_cost_source}</p><ul className={moduleStyles.breakdown}>{row.result.lots.map(lot=><li key={lot.receipt_id}><span>{names[lot.receipt_id]?.sku_name}<small>Партия {names[lot.receipt_id]?.lot} · себестоимость {rub(lot.unit_calculation.unit_cost_rounded)} / шт.</small></span><b>{rub(lot.additional_cost)}</b></li>)}</ul><p>Распределено расходов: <b>{rub(row.result.totals.additional_cost)}</b></p>
  {!row.basis_current.all_current&&<p className={moduleStyles.notice} data-tone="warning">База партий изменилась. Исторические доли доступны для просмотра; создайте новый расчёт по актуальной приёмке.</p>}
  {outcome&&<><p role="status">Доли внесены в партии: {outcome.made.join(', ')||'нет'}.</p>{outcome.skipped.length>0&&<p className={moduleStyles.muted}>Расчёт уже существует: {outcome.skipped.join(', ')}. Состав не изменён.</p>}{outcome.failed.length>0&&<ul role="alert">{outcome.failed.map(item=><li key={item.lot}>{item.lot}: {item.message}</li>)}</ul>}</>}
  {move.error&&<ErrorState error={move.error}/>}<p className={moduleStyles.muted}>Перенос создаёт черновики только для партий без расчёта. Перед повтором проверяются уже сохранённые доли этого счёта.</p>{write&&row.basis_current.all_current&&<Button disabled={move.isPending||!!outcome&&!outcome.failed.length} onClick={async()=>{if(transferLock.current)return;transferLock.current=true;try{await move.mutateAsync()}catch{/* Keep the failed transfer visible. */}finally{transferLock.current=false}}}>{move.isPending?'Перенос долей…':outcome?.failed.length?'Повторить для оставшихся':'Внести доли в черновики'}</Button>}
 </div>;
}
