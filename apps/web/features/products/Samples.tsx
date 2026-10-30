'use client';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput} from '../../ui';
import {ReasonForm,type Ask} from './Pipeline';
import list from './Pipeline.module.css';
import styles from './Samples.module.css';
import {ProductScope} from './ProductScope';
type Score={criterion:string;score:number;comment:string};
type Sample={id:string;version:number;status:string;stage:string;next:string;action:'ship'|'receive'|'evaluate'|'decide'|null;sku_id:string;sku_name:string;sku_code:string;supplier_name:string;
 assignee_name:string|null;quantity:number;due_on:string;late:boolean;tracking:string;criteria:string[];note:string;scores:Score[];average:number|null;summary:string;decision:string};
type Option={id:string;name:string;code?:string;draft?:boolean};
type Data={items:Sample[];products:Option[];suppliers:Option[];product:Option|null;can:{request:boolean;decide:boolean}};
const OPEN=['requested','shipped','received','evaluated'];
const VIEWS=[['open','В работе'],['accepted','Приняты'],['rejected','Отклонены'],['all','Все']] as const;
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={requested:'neutral',shipped:'neutral',received:'warning',evaluated:'warning',accepted:'success',rejected:'error'};
export const CRITERIA='Вкус и аромат\nВнешний вид и упаковка\nСостав соответствует спецификации';
const date=(x:string)=>new Date(x+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
/** Criteria from a textarea: one per line, trimmed, no blanks or repeats. */
export function criteria(text:string){const seen=new Set<string>();return text.split('\n').map(x=>x.trim()).filter(x=>{const k=x.toLowerCase();if(!x||seen.has(k))return false;seen.add(k);return true;});}
/** Supplier samples: each at its stage, with the next step for whoever may take it. */
export function Samples(){const params=useSearchParams(),sku=params.get('sku')??'';return <SamplesWorkspace key={sku||'all'} sku={sku}/>;}
function SamplesWorkspace({sku}:{sku:string}){const client=useQueryClient();const [view,setView]=useState('open'),[search,setSearch]=useState('');const [request,setRequest]=useState(false);
 const [ship,setShip]=useState<Sample|null>(null);const [evaluate,setEvaluate]=useState<Sample|null>(null);const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['samples',sku],queryFn:()=>api<Data>('/v2/products/samples'+(sku?'?sku_id='+encodeURIComponent(sku):''))});
 const refresh=()=>{void client.invalidateQueries({queryKey:['samples']});void client.invalidateQueries({queryKey:['pipeline']});};
 const act=useMutation({mutationFn:(run:()=>Promise<unknown>)=>run(),onSettled:refresh});
 const header=<EntityHeader title="Образцы" description="Образцы от поставщиков: запрос, доставка, оценка по критериям и решение" action={query.data?.can.request?<Button onClick={()=>setRequest(true)}>Запросить образец</Button>:undefined}/>;
 if(query.isPending)return <>{header}{sku&&<ProductScope sku={sku}/>}<Skeleton/></>;
 if(!query.data)return <>{header}{sku&&<ProductScope sku={sku}/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,count=(v:string)=>d.items.filter(i=>v==='all'||(v==='open'?OPEN.includes(i.status):i.status===v)).length;
 const shown=d.items.filter(i=>view==='all'||(view==='open'?OPEN.includes(i.status):i.status===view)).filter(i=>textMatches(search,i.sku_name,i.sku_code,i.supplier_name,i.assignee_name,i.tracking,i.note,i.summary));
 const decide=(s:Sample,action:string,reason:string)=>api('/samples/'+s.id+'/decision','POST',{version:s.version,action,reason});
 const buttons=(s:Sample)=>{
  if(s.action==='ship')return <Button variant="secondary" onClick={()=>setShip(s)}>Отправлен</Button>;
  if(s.action==='receive')return <Button variant="secondary" disabled={act.isPending} onClick={()=>act.mutate(()=>api('/samples/'+s.id+'/progress','PATCH',{version:s.version,action:'received',tracking:''}))}>Получен</Button>;
  if(s.action==='evaluate')return <Button variant="secondary" onClick={()=>setEvaluate(s)}>Оценить</Button>;
  if(s.action==='decide')return <><Button variant="secondary" onClick={()=>setAsk({title:'Принять образец',label:'Почему подходит',submit:'Принять',run:r=>decide(s,'accepted',r)})}>Принять</Button>
   <Button variant="secondary" onClick={()=>setAsk({title:'Отклонить образец',label:'Почему не подходит',submit:'Отклонить',run:r=>decide(s,'rejected',r)})}>Отклонить</Button></>;
  return null;};
 return <>{header}{sku&&<ProductScope sku={sku}/>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {d.product&&<p className={styles.scope}>Образцы товара <Link className="fat-link" href={'/products/'+d.product.id}>{d.product.name}</Link> · <Link className="fat-link" href="/products/samples">все образцы</Link></p>}
  {!!d.items.length&&<ListToolbar label="Поиск образца" placeholder="Товар, поставщик или трек-номер" search={search} onSearch={setSearch} view={view} onView={setView} views={VIEWS.map(([key,title])=>[key,title,count(key)])} shown={shown.length} total={d.items.length} initialView="open" reset={()=>{setSearch('');setView('open')}}/>}
  {act.error&&<ErrorState error={act.error}/>}
  {shown.length?<ul className={list.list}>{shown.map(s=><li key={s.id} className={list.item}>
   <div className={list.body}>
    <div className={list.head}><strong>{s.sku_name}</strong><span className={list.state} data-tone={TONE[s.status]??'neutral'}>{s.stage}</span></div>
    <small className={list.meta}><span>{s.sku_code}</span><span>Поставщик: {s.supplier_name}</span><span>{s.quantity} шт.</span>
     <span className={s.late?styles.late:undefined}>{OPEN.slice(0,3).includes(s.status)?(s.late?'Просрочен: ждали к '+date(s.due_on):'Ждём к '+date(s.due_on)):'Срок был '+date(s.due_on)}</span>
     {s.tracking&&<span>Трек: {s.tracking}</span>}{s.assignee_name&&<span>Ведёт: {s.assignee_name}</span>}</small>
    {s.scores.length?<details className={styles.scores}><summary>Оценка {s.average?.toLocaleString('ru-RU')} из 5 · {s.summary}</summary><ContextHelp help={{id:'sample.result'}}/><ul>{s.scores.map(x=><li key={x.criterion}><span>{x.criterion}</span><b>{x.score}</b><small>{x.comment}</small></li>)}</ul></details>
     :<small className={list.meta}><span>Критерии: {s.criteria.join(', ')}</span></small>}
    {s.decision&&<p className={styles.line}>Решение: {s.decision}</p>}
    {s.next&&<p className={list.next}>Дальше: {s.next}</p>}
   </div>
   <div className={list.actions}>{buttons(s)}</div>
  </li>)}</ul>:<EmptyState title={d.items.length?'Образцов по этому фильтру нет':'Образцов пока нет'} action={d.items.length?<Button variant="secondary" onClick={()=>{setSearch('');setView('all')}}>Показать все образцы</Button>:d.can.request?<Button onClick={()=>setRequest(true)}>Запросить первый образец</Button>:undefined} description={d.items.length?'Посмотрите другие вкладки.':'Образец запрашивают у поставщика до запуска новинки: что проверить при получении, сколько штук и к какому сроку.'}/>}
  <Dialog open={request} onOpenChange={setRequest} title="Запросить образец">{request&&<RequestForm data={d} sku={sku} done={()=>{setRequest(false);setView('open');refresh();}}/>}</Dialog>
  <Dialog open={!!ship} onOpenChange={open=>{if(!open)setShip(null);}} title="Образец отправлен">{ship&&<ShipForm sample={ship} done={()=>{setShip(null);refresh();}}/>}</Dialog>
  <Dialog open={!!evaluate} onOpenChange={open=>{if(!open)setEvaluate(null);}} title="Оценить образец">{evaluate&&<EvaluateForm sample={evaluate} done={()=>{setEvaluate(null);refresh();}}/>}</Dialog>
  <Dialog open={!!ask} onOpenChange={open=>{if(!open)setAsk(null);}} title={ask?.title??''}>{ask&&<ReasonForm ask={ask} done={()=>{setAsk(null);refresh();}}/>}</Dialog>
 </>;}
function RequestForm({data,sku,done}:{data:Data;sku:string;done:()=>void}){const [today]=useState(()=>new Date().toISOString().slice(0,10));
 const [v,setV]=useState(()=>({sku_id:sku||'',supplier_id:'',quantity:'2',due_on:new Date(Date.now()+14*864e5).toISOString().slice(0,10),criteria:CRITERIA,note:''}));
 const [product,setProduct]=useState<CatalogValue|null>(null),[productValid,setProductValid]=useState(true);
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});const items=criteria(v.criteria),criteriaBad=!items.length||items.length>20||items.some(x=>x.length<3||x.length>200);
 const valid=!!v.sku_id&&!!v.supplier_id&&!criteriaBad&&Number.isInteger(Number(v.quantity))&&Number(v.quantity)>=1&&Number(v.quantity)<=10000&&v.due_on>=today&&(sku?data.products.some(p=>p.id===sku):productValid);
 const identity=useRequestIdentity();
 const payload=()=>identity({sku_id:v.sku_id,supplier_id:v.supplier_id,quantity:Number(v.quantity),due_on:v.due_on,criteria:items,note:v.note.trim()},'request_key');
 const frozen=useRef<ReturnType<typeof payload>|null>(null);
 const save=useMutation({mutationFn:()=>{const body=frozen.current??payload();frozen.current=body;return api('/samples','POST',body)},onSuccess:done,onError:error=>{const status=(error as {status?:number}).status;if(status&&status<500&&status!==408)frozen.current=null}});
 const status=(save.error as {status?:number}|null)?.status,uncertain=!!save.error&&(!status||status===408||status>=500);
 if(!data.suppliers.length)return <p>Сначала заведите поставщика: <Link className="fat-link" href="/supply/suppliers">Поставщики</Link>.</p>;
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} uncertainResult={uncertain} reviewHref={"/products/samples"} onSubmit={e=>{e.preventDefault();if(valid||uncertain)return save.mutateAsync();}}><fieldset disabled={uncertain} className={styles.fields}>
  <p className="fat-muted">Явно выберите товар и поставщика. Заявка сохраняется только после нажатия «Запросить».</p>{sku?<p>Товар: {data.products.find(p=>p.id===sku)?.name??'Товар недоступен — проверьте каталог'}</p>:<CatalogField label="Товар образца" value={product} onValidityChange={setProductValid} onChange={p=>{setProduct(p);setV({...v,sku_id:p?.id??''})}}/>}
  <Select label="Поставщик" value={v.supplier_id} onChange={set('supplier_id')} required><option value="">Выберите поставщика</option>{data.suppliers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</Select>
  <div className={styles.pair}><label>Сколько штук<input type="number" min={1} max={10000} value={v.quantity} onChange={set('quantity')} required/></label>
   <DateInput label="Ждём к" min={today} value={v.due_on} onChange={set('due_on')} required/></div>
  <HelpField help={{id:'sample.result'}}>Что проверить при получении — по строке на критерий<textarea rows={4} value={v.criteria} onChange={set('criteria')} required/></HelpField>
  <label>Комментарий для закупщика<textarea rows={2} value={v.note} maxLength={4000} onChange={set('note')}/></label>
  <p className="fat-muted">Закупщик получит задачу запросить образец. Критерии фиксируются: по ним же образец оценят после получения.</p>
  {criteriaBad&&<p className="fat-muted">Нужно от 1 до 20 критериев по 3–200 символов.</p>}{save.error&&<ErrorState error={save.error}/>}</fieldset>{uncertain&&<p role="status">Сервер мог сохранить заявку. Поля заблокированы, повтор отправляет тот же запрос и ключ.</p>}<Button type="submit" disabled={save.isPending||!valid&&!uncertain}>{uncertain?'Повторить запрос образца':'Запросить'}</Button></GuardedForm>;}
function ShipForm({sample,done}:{sample:Sample;done:()=>void}){const [tracking,setTracking]=useState('');
 const save=useMutation({mutationFn:()=>api('/samples/'+sample.id+'/progress','PATCH',{version:sample.version,action:'shipped',tracking:tracking.trim()}),onSuccess:done});
 return <GuardedForm draft={tracking} busy={save.isPending} error={save.error} reviewHref={"/products/samples?sku="+sample.sku_id} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}><label>Трек-номер или как отследить<input value={tracking} maxLength={200} onChange={e=>setTracking(e.target.value)} placeholder="Например: СДЭК 1234567890" required/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||tracking.trim().length<3}>Сохранить</Button></GuardedForm>;}
function EvaluateForm({sample,done}:{sample:Sample;done:()=>void}){const [scores,setScores]=useState(sample.criteria.map(criterion=>({criterion,score:sample.scores.find(x=>x.criterion===criterion)?.score.toString()??'',comment:sample.scores.find(x=>x.criterion===criterion)?.comment??''})));const [reason,setReason]=useState('');
 const save=useMutation({mutationFn:()=>api('/samples/'+sample.id+'/evaluation','POST',{version:sample.version,reason:reason.trim(),scores:scores.map(s=>({...s,score:Number(s.score),comment:s.comment.trim()}))}),onSuccess:done});
 const ready=reason.trim().length>=3&&scores.length>0&&scores.every(s=>s.score!==''&&Number.isInteger(Number(s.score))&&Number(s.score)>=1&&Number(s.score)<=5&&s.comment.trim().length>=3);
 return <GuardedForm draft={{scores,reason}} busy={save.isPending} error={save.error} reviewHref={"/products/samples?sku="+sample.sku_id} onSubmit={e=>{e.preventDefault();if(ready)return save.mutateAsync();}}><p className="fat-muted">{sample.sku_name} · {sample.supplier_name}. Оценка от 1 до 5 и что заметили — по каждому критерию.</p>
  {scores.map((s,i)=><fieldset key={s.criterion} className={styles.criterion}><legend>{s.criterion}</legend>
   <Select help={{id:'sample.result'}} label="Оценка" required value={s.score} onChange={e=>setScores(scores.map((x,j)=>j===i?{...x,score:e.target.value}:x))}><option value="">Выберите оценку</option>{[5,4,3,2,1].map(n=><option key={n} value={n}>{n}</option>)}</Select>
   <label>Что заметили<input value={s.comment} maxLength={2000} onChange={e=>setScores(scores.map((x,j)=>j===i?{...x,comment:e.target.value}:x))} required/></label></fieldset>)}
  <HelpField help={{id:'sample.result'}}>Итог для продакта<textarea rows={2} value={reason} maxLength={2000} onChange={e=>setReason(e.target.value)} required/></HelpField>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!ready}>Сохранить оценку</Button></GuardedForm>;}

import {ContextHelp,HelpField} from '../../ui/ContextHelp';
