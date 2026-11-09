'use client';

import {ProductGuide} from './ProductGuide';
import {useRef,useState} from 'react';
import {useSearchParams} from 'next/navigation';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select} from '../../ui';
import {ReasonForm,IdeaForm,LaunchForm,type Ask} from './Pipeline';
import list from './Pipeline.module.css';
import styles from './Ideas.module.css';
import {useSession} from '../workspace/AppShell';
import {SearchInput} from '../../ui/SearchInput';
import {productWorkspaceScope} from './productWorkspace';
import ops from './ProductOperations.module.css';
import {ContextHelp} from '../../ui/ContextHelp';
type Factor={key:string;label:string;weight:number;value:string;points:string};
type Idea={id:string;title:string;concept:string;status:string;status_label:string;reason:string;version:number;price:string;cost:string;fees_pct:string;min_margin_pct:string;
 margin:string;profit:string;margin_ok:boolean;score:string;factors:Factor[];launch:string|null;sku_id:string|null;rejected_before:number;research?:{candidate_id:string;search_id:string;source_url:string;assessment_id:string;assessment?:{inputs:{unit:string;source_ref:string};result:{contribution:string|null;investment:string|null;payback_months:string|null;state:string}}}|null};
type Data={items:Idea[];factors:{key:string;label:string;weight:number}[];can:{edit:boolean;decide:boolean}};
const STATUSES=[['draft','Черновики'],['committee','На комитете'],['approved','Утверждены'],['rejected','Отклонены']] as const;
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={draft:'neutral',committee:'warning',approved:'success',rejected:'error'};
const n=(x:string|number)=>Number(x).toLocaleString('ru-RU',{maximumFractionDigits:2});
const decimal=(x:string)=>x.replace(/\s/g,'').replace(',','.');
/** Margin after the marketplace fee, in percent of the price; null when the price is not a positive number. */
export function margin(price:string,cost:string,fees:string){const p=Number(decimal(price)),c=Number(decimal(cost)),f=Number(decimal(fees));
 if(![p,c,f].every(Number.isFinite)||!(p>0)||!(c>=0)||!(f>=0)||f>100)return null;return Math.round((p-c-p*f/100)/p*10000)/100;}
/** Score from factor marks on a 0–10 scale and their weights, the same sum the server keeps. */
export function score(marks:Record<string,number>,weights:{key:string;weight:number}[]){return Math.round(weights.reduce((sum,w)=>sum+(marks[w.key]??0)/10*w.weight,0)*100)/100;}
/** Ideas registry: the score of every idea by factor, economics and the committee decision. */
export function Ideas(){const user=useSession();return <IdeasWorkspace key={productWorkspaceScope(user)}/>;}
function IdeasWorkspace(){const selectedIdea=useSearchParams().get('idea');const user=useSession(),pending=useRef(false),[sort,setSort]=useState('score');const client=useQueryClient();const [create,setCreate]=useState(false);const [launch,setLaunch]=useState<Idea|null>(null);const [status,setStatus]=useState('');const [q,setQ]=useState('');const [edit,setEdit]=useState<Idea|null>(null);const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['ideas-registry',productWorkspaceScope(user)],queryFn:()=>api<Data>('/v2/products/ideas')});
 const refresh=()=>{void client.invalidateQueries({queryKey:['ideas-registry']});void client.invalidateQueries({queryKey:['pipeline']});};
 const act=useMutation({mutationFn:(run:()=>Promise<unknown>)=>run(),onSettled:refresh});
 const perform=(run:()=>Promise<unknown>)=>{if(pending.current)return;pending.current=true;act.mutate(run,{onSettled:()=>{pending.current=false}})};
 const header=<EntityHeader title="Идеи" description="Оценка каждой идеи по факторам, экономика и решение комитета" action={query.data?.can.edit?<Button onClick={()=>setCreate(true)}>Добавить идею</Button>:undefined} menu={<><Link className="fat-button fat-button-ghost" href="/products/new">Новинки по стадиям</Link>{query.data?.can.decide&&<Link className="fat-button fat-button-ghost" href="/tasks/approvals">Согласования</Link>}</>}/>;
 if(query.isPending)return <>{header}<ProductGuide section="ideas"/><Skeleton/></>;
 if(!query.data)return <>{header}<ProductGuide section="ideas"/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,words=q.toLocaleLowerCase('ru').split(/\s+/).filter(Boolean);
 const shown=d.items.filter(i=>(!selectedIdea||i.id===selectedIdea)&&(!status||i.status===status)&&words.every(word=>(i.title+' '+i.concept).toLocaleLowerCase('ru').includes(word))).sort((a,b)=>sort==='margin'?Number(b.margin)-Number(a.margin):sort==='title'?a.title.localeCompare(b.title,'ru'):Number(b.score)-Number(a.score));
 const next=(i:Idea)=>i.status==='draft'?(i.margin_ok?'Проверьте оценки факторов и отправьте идею на комитет.':'Предварительная маржа ниже ориентира '+n(i.min_margin_pct)+' %. Обсудите расходы и риски на комитете.'):i.status==='committee'?'Ожидает решения комитета.':i.status==='approved'?(i.sku_id?'Товар создан — перейдите к его подготовке.':i.launch?'Продолжите работу с заявкой в новинках.':'Идея утверждена — подготовьте заявку на запуск.'):'Посмотрите причину отказа перед подготовкой новой идеи.';
 const decide=(i:Idea,action:string,reason='')=>api('/ideas/'+i.id,'PATCH',{version:i.version,action,reason});
 const buttons=(i:Idea)=>{
  if(i.status==='draft'&&d.can.edit)return <><Button variant="secondary" onClick={()=>setEdit(i)}>Пересчитать</Button>
   <Button variant="secondary" disabled={act.isPending} title={i.margin_ok?undefined:'Маржа ниже ориентира; решение принимает комитет'} onClick={()=>perform(()=>decide(i,'submit'))}>На комитет</Button></>;
  if(i.status==='committee'&&d.can.decide)return <><Button variant="secondary" onClick={()=>setAsk({title:'Утвердить идею',label:'Комментарий',submit:'Утвердить',value:'Берём в работу',run:r=>decide(i,'approve',r)})}>Утвердить</Button>
   <Button variant="secondary" onClick={()=>setAsk({title:'Отклонить идею',label:'Почему отклоняем',submit:'Отклонить',run:r=>decide(i,'reject',r)})}>Отклонить</Button></>;
  if(i.status==='approved')return i.sku_id&&user.permissions.includes('catalog.read')?null:i.launch?<Link className="fat-button fat-button-secondary" href="/products/new">Открыть заявку на запуск</Link>:user.permissions.includes('catalog.write')?<Button variant="secondary" onClick={()=>setLaunch(i)}>Создать заявку на запуск</Button>:null;
  return null;};
 return <>{header}{selectedIdea&&<Link href="/products/ideas">Все идеи</Link>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}<ProductGuide section="ideas"/>
  {!!d.items.length&&<><div className={styles.filters}>
   <div className="fat-chips" role="group" aria-label="Статус идеи"><button className="fat-control" aria-pressed={!status} onClick={()=>setStatus('')}>Все · {d.items.length}</button>
    {STATUSES.map(([k,label])=><button className="fat-control" key={k} aria-pressed={status===k} onClick={()=>setStatus(k)}>{label} · {d.items.filter(i=>i.status===k).length}</button>)}</div>
  </div><div className={ops.toolbar}><SearchInput type="search" label="Поиск по идеям" value={q} onValueChange={setQ} maxLength={120} placeholder="Название или концепция"/><Select label="Сортировка идей" value={sort} onChange={e=>setSort(e.target.value)}><option value="score">По оценке</option><option value="margin">По марже</option><option value="title">По названию</option></Select>{(q||status)&&<Button variant="secondary" onClick={()=>{setQ('');setStatus('')}}>Сбросить фильтры</Button>}</div><div className={ops.resultCount}><p>Показано {shown.length} из {d.items.length} · оценка — баллы команды по факторам с весами, от −20 до 100, без рыночных данных</p></div></>}
  {act.error&&<ErrorState error={act.error}/>}
  {shown.length?<ul className={ops.list+' '+ops.compact}>{shown.map(i=><li key={i.id} className={ops.item} data-ui="record-card">
   <div className={list.body}>
    <div className={ops.head}><div>{i.sku_id&&user.permissions.includes('catalog.read')?<Link className={list.title} href={'/products/'+i.sku_id}>{i.title}</Link>:<strong>{i.title}</strong>}<span className={list.state} data-tone={TONE[i.status]??'neutral'}>{i.status_label}</span></div><span className={ops.score}>Оценка {n(i.score)}</span></div>
    <p className={ops.concept}>{i.concept}</p>
    <dl className={ops.economics}><div><dt>Цена<ContextHelp help={{id:'products-ideas.367e2792'}}/></dt><dd>{n(i.price)} ₽</dd></div><div><dt>Себестоимость<ContextHelp help={{id:'products-ideas.24993fca'}}/></dt><dd>{n(i.cost)} ₽</dd></div><div><dt>Комиссия<ContextHelp help={{id:'products-ideas.ad692ce4'}}/></dt><dd>{n(i.fees_pct)} %</dd></div><div data-low={!i.margin_ok}><dt>Маржа · ориентир {n(i.min_margin_pct)} %<ContextHelp help={{id:'products-ideas.15ec06f7'}}/></dt><dd>{n(i.margin)} %</dd></div><div><dt>Предварительный вклад<ContextHelp help={{id:'products-ideas.c3f31765'}}/></dt><dd>{n(i.profit)} ₽</dd></div></dl>
    <p className={styles.warn}>Предварительная экономика: цена, себестоимость и комиссия. Остальные расходы проверяйте в подробном расчёте.</p>
    {i.research&&<details className={styles.factors}><summary>Исследование и основания выбора</summary><p><Link href={'/products/discovery?research='+encodeURIComponent(i.research.search_id)}>Открыть исследование</Link> · <a href={i.research.source_url} target="_blank" rel="noopener noreferrer">Источник</a></p>{i.research.assessment&&<><p>Снимок при передаче в идеи · {i.research.assessment.inputs.unit}. Вклад: {i.research.assessment.result.contribution??'неизвестен'} ₽; вложения: {i.research.assessment.result.investment??'неизвестны'} ₽; условная окупаемость: {i.research.assessment.result.payback_months??'неизвестна'} мес.</p><p>{i.research.assessment.inputs.source_ref}</p><p>Изменение предварительных сумм идеи не меняет этот сохранённый снимок. Актуальную экономику пересчитайте в исследовании.</p></>}</details>}
    {i.status==='rejected'&&i.reason&&<p className={styles.reason}>Причина отказа: {i.reason}</p>}
    {i.launch&&<p className={styles.reason}>Запуск: {i.launch}</p>}
    {i.rejected_before>0&&<p className={styles.warn}>Идею с таким названием уже отклоняли{i.rejected_before>1?` (${i.rejected_before} раза)`:''} — посмотрите причину в отклонённых.</p>}
    <details className={styles.factors+' '+ops.details}><summary>Из чего оценка</summary><ul>{i.factors.map(f=><li key={f.key}><span>{f.label}</span>
     <meter min={0} max={1} value={Number(f.value)} aria-label={f.label}/><small>{n(Number(f.value)*10)} из 10 · {Number(f.points)>0?'+':''}{n(f.points)}</small></li>)}</ul></details>
   </div>
   <div className={ops.footer}><p>{next(i)}</p><div className={ops.actions}>{buttons(i)}</div></div>
  </li>)}</ul>:<EmptyState title={d.items.length?'Ничего не найдено':'Идей пока нет'} description={d.items.length?'Измените поиск или статус.':'Опишите продукт, ожидаемую цену и себестоимость.'} action={d.items.length?<Button variant="secondary" onClick={()=>{setQ('');setStatus('')}}>Показать все идеи</Button>:d.can.edit?<Button onClick={()=>setCreate(true)}>Создать первую идею</Button>:undefined}/>}
  <Dialog open={create} onOpenChange={setCreate} title="Новая идея"><IdeaForm done={()=>{setCreate(false);refresh();}}/></Dialog>
  <Dialog open={!!launch} onOpenChange={open=>{if(!open)setLaunch(null);}} title="Заявка на запуск">{launch&&<LaunchForm idea={launch} done={()=>{setLaunch(null);refresh();}}/>}</Dialog>
  <Dialog open={!!edit} onOpenChange={open=>{if(!open)setEdit(null);}} title="Пересчитать идею">{edit&&<EditForm idea={edit} weights={d.factors} done={()=>{setEdit(null);refresh();}}/>}</Dialog>
  <Dialog open={!!ask} onOpenChange={open=>{if(!open)setAsk(null);}} title={ask?.title??''}>{ask&&<ReasonForm ask={ask} done={()=>{setAsk(null);refresh();}}/>}</Dialog>
 </>;}
function EditForm({idea,weights,done}:{idea:Idea;weights:Data['factors'];done:()=>void}){
 const [v,setV]=useState({title:idea.title,concept:idea.concept,price:idea.price,cost:idea.cost,fees:idea.fees_pct,min:idea.min_margin_pct});
 const [marks,setMarks]=useState<Record<string,number>>(Object.fromEntries(idea.factors.map(f=>[f.key,Math.round(Number(f.value)*10)])));
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const m=margin(v.price,v.cost,v.fees),min=Number(decimal(v.min)),valid=m!==null&&Number.isFinite(min)&&min>=0&&min<=100;
 const save=useMutation({mutationFn:()=>api('/v2/products/ideas/'+idea.id,'PUT',{version:idea.version,title:v.title.trim(),concept:v.concept.trim(),price:decimal(v.price),cost:decimal(v.cost),
  fees_pct:decimal(v.fees),min_margin_pct:decimal(v.min),components:Object.fromEntries(Object.entries(marks).map(([k,x])=>[k,String(x/10)]))}),onSuccess:done});
 return <GuardedForm draft={{v,marks}} busy={save.isPending} error={save.error} reviewHref="/products/ideas" className={styles.form} onSubmit={()=>{if(valid)return save.mutateAsync()}}>
  <fieldset className={styles.editFields} disabled={save.isPending}><label>Название<input value={v.title} onChange={set('title')} required minLength={3} maxLength={200}/></label>
  <label>Концепция<textarea rows={3} value={v.concept} onChange={set('concept')} required minLength={3} maxLength={4000}/></label>
  <div className={styles.pair}><label>Цена, ₽<input inputMode="decimal" value={v.price} onChange={set('price')} required/></label><label>Себестоимость, ₽<input inputMode="decimal" value={v.cost} onChange={set('cost')} required/></label></div>
  <div className={styles.pair}><label>Комиссия площадки, %<input inputMode="decimal" value={v.fees} onChange={set('fees')} required/></label><label>Ориентир маржи, %<input inputMode="decimal" value={v.min} onChange={set('min')} required/></label></div>
  <p className={m!==null&&m>=min?styles.ok:styles.low} role="status">{m===null?'Введите цену, себестоимость и комиссию':`Маржа ${n(m)} % — ${m>=min?'выше ориентира':'ниже ориентира; решение принимает комитет'}`}</p>
  <fieldset className={styles.marks}><legend>Оценка факторов, от 0 до 10</legend>{weights.map(w=><label key={w.key}><span>{w.label}<small>{w.weight>0?'вес '+w.weight:'вычитает до '+(-w.weight)}</small></span>
   <select value={marks[w.key]??0} onChange={e=>setMarks({...marks,[w.key]:Number(e.target.value)})}>{Array.from({length:11},(_,x)=><option key={x} value={x}>{x}</option>)}</select></label>)}</fieldset>
  <p className="fat-muted">Итоговая оценка: {n(score(marks,weights))}</p></fieldset>{!valid&&<p role="status" className={styles.low}>Укажите корректную цену, себестоимость и проценты от 0 до 100.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!valid}>Сохранить</Button></GuardedForm>;}
