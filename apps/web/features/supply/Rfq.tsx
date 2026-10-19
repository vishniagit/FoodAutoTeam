'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useSupplyRequest} from './useSupplyRequest';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import list from './SupplyOperations.module.css';
import {SupplyDialog as Dialog,SupplySummary,SupplyToolbar,useSupplyGuard,useSupplyScope,supplyMatches} from './SupplyWorkspace';
import styles from './Suppliers.module.css';
type Event={kind:string;label:string;at:string;source:string;note:string;unit_rub:string|null};
type Request={id:string;version:number;status:string;stage:string;next:string;supplier_id:string;supplier_name:string;blocked:boolean;sku_id:string;sku_name:string;sku_code:string;quantity:number;deadline_at:string;late:boolean;
 cycle:number;text:string;conditions:string;conditions_source:string;stale:boolean;supplier_version:number|null;sku_version:number|null;quotes:{id:string;label:string}[];history:Event[]};
type Data={items:Request[];statuses:{key:string;label:string;count:number}[];suppliers:{id:string;name:string;version:number;moq:number}[];products:{id:string;name:string;code:string;version:number}[];can:{write:boolean}};
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={waiting:'warning',responded:'success',cancelled:'error'};
const OPEN=['draft','waiting','responded'];
const when=(x:string)=>new Date(x).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'});
/** A date picked in the form, as 18:00 Moscow time in ISO with the offset the API requires. */
export function deadline(day:string){return day+'T18:00:00+03:00';}
type Pending={request:Request;kind:'outgoing'|'incoming'|'close'|'cancel'};
const TITLES={outgoing:'Запрос отправлен',incoming:'Пришёл ответ',close:'Закрыть запрос',cancel:'Отменить запрос'};
/** Requests for quotes: the text to send, the deadline and what the supplier answered. */
export function Rfq(){const scope=useSupplyScope();return <RfqWorkspace key={scope}/>;}
function RfqWorkspace(){const scope=useSupplyScope(),client=useQueryClient();const [view,setView]=useState('open'),[search,setSearch]=useState(''),[editing,setEditing]=useState<Request|null>(null);const [create,setCreate]=useState(false);const [text,setText]=useState<Request|null>(null);const [event,setEvent]=useState<Pending|null>(null);
 const query=useQuery({queryKey:['rfq',scope],queryFn:()=>api<Data>('/v2/supply/rfq')});
 const refresh=()=>{void client.invalidateQueries({queryKey:['rfq']});void client.invalidateQueries({queryKey:['suppliers']});};
 const refreshIdentity=useSupplyRequest();
 const act=useMutation({mutationFn:(run:()=>Promise<unknown>)=>run(),onSettled:refresh});
 const header=<EntityHeader title="Запросы КП" description="Запрос коммерческого предложения поставщику: текст, срок ответа и что ответили" action={query.data?.can.write?<Button onClick={()=>setCreate(true)}>Новый запрос</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,attention=(r:Request)=>OPEN.includes(r.status)&&(r.late||r.stale||r.blocked),match=(r:Request)=>view==='all'||(view==='attention'?attention(r):view==='open'?OPEN.includes(r.status):r.status===view),shown=d.items.filter(match).filter(r=>supplyMatches(search,r.sku_name,r.sku_code,r.supplier_name));
 const refreshDraft=(r:Request)=>api('/rfqs/'+r.id,'PUT',refreshIdentity({version:r.version,supplier_id:r.supplier_id,sku_id:r.sku_id,supplier_version:r.supplier_version,sku_version:r.sku_version,quantity:r.quantity,deadline_at:r.deadline_at,conditions:r.conditions,conditions_source:r.conditions_source}));
 const buttons=(r:Request)=>{if(!d.can.write||!OPEN.includes(r.status))return <Button variant="secondary" onClick={()=>setText(r)}>Текст запроса</Button>;
  return <>{r.status==='draft'&&<Button variant="secondary" disabled={act.isPending} onClick={()=>setEditing(r)}>Изменить запрос</Button>}{r.stale&&r.status==='draft'?<Button variant="secondary" disabled={act.isPending||r.blocked} onClick={()=>act.mutate(()=>refreshDraft(r))}>Обновить черновик</Button>:<Button variant="secondary" onClick={()=>setText(r)}>Текст запроса</Button>}
   {!r.stale&&!r.blocked&&<Button onClick={()=>setEvent({request:r,kind:'outgoing'})}>{r.status==='draft'?'Отправили':'Отправили повторно'}</Button>}
   {r.status!=='draft'&&<Button variant="secondary" onClick={()=>setEvent({request:r,kind:'incoming'})}>Пришёл ответ</Button>}
   {r.status==='draft'?<Button variant="secondary" onClick={()=>setEvent({request:r,kind:'cancel'})}>Отменить</Button>:<Button variant="secondary" onClick={()=>setEvent({request:r,kind:'close'})}>Закрыть</Button>}</>;};
 const views=[['attention','Требуют внимания',d.items.filter(attention).length],['draft','Черновики',d.items.filter(r=>r.status==='draft').length],['waiting','Ждём ответ',d.items.filter(r=>r.status==='waiting').length],['responded','Есть ответ',d.items.filter(r=>r.status==='responded').length],['open','В работе',d.items.filter(r=>OPEN.includes(r.status)).length],['closed','Закрытые',d.items.filter(r=>r.status==='closed').length],['cancelled','Отменённые',d.items.filter(r=>r.status==='cancelled').length],['all','Все',d.items.length]] as const;
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>} 
  <SupplySummary items={[{label:'В работе',value:d.items.filter(r=>OPEN.includes(r.status)).length},{label:'Срок ответа прошёл',value:d.items.filter(r=>r.late&&OPEN.includes(r.status)).length,tone:'error'},{label:'Получены ответы',value:d.items.filter(r=>r.status==='responded').length,tone:'success'}]}/>
  <SupplyToolbar label="Поиск запроса КП" placeholder="Товар, артикул или поставщик" search={search} onSearch={setSearch} view={view} onView={setView} views={views} shown={shown.length} total={d.items.length} initialView="open" reset={()=>{setSearch('');setView('open')}}/>
  <details className={styles.quotes}><summary>Как отправить запрос и зафиксировать ответ</summary><p className="fat-muted">Скопируйте текст и отправьте поставщику обычным способом, затем отметьте отправку. Полученный ответ и цену зафиксируйте здесь. Если срок ответа прошёл, закупщику ставится задача проверить ответ.</p></details>
  {act.error&&<ErrorState error={act.error}/>}
  {shown.length?<ul className={list.list}>{shown.map(r=><li key={r.id} className={list.item}>
   <div className={list.body}>
    <div className={list.head}><strong>{r.sku_name}</strong><Badge tone={r.late?'error':TONE[r.status]??'neutral'}>{r.late?'Срок ответа прошёл':r.stage}</Badge></div>
    <small className={list.meta}><span>{r.sku_code}</span><Link className="fat-link" href={'/supply/suppliers/'+r.supplier_id}>{r.supplier_name}</Link><span>{r.quantity} шт.</span><span>Ответ до {when(r.deadline_at)}</span>{r.cycle>1&&<span>отправлен {r.cycle} раза</span>}{r.blocked&&<span>поставщик заблокирован</span>}</small>
    <details className={styles.quotes}><summary>История · {r.history.length}</summary><ul className={styles.history}>{r.history.map((h,i)=><li key={i}><b>{h.label}</b> · {when(h.at)}{h.kind!=='created'&&h.kind!=='draft_updated'&&<> · {h.source}: {h.note}</>}{h.unit_rub&&<> · КП {h.unit_rub} ₽ за ед.</>}</li>)}</ul></details>
    {r.stale&&r.status!=='draft'&&<p className="fat-notice">Товар или условия изменились после отправки. Для новой отправки создайте новый запрос; старый ответ можно зафиксировать здесь.</p>}{r.next&&<p className={list.next}>Дальше: {r.next}</p>}
   </div>
   <div className={list.actions}>{buttons(r)}</div>
  </li>)}</ul>:<EmptyState title={d.items.length?'Запросов по этому фильтру нет':'Запросов пока нет'} description="Создайте черновик, скопируйте текст и отправьте поставщику. После отправки зарегистрируйте её здесь." action={d.items.length?<Button variant="secondary" onClick={()=>{setSearch('');setView('all');}}>Показать все запросы</Button>:undefined}/>}
  <Dialog open={!!editing} onOpenChange={open=>{if(!open)setEditing(null);}} title="Изменить запрос КП">{editing&&<CreateForm data={d} existing={editing} done={()=>{setEditing(null);refresh();}}/>}</Dialog>
  <Dialog open={create} onOpenChange={setCreate} title="Новый запрос КП">{create&&<CreateForm data={d} done={()=>{setCreate(false);setView('open');refresh();}}/>}</Dialog>
  <Dialog open={!!text} onOpenChange={open=>{if(!open)setText(null);}} title="Текст запроса">{text&&<TextView request={text}/>}</Dialog>
  <Dialog open={!!event} onOpenChange={open=>{if(!open)setEvent(null);}} title={event?TITLES[event.kind]:''}>{event&&<EventForm {...event} done={()=>{setEvent(null);refresh();}}/>}</Dialog>
 </>;}
function TextView({request}:{request:Request}){const [copied,setCopied]=useState(false),[copyError,setCopyError]=useState(false);
 return <div className={styles.text}><textarea readOnly rows={14} value={request.text} aria-label="Текст запроса"/>
  <Button onClick={()=>{setCopyError(false);if(!navigator.clipboard){setCopyError(true);return;}void navigator.clipboard.writeText(request.text).then(()=>setCopied(true)).catch(()=>setCopyError(true));}}>{copied?'Скопировано':'Скопировать'}</Button>
  {copyError&&<p role="status">Не удалось скопировать автоматически. Выделите текст и скопируйте вручную.</p>}<p className="fat-muted">Перевод, если нужен, делается вручную. После отправки отметьте её кнопкой «Отправили».</p></div>;}
function CreateForm({data,existing,done}:{data:Data;existing?:Request;done:()=>void}){
 const [v,setV]=useState(()=>({supplier_id:existing?.supplier_id??data.suppliers[0]?.id??'',sku_id:existing?.sku_id??data.products[0]?.id??'',quantity:String(existing?.quantity??data.suppliers[0]?.moq??1),day:existing?.deadline_at.slice(0,10)??new Date(Date.now()+7*864e5).toISOString().slice(0,10),conditions:existing?.conditions??'',source:existing?.conditions_source??''}));
 const [today]=useState(()=>new Date().toISOString().slice(0,10));
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const identity=useSupplyRequest();
 const save=useMutation({mutationFn:()=>{const s=data.suppliers.find(x=>x.id===v.supplier_id),p=data.products.find(x=>x.id===v.sku_id);
  return api(existing?'/rfqs/'+existing.id:'/rfqs',existing?'PUT':'POST',identity({...existing?{version:existing.version}:{},supplier_id:v.supplier_id,sku_id:v.sku_id,supplier_version:s?.version,sku_version:p?.version,quantity:Number(v.quantity),deadline_at:deadline(v.day),conditions:v.conditions.trim(),conditions_source:v.source.trim()}));},onSuccess:done});
 useSupplyGuard(v,save.isPending);
 if(!data.products.length)return <p>Сначала добавьте товар в <Link className="fat-link" href="/products">реестр товаров</Link>.</p>;
 if(!data.suppliers.length)return <p>Сначала заведите поставщика: <Link className="fat-link" href="/supply/suppliers">Поставщики</Link>.</p>;
 return <form onSubmit={e=>{e.preventDefault();if(!save.isPending)save.mutate();}}><fieldset className={list.fields} disabled={save.isPending}>
  <label>Поставщик<select value={v.supplier_id} onChange={set('supplier_id')} required>{data.suppliers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
  <label>Товар<select value={v.sku_id} onChange={set('sku_id')} required>{data.products.map(p=><option key={p.id} value={p.id}>{p.name} · {p.code}</option>)}</select></label>
  <div className={styles.pair}><label>Количество, шт.<input type="number" min={1} value={v.quantity} onChange={set('quantity')} required/></label><label>Ответ ждём до<input type="date" min={today} value={v.day} onChange={set('day')} required/></label></div>
  <label>Технические условия<textarea rows={4} value={v.conditions} onChange={set('conditions')} required minLength={3} maxLength={12000} placeholder="Фасовка, упаковка, срок годности, требования к составу и документам"/></label>
  <label>Откуда условия<input value={v.source} onChange={set('source')} required minLength={3} maxLength={2000} placeholder="Например: спецификация продакта от 10.10"/></label>
  <p className="fat-muted">В текст запроса добавятся название и код товара, спецификация (состав, аллергены, масса, срок годности, хранение), если она заполнена, и список того, что попросить указать в КП.</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{existing?'Сохранить изменения':'Создать черновик'}</Button></fieldset></form>;}
function EventForm({request,kind,done}:Pending&{done:()=>void}){
 const [v,setV]=useState({source:kind==='outgoing'?'Электронная почта':kind==='incoming'?'Электронная почта':'',note:'',quote:'',day:''});
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});const [today]=useState(()=>new Date().toISOString().slice(0,10));
 const identity=useSupplyRequest();const [occurredAt]=useState(()=>new Date().toISOString());
 const save=useMutation({mutationFn:()=>api('/rfqs/'+request.id+'/events','POST',identity({version:request.version,kind,occurred_at:occurredAt,source:(v.source.trim()||'Решение команды'),note:v.note.trim(),
  ...(kind==='incoming'&&v.quote?{quote_id:v.quote}:{}),...(kind==='outgoing'&&v.day?{deadline_at:deadline(v.day)}:{}),})),onSuccess:done});
 useSupplyGuard(v,save.isPending);
 return <form onSubmit={e=>{e.preventDefault();if(!save.isPending)save.mutate();}}><fieldset className={list.fields} disabled={save.isPending}>
  {(kind==='outgoing'||kind==='incoming')&&<label>{kind==='outgoing'?'Как отправили':'Откуда ответ'}<input value={v.source} onChange={set('source')} required minLength={3} maxLength={2000}/></label>}
  <label>{kind==='outgoing'?'Комментарий':kind==='incoming'?'Что ответили':'Почему'}<textarea rows={3} value={v.note} onChange={set('note')} required minLength={3} maxLength={12000}/></label>
  {kind==='outgoing'&&<label>Новый срок ответа, если меняется<input type="date" min={today} value={v.day} onChange={set('day')}/></label>}
  {kind==='incoming'&&(request.quotes.length?<label>Связать с КП<select value={v.quote} onChange={set('quote')}><option value="">Без КП</option>{request.quotes.map(q=><option key={q.id} value={q.id}>{q.label}</option>)}</select></label>
   :<p className="fat-muted">Цены из ответа внесите как КП на экране <Link className="fat-link" href="/supply/suppliers">Поставщики</Link> — тогда его можно будет связать с этим запросом.</p>)}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||v.note.trim().length<3}>Сохранить</Button></fieldset></form>;}
