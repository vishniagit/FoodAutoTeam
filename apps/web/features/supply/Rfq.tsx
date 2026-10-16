'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from './Suppliers.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Event={kind:string;label:string;at:string;source:string;note:string;unit_rub:string|null};
type Request={id:string;version:number;status:string;stage:string;next:string;supplier_id:string;supplier_name:string;blocked:boolean;sku_id:string;sku_name:string;sku_code:string;quantity:number;deadline_at:string;late:boolean;
 cycle:number;text:string;conditions:string;conditions_source:string;stale:boolean;supplier_version:number|null;sku_version:number|null;quotes:{id:string;label:string}[];history:Event[]};
type Data={items:Request[];statuses:{key:string;label:string;count:number}[];suppliers:{id:string;name:string;version:number;moq:number}[];products:{id:string;name:string;code:string;version:number}[];can:{write:boolean}};
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={waiting:'warning',responded:'success',cancelled:'error'};
const OPEN=['draft','waiting','responded'];
const when=(x:string)=>new Date(x).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'});
const key=()=>crypto.randomUUID();
/** A date picked in the form, as 18:00 Moscow time in ISO with the offset the API requires. */
export function deadline(day:string){return day+'T18:00:00+03:00';}
type Pending={request:Request;kind:'outgoing'|'incoming'|'close'|'cancel'};
const TITLES={outgoing:'Запрос отправлен',incoming:'Пришёл ответ',close:'Закрыть запрос',cancel:'Отменить запрос'};
/** Requests for quotes: the text to send, the deadline and what the supplier answered. */
export function Rfq(){const client=useQueryClient();const [view,setView]=useState('open');const [create,setCreate]=useState(false);const [text,setText]=useState<Request|null>(null);const [event,setEvent]=useState<Pending|null>(null);
 const query=useQuery({queryKey:['rfq'],queryFn:()=>api<Data>('/v2/supply/rfq')});
 const refresh=()=>{void client.invalidateQueries({queryKey:['rfq']});void client.invalidateQueries({queryKey:['suppliers']});};
 const act=useMutation({mutationFn:(run:()=>Promise<unknown>)=>run(),onSettled:refresh});
 const header=<EntityHeader title="Запросы КП" description="Запрос коммерческого предложения поставщику: текст, срок ответа и что ответили" action={query.data?.can.write?<Button onClick={()=>setCreate(true)}>Новый запрос</Button>:undefined}/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,match=(r:Request)=>view==='all'||(view==='open'?OPEN.includes(r.status):r.status===view),shown=d.items.filter(match);
 const refreshDraft=(r:Request)=>api('/rfqs/'+r.id,'PUT',{version:r.version,supplier_id:r.supplier_id,sku_id:r.sku_id,supplier_version:r.supplier_version,sku_version:r.sku_version,quantity:r.quantity,deadline_at:r.deadline_at,conditions:r.conditions,conditions_source:r.conditions_source,idempotency_key:key()});
 const buttons=(r:Request)=>{if(!d.can.write||!OPEN.includes(r.status))return <Button variant="secondary" onClick={()=>setText(r)}>Текст запроса</Button>;
  return <>{r.stale?<Button variant="secondary" disabled={act.isPending||r.blocked} onClick={()=>act.mutate(()=>refreshDraft(r))}>Обновить черновик</Button>:<Button variant="secondary" onClick={()=>setText(r)}>Текст запроса</Button>}
   {!r.stale&&!r.blocked&&<Button variant="secondary" onClick={()=>setEvent({request:r,kind:'outgoing'})}>{r.status==='draft'?'Отправили':'Отправили повторно'}</Button>}
   {r.status!=='draft'&&<Button variant="secondary" onClick={()=>setEvent({request:r,kind:'incoming'})}>Пришёл ответ</Button>}
   {r.status==='draft'?<Button variant="secondary" onClick={()=>setEvent({request:r,kind:'cancel'})}>Отменить</Button>:<Button variant="secondary" onClick={()=>setEvent({request:r,kind:'close'})}>Закрыть</Button>}</>;};
 const views=[['open','В работе',d.items.filter(r=>OPEN.includes(r.status)).length],['closed','Закрытые',d.items.filter(r=>r.status==='closed').length],['cancelled','Отменённые',d.items.filter(r=>r.status==='cancelled').length],['all','Все',d.items.length]] as const;
 return <>{header}<SectionTabs/>
  <div className="fat-chips" role="group" aria-label="Запросы">{views.map(([k,label,n])=><button className="fat-control" key={k} aria-pressed={view===k} onClick={()=>setView(k)}>{label} · {n}</button>)}</div>
  <p className="fat-muted">Система не отправляет письма: текст копируется и уходит поставщику вашим обычным способом, здесь отмечается, что и когда отправили и что ответили. Если срок ответа прошёл, закупщику ставится задача проверить ответ.</p>
  {act.error&&<ErrorState error={act.error}/>}
  {shown.length?<ul className={list.list}>{shown.map(r=><li key={r.id} className={list.item}>
   <div className={list.body}>
    <div className={list.head}><strong>{r.sku_name}</strong><Badge tone={r.late?'error':TONE[r.status]??'neutral'}>{r.late?'Срок ответа прошёл':r.stage}</Badge></div>
    <small className={list.meta}><span>{r.sku_code}</span><Link className="fat-link" href="/supply/suppliers">{r.supplier_name}</Link><span>{r.quantity} шт.</span><span>Ответ до {when(r.deadline_at)}</span>{r.cycle>1&&<span>отправлен {r.cycle} раза</span>}{r.blocked&&<span>поставщик заблокирован</span>}</small>
    <details className={styles.quotes}><summary>История · {r.history.length}</summary><ul className={styles.history}>{r.history.map((h,i)=><li key={i}><b>{h.label}</b> · {when(h.at)}{h.kind!=='created'&&h.kind!=='draft_updated'&&<> · {h.source}: {h.note}</>}{h.unit_rub&&<> · КП {h.unit_rub} ₽ за ед.</>}</li>)}</ul></details>
    {r.next&&<p className={list.next}>Дальше: {r.next}</p>}
   </div>
   <div className={list.actions}>{buttons(r)}</div>
  </li>)}</ul>:<EmptyState title={d.items.length?'Здесь пусто':'Запросов пока нет'} description="Запрос КП собирает текст для поставщика из карточки товара, спецификации и ваших условий."/>}
  <Dialog open={create} onOpenChange={setCreate} title="Новый запрос КП">{create&&<CreateForm data={d} done={()=>{setCreate(false);setView('open');refresh();}}/>}</Dialog>
  <Dialog open={!!text} onOpenChange={open=>{if(!open)setText(null);}} title="Текст запроса">{text&&<TextView request={text}/>}</Dialog>
  <Dialog open={!!event} onOpenChange={open=>{if(!open)setEvent(null);}} title={event?TITLES[event.kind]:''}>{event&&<EventForm {...event} done={()=>{setEvent(null);refresh();}}/>}</Dialog>
 </>;}
function TextView({request}:{request:Request}){const [copied,setCopied]=useState(false);
 return <div className={styles.text}><textarea readOnly rows={14} value={request.text} aria-label="Текст запроса"/>
  <Button onClick={()=>{void navigator.clipboard?.writeText(request.text).then(()=>setCopied(true));}}>{copied?'Скопировано':'Скопировать'}</Button>
  <p className="fat-muted">Перевод, если нужен, делается вручную. После отправки отметьте её кнопкой «Отправили».</p></div>;}
function CreateForm({data,done}:{data:Data;done:()=>void}){
 const [v,setV]=useState(()=>({supplier_id:data.suppliers[0]?.id??'',sku_id:data.products[0]?.id??'',quantity:String(data.suppliers[0]?.moq??1),day:new Date(Date.now()+7*864e5).toISOString().slice(0,10),conditions:'',source:''}));
 const [today]=useState(()=>new Date().toISOString().slice(0,10));
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>{const s=data.suppliers.find(x=>x.id===v.supplier_id),p=data.products.find(x=>x.id===v.sku_id);
  return api('/rfqs','POST',{supplier_id:v.supplier_id,sku_id:v.sku_id,supplier_version:s?.version,sku_version:p?.version,quantity:Number(v.quantity),deadline_at:deadline(v.day),conditions:v.conditions.trim(),conditions_source:v.source.trim(),idempotency_key:key()});},onSuccess:done});
 if(!data.suppliers.length)return <p>Сначала заведите поставщика: <Link className="fat-link" href="/supply/suppliers">Поставщики</Link>.</p>;
 return <form onSubmit={e=>{e.preventDefault();save.mutate();}}>
  <label>Поставщик<select value={v.supplier_id} onChange={set('supplier_id')} required>{data.suppliers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
  <label>Товар<select value={v.sku_id} onChange={set('sku_id')} required>{data.products.map(p=><option key={p.id} value={p.id}>{p.name} · {p.code}</option>)}</select></label>
  <div className={styles.pair}><label>Количество, шт.<input type="number" min={1} value={v.quantity} onChange={set('quantity')} required/></label><label>Ответ ждём до<input type="date" min={today} value={v.day} onChange={set('day')} required/></label></div>
  <label>Технические условия<textarea rows={4} value={v.conditions} onChange={set('conditions')} required minLength={3} maxLength={12000} placeholder="Фасовка, упаковка, срок годности, требования к составу и документам"/></label>
  <label>Откуда условия<input value={v.source} onChange={set('source')} required minLength={3} maxLength={2000} placeholder="Например: спецификация продакта от 10.10"/></label>
  <p className="fat-muted">В текст запроса добавятся название и код товара, спецификация (состав, аллергены, масса, срок годности, хранение), если она заполнена, и список того, что попросить указать в КП.</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Создать черновик</Button></form>;}
function EventForm({request,kind,done}:Pending&{done:()=>void}){
 const [v,setV]=useState({source:kind==='outgoing'?'Электронная почта':kind==='incoming'?'Электронная почта':'',note:'',quote:'',day:''});
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});const [today]=useState(()=>new Date().toISOString().slice(0,10));
 const save=useMutation({mutationFn:()=>api('/rfqs/'+request.id+'/events','POST',{version:request.version,kind,occurred_at:new Date().toISOString(),source:(v.source.trim()||'Решение команды'),note:v.note.trim(),
  ...(kind==='incoming'&&v.quote?{quote_id:v.quote}:{}),...(kind==='outgoing'&&v.day?{deadline_at:deadline(v.day)}:{}),idempotency_key:key()}),onSuccess:done});
 return <form onSubmit={e=>{e.preventDefault();save.mutate();}}>
  {(kind==='outgoing'||kind==='incoming')&&<label>{kind==='outgoing'?'Как отправили':'Откуда ответ'}<input value={v.source} onChange={set('source')} required minLength={3} maxLength={2000}/></label>}
  <label>{kind==='outgoing'?'Комментарий':kind==='incoming'?'Что ответили':'Почему'}<textarea rows={3} value={v.note} onChange={set('note')} required minLength={3} maxLength={12000}/></label>
  {kind==='outgoing'&&<label>Новый срок ответа, если меняется<input type="date" min={today} value={v.day} onChange={set('day')}/></label>}
  {kind==='incoming'&&(request.quotes.length?<label>Связать с КП<select value={v.quote} onChange={set('quote')}><option value="">Без КП</option>{request.quotes.map(q=><option key={q.id} value={q.id}>{q.label}</option>)}</select></label>
   :<p className="fat-muted">Цены из ответа внесите как КП на экране <Link className="fat-link" href="/supply/suppliers">Поставщики</Link> — тогда его можно будет связать с этим запросом.</p>)}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||v.note.trim().length<3}>Сохранить</Button></form>;}
