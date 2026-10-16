'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {ReasonForm,type Ask} from './Pipeline';
import list from './Pipeline.module.css';
import styles from './Ideas.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Factor={key:string;label:string;weight:number;value:string;points:string};
type Idea={id:string;title:string;concept:string;status:string;status_label:string;reason:string;version:number;price:string;cost:string;fees_pct:string;min_margin_pct:string;
 margin:string;profit:string;margin_ok:boolean;score:string;factors:Factor[];launch:string|null;sku_id:string|null;rejected_before:number};
type Data={items:Idea[];factors:{key:string;label:string;weight:number}[];can:{edit:boolean;decide:boolean}};
const STATUSES=[['draft','Черновики'],['committee','На комитете'],['approved','Утверждены'],['rejected','Отклонены']] as const;
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={draft:'neutral',committee:'warning',approved:'success',rejected:'error'};
const n=(x:string|number)=>Number(x).toLocaleString('ru-RU',{maximumFractionDigits:2});
const decimal=(x:string)=>x.replace(/\s/g,'').replace(',','.');
/** Margin after the marketplace fee, in percent of the price; null when the price is not a positive number. */
export function margin(price:string,cost:string,fees:string){const p=Number(decimal(price)),c=Number(decimal(cost)),f=Number(decimal(fees));
 if(!(p>0)||!(c>=0)||!(f>=0))return null;return Math.round((p-c-p*f/100)/p*10000)/100;}
/** Score from factor marks on a 0–10 scale and their weights, the same sum the server keeps. */
export function score(marks:Record<string,number>,weights:{key:string;weight:number}[]){return Math.round(weights.reduce((sum,w)=>sum+(marks[w.key]??0)/10*w.weight,0)*100)/100;}
/** Ideas registry: the score of every idea by factor, economics and the committee decision. */
export function Ideas(){const client=useQueryClient();const [status,setStatus]=useState('');const [q,setQ]=useState('');const [edit,setEdit]=useState<Idea|null>(null);const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['ideas-registry'],queryFn:()=>api<Data>('/v2/products/ideas')});
 const refresh=()=>{void client.invalidateQueries({queryKey:['ideas-registry']});void client.invalidateQueries({queryKey:['pipeline']});};
 const act=useMutation({mutationFn:(run:()=>Promise<unknown>)=>run(),onSettled:refresh});
 const header=<EntityHeader title="Идеи" description="Оценка каждой идеи по факторам, экономика и решение комитета" action={<Link className="fat-button fat-button-secondary" href="/products/new">Новинки по стадиям</Link>}/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,needle=q.trim().toLowerCase();
 const shown=d.items.filter(i=>(!status||i.status===status)&&(!needle||(i.title+' '+i.concept).toLowerCase().includes(needle)));
 const decide=(i:Idea,action:string,reason='')=>api('/ideas/'+i.id,'PATCH',{version:i.version,action,reason});
 const buttons=(i:Idea)=>{
  if(i.status==='draft'&&d.can.edit)return <><Button variant="secondary" onClick={()=>setEdit(i)}>Пересчитать</Button>
   <Button variant="secondary" disabled={act.isPending||!i.margin_ok} title={i.margin_ok?undefined:'Маржа ниже порога'} onClick={()=>act.mutate(()=>decide(i,'submit'))}>На комитет</Button></>;
  if(i.status==='committee'&&d.can.decide)return <><Button variant="secondary" onClick={()=>setAsk({title:'Утвердить идею',label:'Комментарий',submit:'Утвердить',value:'Берём в работу',run:r=>decide(i,'approve',r)})}>Утвердить</Button>
   <Button variant="secondary" onClick={()=>setAsk({title:'Отклонить идею',label:'Почему отклоняем',submit:'Отклонить',run:r=>decide(i,'reject',r)})}>Отклонить</Button></>;
  if(i.status==='approved')return i.sku_id?<Link className="fat-button fat-button-secondary" href={'/products/'+i.sku_id}>Карточка товара</Link>:<Link className="fat-button fat-button-secondary" href="/products/new">К запуску</Link>;
  return null;};
 return <>{header}<SectionTabs/>
  <div className={styles.filters}>
   <div className="fat-chips" role="group" aria-label="Статус идеи"><button className="fat-control" aria-pressed={!status} onClick={()=>setStatus('')}>Все · {d.items.length}</button>
    {STATUSES.map(([k,label])=><button className="fat-control" key={k} aria-pressed={status===k} onClick={()=>setStatus(k)}>{label} · {d.items.filter(i=>i.status===k).length}</button>)}</div>
   <label className={styles.search}><input type="search" aria-label="Поиск по идеям" value={q} maxLength={120} placeholder="Поиск по названию и концепции" onChange={e=>setQ(e.target.value)}/></label>
  </div>
  <p className="fat-muted">Оценка — сумма введённых командой баллов по факторам с весами, от −20 до 100. Рыночные данные в неё не входят.</p>
  {act.error&&<ErrorState error={act.error}/>}
  {shown.length?<ul className={list.list}>{shown.map(i=><li key={i.id} className={list.item}>
   <div className={list.body}>
    <div className={list.head}><strong>{i.title}</strong><Badge tone={TONE[i.status]??'neutral'}>{i.status_label}</Badge><span className={styles.score}>Оценка {n(i.score)}</span></div>
    <p className={list.concept}>{i.concept}</p>
    <small className={list.meta}><span>Цена {n(i.price)} ₽</span><span>Себестоимость {n(i.cost)} ₽</span><span>Комиссия {n(i.fees_pct)} %</span>
     <span className={i.margin_ok?undefined:styles.low}>Маржа {i.margin} % {i.margin_ok?'':`(порог ${n(i.min_margin_pct)} %)`}</span><span>Прибыль с единицы {i.profit} ₽</span></small>
    {i.status==='rejected'&&i.reason&&<p className={styles.reason}>Причина отказа: {i.reason}</p>}
    {i.launch&&<p className={styles.reason}>Запуск: {i.launch}</p>}
    {i.rejected_before>0&&<p className={styles.warn}>Идею с таким названием уже отклоняли{i.rejected_before>1?` (${i.rejected_before} раза)`:''} — посмотрите причину в отклонённых.</p>}
    <details className={styles.factors}><summary>Из чего оценка</summary><ul>{i.factors.map(f=><li key={f.key}><span>{f.label}</span>
     <meter min={0} max={1} value={Number(f.value)} aria-label={f.label}/><small>{n(Number(f.value)*10)} из 10 · {Number(f.points)>0?'+':''}{n(f.points)}</small></li>)}</ul></details>
   </div>
   <div className={list.actions}>{buttons(i)}</div>
  </li>)}</ul>:<EmptyState title={d.items.length?'Ничего не найдено':'Идей пока нет'} description={d.items.length?'Измените поиск или статус.':'Новую идею можно завести на экране «Новинки».'}/>}
  <Dialog open={!!edit} onOpenChange={open=>{if(!open)setEdit(null);}} title="Пересчитать идею">{edit&&<EditForm idea={edit} weights={d.factors} done={()=>{setEdit(null);refresh();}}/>}</Dialog>
  <Dialog open={!!ask} onOpenChange={open=>{if(!open)setAsk(null);}} title={ask?.title??''}>{ask&&<ReasonForm ask={ask} done={()=>{setAsk(null);refresh();}}/>}</Dialog>
 </>;}
function EditForm({idea,weights,done}:{idea:Idea;weights:Data['factors'];done:()=>void}){
 const [v,setV]=useState({title:idea.title,concept:idea.concept,price:idea.price,cost:idea.cost,fees:idea.fees_pct,min:idea.min_margin_pct});
 const [marks,setMarks]=useState<Record<string,number>>(Object.fromEntries(idea.factors.map(f=>[f.key,Math.round(Number(f.value)*10)])));
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const m=margin(v.price,v.cost,v.fees),min=Number(decimal(v.min));
 const save=useMutation({mutationFn:()=>api('/v2/products/ideas/'+idea.id,'PUT',{version:idea.version,title:v.title.trim(),concept:v.concept.trim(),price:decimal(v.price),cost:decimal(v.cost),
  fees_pct:decimal(v.fees),min_margin_pct:decimal(v.min),components:Object.fromEntries(Object.entries(marks).map(([k,x])=>[k,String(x/10)]))}),onSuccess:done});
 return <form className={styles.form} onSubmit={e=>{e.preventDefault();save.mutate();}}>
  <label>Название<input value={v.title} onChange={set('title')} required minLength={3} maxLength={200}/></label>
  <label>Концепция<textarea rows={3} value={v.concept} onChange={set('concept')} required minLength={3} maxLength={4000}/></label>
  <div className={styles.pair}><label>Цена, ₽<input inputMode="decimal" value={v.price} onChange={set('price')} required/></label><label>Себестоимость, ₽<input inputMode="decimal" value={v.cost} onChange={set('cost')} required/></label></div>
  <div className={styles.pair}><label>Комиссия площадки, %<input inputMode="decimal" value={v.fees} onChange={set('fees')} required/></label><label>Порог маржи, %<input inputMode="decimal" value={v.min} onChange={set('min')} required/></label></div>
  <p className={m!==null&&m>=min?styles.ok:styles.low} role="status">{m===null?'Введите цену, себестоимость и комиссию':`Маржа ${n(m)} % — ${m>=min?'можно отправлять на комитет':'ниже порога, на комитет не пройдёт'}`}</p>
  <fieldset className={styles.marks}><legend>Оценка факторов, от 0 до 10</legend>{weights.map(w=><label key={w.key}><span>{w.label}<small>{w.weight>0?'вес '+w.weight:'вычитает до '+(-w.weight)}</small></span>
   <select value={marks[w.key]??0} onChange={e=>setMarks({...marks,[w.key]:Number(e.target.value)})}>{Array.from({length:11},(_,x)=><option key={x} value={x}>{x}</option>)}</select></label>)}</fieldset>
  <p className="fat-muted">Итоговая оценка: {n(score(marks,weights))}</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Сохранить</Button></form>;}
