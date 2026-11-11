'use client';
import {textMatches} from '../../lib/textSearch';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {ListToolbar} from '../../ui/ListToolbar';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from './Suppliers.module.css';
import ship from './Shipments.module.css';
import own from './Orders.module.css';
import {useNotice} from '../../ui/Toast';
type Kind='approve'|'ship'|'receive'|'reschedule'|'cancel'|'refresh_conditions';
type Conditions={fingerprint:string;ready:boolean;state:string;moq:number|null;pack_size:number|null;lead_days:number|null;reason:string|null;settings_href:string;assignment_href:string};
type Order={id:string;version:number;status:string;stage:string;late:boolean;sku_id:string;sku_name:string;sku_code:string;supplier_id:string;supplier_name:string;quantity:number;accepted:number;defective:number;outstanding:number;
 expected_on:string;created_on:string;approved:boolean;note:string;next:string;actions:Kind[];unit_cost?:string;total?:string;conditions?:Conditions|null;conditions_blocker?:string|null;
 receipts:{id:string;on:string;received:number;defective:number;lot:string;expires_on:string;note:string}[];tasks:{id:string;title:string;kind:string;open:boolean}[]};
type Supplier={id:string;name:string;moq:number;pack_size:number;lead_days:number};
type Data={items:Order[];statuses:{key:string;label:string;count:number}[];late:number;open_sum:string|null;today:string;filter:{supplier:string|null;sku:string|null};can:{create:boolean;write:boolean;approve:boolean;cost:boolean};
 suppliers?:Supplier[];products?:{id:string;name:string;code:string}[];prices?:{supplier_id:string;sku_id:string;unit_cost:string}[];primary?:{sku_id:string;supplier_id:string;lead_days:number|null}[]};
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={draft:'warning',in_transit:'warning',received:'success',cancelled:'error'};
const OPEN=['draft','approved','in_transit'];
const LABELS:Record<Kind,string>={approve:'Согласовать',ship:'В пути',receive:'Принять',reschedule:'Перенести',cancel:'Отменить',refresh_conditions:'Обновить основания'};
const TITLES:Record<Kind,string>={approve:'Согласовать заказ',ship:'Поставщик отгрузил',receive:'Приёмка на склад',reschedule:'Перенести дату поставки',cancel:'Отменить заказ',refresh_conditions:'Проверить условия заказа'};
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
const rub=(x:string|number)=>Number(x).toLocaleString('ru-RU',{maximumFractionDigits:2})+' ₽';
const plus=(x:string,n:number)=>{const d=new Date(x+'T12:00:00');d.setDate(d.getDate()+n);return d.toISOString().slice(0,10);};
/** Why the quantity can't be ordered from this supplier, or '' when it can: at least the minimum order, in whole packs. */
export function fits(quantity:number,s:{moq:number|null;pack_size:number|null}){if(!quantity||quantity<1)return 'Укажите количество';if(s.moq!==null&&quantity<s.moq)return `Минимальный заказ ${s.moq} шт.`;if(s.pack_size!==null&&quantity%s.pack_size)return `Кратно упаковке по ${s.pack_size} шт.`;return '';}
/** The nearest quantity the supplier accepts, not less than asked. */
export function roundUp(quantity:number,s:{moq:number|null;pack_size:number|null}){const q=Math.max(quantity||0,s.moq??1,1);return s.pack_size===null?q:Math.ceil(q/s.pack_size)*s.pack_size;}
/** Accepted share of the order in whole percent for the progress bar. */
export function share(o:{quantity:number;accepted:number}){return o.quantity?Math.min(100,Math.round(o.accepted*100/o.quantity)):0;}
type Ask={order:Order;kind:Kind};
type Cover={days_stock:string|null;units_30:number|null;reason:string|null;note:string|null};
const between=(a:string,b:string)=>Math.round((new Date(b+'T12:00:00').getTime()-new Date(a+'T12:00:00').getTime())/864e5);
/** What moving the delivery from one date to another means for stock on the marketplaces, in words. */
export function risk(c:Cover,today:string,from:string,to:string):{tone:'bad'|'ok'|'muted';text:string}{
 if(c.days_stock===null||!c.units_30)return {tone:'muted',text:'Оценить нехватку не получилось: '+(c.reason?c.reason.charAt(0).toLowerCase()+c.reason.slice(1):'нет продаж или остатков')+'.'};
 const out=plus(today,Math.floor(Number(c.days_stock))),daily=c.units_30/30;
 if(out>=to)return {tone:'ok',text:`Запаса на площадках хватит примерно до ${day(out)} — дольше новой даты, нехватки из-за переноса не будет.`};
 const start=out>from?out:from,gap=between(start,to),lost=Math.max(1,Math.round(daily*gap));
 const text=out<from?`Товар закончится примерно ${day(out)}, ещё до прежней даты; перенос добавит ${gap} дн. без товара — около ${lost.toLocaleString('ru-RU')} шт. продаж.`
  :`Товар закончится примерно ${day(out)}: до новой даты ${gap} дн. без товара — около ${lost.toLocaleString('ru-RU')} шт. продаж.`;
 return {tone:'bad',text:text+(c.note?' '+c.note+'.':'')};}
function RiskNote({o,date,today}:{o:Order;date:string;today:string}){const q=useQuery({queryKey:['product-supply',o.sku_id],queryFn:()=>api<Cover>('/v2/products/'+o.sku_id+'/supply'),retry:false});
 if(q.isPending)return <p className="fat-muted">Считаем, хватит ли запаса…</p>;
 if(q.error||!q.data)return <p className="fat-muted">Оценить нехватку не получилось.</p>;
 const r=risk(q.data,today,o.expected_on<today?today:o.expected_on,date);return <p className={r.tone==='bad'?ship.warn:'fat-muted'} role="status">{r.text} <small>По продажам за 30 дней и остаткам на площадках, без времени на отгрузку на площадку.</small></p>;}
/** Orders to suppliers: stage, dates, money and receipts; one order when `focus` is set. */
export function Orders({focus,supplier,sku}:{focus?:string;supplier?:string;sku?:string}){const client=useQueryClient();const [view,setView]=useState('open'),[search,setSearch]=useState('');const [create,setCreate]=useState(false);const [ask,setAsk]=useState<Ask|null>(null);const [made,setMade]=useState<string|null>(null),[notice,inline]=useNotice();
 const query=useQuery({queryKey:['purchase-orders',supplier??'',sku??''],queryFn:()=>api<Data>('/v2/supply/orders'+(supplier||sku?'?'+new URLSearchParams({...supplier?{supplier}:{},...sku?{sku}:{}}):''))});
 const refresh=()=>{for(const queryKey of ['purchase-orders','supply-recommendations','supply-warehouse','products','product-stock','product-supply','lots','tasks-v2','day'])void client.invalidateQueries({queryKey:[queryKey]});};
 const header=<EntityHeader title="Заказы поставщикам" description="Что заказали, у кого, на какую сумму, когда ждём и сколько уже приняли" action={query.data?.can.create&&!focus?<Button onClick={()=>setCreate(true)}>Новый заказ</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,count=(k:string)=>d.statuses.find(s=>s.key===k)?.count??0;
 const scoped=d.items.filter(o=>(!focus||o.id===focus)&&(!supplier||o.supplier_id===supplier)&&(!sku||o.sku_id===sku));
 const shown=focus?scoped:scoped.filter(o=>(view==='all'||(view==='open'?OPEN.includes(o.status):view==='late'?o.late:o.status===view))&&textMatches(search,o.sku_name,o.sku_code,o.supplier_name));
 const by=supplier?d.filter.supplier:sku?d.filter.sku:null;
 const views=[['open','В работе',count('draft')+count('approved')+count('in_transit')],['draft','Ждут согласования',count('draft')],['approved','Согласованы',count('approved')],['in_transit','В пути',count('in_transit')],['late','Просрочены',d.late],['received','Принятые',count('received')],['cancelled','Отменённые',count('cancelled')],['all','Все',d.items.length]] as const;
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>} 
  {focus?<Link className="fat-button fat-button-secondary" href="/supply/orders">← Все заказы</Link>:<>
   <p className={own.summary}><span>В работе <b>{views[0][2]}</b></span>{d.late>0&&<span className={own.late}>Срок прошёл <b>{d.late}</b></span>}{d.open_sum!==null&&<span>На сумму <b>{rub(d.open_sum)}</b></span>}</p>
   {(supplier||sku)&&<p className="fat-muted">Только {supplier?'поставщик':'товар'} «{by??'—'}» · <Link className="fat-link" href="/supply/orders">показать все</Link></p>}
   <ListToolbar label="Поиск заказа" placeholder="Товар, артикул или поставщик" search={search} onSearch={setSearch} view={view} onView={setView} views={views} shown={shown.length} total={scoped.length} initialView="open" reset={()=>{setSearch('');setView('open')}}/><details className={own.flowHelp}><summary>Как проходит заказ и что меняет приёмка</summary><p className="fat-muted">Заказ проходит путь: согласование руководителем → оплата (финансы получают задачу) → отгрузка поставщиком → приёмка на склад. При приёмке остаток товара растёт на годные единицы, брак и недостача превращаются в задачи закупщику и логисту. Что и сколько заказать, подсказывает <Link className="fat-link" href="/supply">раздел «Закупки»</Link>.</p></details></>}
  {inline}
  {shown.length?<ul className={list.list}>{shown.map(o=><Row key={o.id} o={o} open={!!focus||o.id===made} cost={d.can.cost} act={kind=>setAsk({order:o,kind})}/>)}</ul>
   :<EmptyState title={focus?'Заказ не найден':scoped.length?'Заказы не найдены':'Заказов пока нет'} description={focus?'Заказ отсутствует в доступном списке.':scoped.length?'Измените запрос или посмотрите все заказы в текущем контексте.':'Создайте заказ из рекомендаций закупок или вручную.'} action={!focus&&scoped.length?<Button variant="secondary" onClick={()=>{setSearch('');setView('all')}}>Показать все заказы</Button>:undefined}/>}
  <Dialog open={create} onOpenChange={setCreate} title="Новый заказ поставщику">{create&&<CreateForm data={d} supplier={supplier} sku={sku} done={id=>{setCreate(false);setView('open');setMade(id);notice('Черновик заказа создан; перед согласованием проверьте условия и основания.');refresh();}}/>}</Dialog>
  <Dialog open={!!ask} onOpenChange={open=>{if(!open)setAsk(null);}} title={ask?TITLES[ask.kind]:''}>{ask&&<ActForm {...ask} today={d.today} cost={d.can.cost} done={()=>{setAsk(null);refresh();}}/>}</Dialog>
 </>;}
function Row({o,open,cost,act}:{o:Order;open:boolean;cost:boolean;act:(k:Kind)=>void}){const bar=share(o),tasks=o.tasks.filter(t=>t.open);
 return <li className={list.item+(open?" "+own.focus:"")}>
  <div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={'/supply/orders/'+o.id}><strong>{o.sku_name}</strong></Link><Badge tone={o.late?'error':TONE[o.status]??'neutral'}>{o.late?'Срок прошёл':o.stage}</Badge></div>
   <small className={list.meta}><span>{o.sku_code}</span><Link className="fat-link" href={'/supply/suppliers/'+o.supplier_id}>{o.supplier_name}</Link><span>{o.quantity} шт.{cost&&o.total&&<> · {rub(o.unit_cost!)} за шт. · {rub(o.total)}</>}</span><span>Ждём {day(o.expected_on)}</span><span>Создан {day(o.created_on)}</span></small>
   {o.status!=='draft'&&o.status!=='cancelled'&&<><div className={ship.bar} role="img" aria-label={`Заказано ${o.quantity} шт., принято ${o.accepted}`}><span className={ship.accepted} style={{width:bar+'%'}}/></div>
    <small className={ship.counts}><span>Заказано <b>{o.quantity}</b></span><span>Принято <b>{o.accepted}</b></span>{o.defective>0&&<span>Брак <b>{o.defective}</b></span>}{o.outstanding>0&&o.status==='in_transit'&&<span>Осталось <b>{o.outstanding}</b></span>}</small></>}
   {o.note&&<p className={own.note}>{o.note}</p>}
   {tasks.length>0&&<p className={own.tasks}>Задачи: {tasks.map((t,i)=><span key={t.id}>{i>0&&', '}<Link className="fat-link" href={'/tasks/'+t.id}>{t.kind}</Link></span>)}</p>}
   {(o.receipts.length>0||o.tasks.length>tasks.length)&&<details className={styles.quotes} open={open}><summary>Приёмки · {o.receipts.length}</summary><ul className={styles.history}>
    {o.receipts.map((r,i)=><li key={i}><b>{day(r.on)}</b> принято {r.received} шт.{r.defective>0&&<>, брак {r.defective}</>} · <Link className="fat-link" href={'/supply/lots?lot='+r.id}>партия {r.lot}</Link> · годен до {day(r.expires_on)}{r.note&&<> · {r.note}</>}</li>)}
    {o.tasks.filter(t=>!t.open).map(t=><li key={t.id}><Link className="fat-link" href={'/tasks/'+t.id}>{t.kind}</Link> — закрыта</li>)}</ul></details>}
   {o.conditions_blocker&&<p className={ship.warn} role="status">{o.conditions_blocker}. <Link className="fat-link" href={'/supply/parameters?sku='+o.sku_id}>Проверить параметры закупки</Link> · <Link className="fat-link" href={'/supply/sourcing?sku='+o.sku_id}>Условия поставщика</Link></p>}
   {o.next&&<p className={list.next}>Дальше: {o.next}</p>}
   {o.status==='received'&&o.accepted-o.defective>0&&<p className={list.next}>Дальше: отвезти на склад площадки — <Link className="fat-link" href={'/supply/shipments?'+new URLSearchParams({sku:o.sku_id,units:String(o.accepted-o.defective)})}>запланировать поставку</Link></p>}
  </div>
  <div className={list.actions}>{o.actions.map(k=><Button key={k} variant={k==='approve'||k==='receive'?'primary':'secondary'} onClick={()=>act(k)}>{LABELS[k]}</Button>)}</div>
 </li>;}
function CreateForm({data,supplier,sku,done}:{data:Data;supplier?:string;sku?:string;done:(id:string)=>void}){
 const suppliers=data.suppliers??[],products=data.products??[];
 const price=(s:string,p:string)=>data.prices?.find(x=>x.supplier_id===s&&x.sku_id===p)?.unit_cost??'';
 const main=(p:string)=>{const b=data.primary?.find(x=>x.sku_id===p);const sup=b&&suppliers.find(x=>x.id===b.supplier_id);return sup?{supplier:sup,lead:b!.lead_days}:null;};
 const [v,setV]=useState(()=>{const p=products.find(x=>x.id===sku),m=p&&!supplier?main(p.id):null,s=m?.supplier??suppliers.find(x=>x.id===supplier);
  return {supplier:s?.id??'',sku:p?.id??'',quantity:'1',cost:s&&p?price(s.id,p.id):'',expected:m?.lead!=null?plus(data.today,m.lead):'',note:''};});
 const conditions=useQuery({queryKey:['purchase-order-conditions',v.sku,v.supplier],queryFn:()=>api<Conditions>('/v2/supply/order-conditions?'+new URLSearchParams({sku_id:v.sku,supplier_id:v.supplier})),enabled:!!v.sku&&!!v.supplier,retry:false});
 const terms=conditions.data,quantity=Number(v.quantity),problem=terms?fits(quantity,terms):'',total=quantity*Number(v.cost||0);
 const pick=(k:'supplier'|'sku')=>(e:{target:{value:string}})=>{const next={...v,[k]:e.target.value};const m=k==='sku'?main(next.sku):null;if(m)next.supplier=m.supplier.id;
  setV({...next,cost:price(next.supplier,next.sku),expected:m?.lead!=null?plus(data.today,m.lead):''});};
 const primary=main(v.sku);
 const set=(k:'quantity'|'cost'|'expected'|'note')=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>api<{id:string}>('/purchase-orders','POST',{supplier_id:v.supplier,sku_id:v.sku,quantity,unit_cost:v.cost,expected_on:v.expected,note:v.note.trim(),conditions_fingerprint:terms?.fingerprint}),onSuccess:r=>done(r.id)});
 if(!suppliers.length||!products.length)return <p>Сначала нужны {suppliers.length?'':<Link className="fat-link" href="/supply/suppliers">поставщик</Link>}{!suppliers.length&&!products.length?' и ':''}{products.length?'':<Link className="fat-link" href="/products">товар</Link>}.</p>;
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} unsafeCreate reviewHref="/supply/orders" onSubmit={e=>{e.preventDefault();if(!problem&&terms)return save.mutateAsync();}}>
  <Select label="Товар" value={v.sku} onChange={pick('sku')} required><option value="">Выберите товар</option>{products.map(x=><option key={x.id} value={x.id}>{x.name} · {x.code}</option>)}</Select>
  <Select label="Поставщик" value={v.supplier} onChange={pick('supplier')} required><option value="">Выберите поставщика</option>{suppliers.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</Select>
  {conditions.isFetching&&v.sku&&v.supplier&&<p role="status" className="fat-muted">Проверяем условия именно этого товара…</p>}
  {conditions.error&&<ErrorState error={conditions.error} retry={()=>void conditions.refetch()}/>}
  {terms&&<p className="fat-muted">Минимальный заказ {terms.moq===null?'не указан':terms.moq+' шт.'}, кратность {terms.pack_size===null?'не указана':terms.pack_size+' шт.'}, срок {terms.lead_days===null?'не указан':terms.lead_days+' дн.'}.</p>}
  {terms?.reason&&<p className={ship.warn} role="status">{terms.reason}. Можно подготовить черновик; согласование будет доступно после сверки. <Link className="fat-link" href={terms.settings_href}>Параметры закупки</Link> · <Link className="fat-link" href={terms.assignment_href}>Условия поставщика</Link></p>}
  {primary&&<p className="fat-muted">{primary.supplier.id===v.supplier?'Это актуальный основной поставщик товара':'Актуальный основной поставщик товара — '+primary.supplier.name} (раздел <Link className="fat-link" href="/supply/sourcing">«Кто поставляет»</Link>).</p>}
  <div className={styles.three}><label>Количество, шт.<input type="number" min={1} max={10000000} value={v.quantity} onChange={set('quantity')} required aria-invalid={!!problem&&!!v.quantity}/></label>
   <label>Цена за шт., ₽<input type="number" min={0.01} step={0.01} value={v.cost} onChange={set('cost')} required/></label>
   <DateInput label="Ждём к" min={data.today} value={v.expected} onChange={set('expected')} required/></div>
  {problem&&v.quantity&&terms&&<p className={ship.warn}>{problem}.{terms.moq!==null&&terms.pack_size!==null&&<> <button type="button" className={"fat-link-button "+own.link} onClick={()=>setV({...v,quantity:String(roundUp(quantity,terms))})}>Поставить {roundUp(quantity,terms)} шт.</button></>}</p>}
  {price(v.supplier,v.sku)&&<p className="fat-muted">Цена подставлена из последнего КП с доставкой и пошлинами: {rub(price(v.supplier,v.sku))} за шт.</p>}
  <label>Комментарий<textarea rows={2} value={v.note} onChange={set('note')} maxLength={2000} placeholder="Например: под акцию в ноябре"/></label>
  {total>0&&<p><b>Сумма заказа: {rub(total)}</b>. Черновик не запускает оплату и отправку поставщику.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!!problem||!terms||conditions.isFetching}>Создать заказ</Button></GuardedForm>;}

function ActForm({order:o,kind,today,cost,done}:Ask&{today:string;cost:boolean;done:()=>void}){
 const [v,setV]=useState(()=>({date:o.expected_on<today?today:o.expected_on,note:'',received:String(o.outstanding),defective:'0',expires:'',lot:'',close:false,quantity:String(o.quantity)}));
 const set=(k:'date'|'note'|'received'|'defective'|'expires'|'lot'|'quantity')=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const received=Number(v.received),defective=Number(v.defective||0),close=received>=o.outstanding||v.close,short=kind==='receive'&&close&&received<o.outstanding;
 const save=useMutation({mutationFn:()=>kind==='receive'
  ?api('/purchase-orders/'+o.id+'/receipt','POST',{version:o.version,received,defective,expires_on:v.expires,lot:v.lot.trim(),note:v.note.trim(),close_order:close})
  :api('/purchase-orders/'+o.id,'PATCH',{version:o.version,action:kind,note:v.note.trim(),...((kind==='approve'||kind==='refresh_conditions')&&o.conditions?{conditions_fingerprint:o.conditions.fingerprint}:{}),...(kind==='refresh_conditions'?{quantity:Number(v.quantity)}:{}),...(kind==='reschedule'?{expected_on:v.date}:{})}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref="/supply/orders" onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <p><b>{o.sku_name}</b> · {o.supplier_name} · {o.quantity} шт.{cost&&o.total&&<> на {rub(o.total)}</>}{o.accepted>0&&<>, принято {o.accepted}</>}</p>
  {kind==='approve'&&<p className="fat-muted">После согласования финансы получат задачу подготовить оплату. Если в правилах согласования для такой суммы нужен маршрут, сначала его пройдите в разделе <Link className="fat-link" href="/tasks/approvals">Согласования</Link>.</p>}
  {kind==='refresh_conditions'&&<><p className="fat-muted">Проверьте текущие условия товара и количество. Обновление сохранит новые основания и потребует согласования текущей версии заказа.</p>{o.conditions&&<p>Минимальный заказ {o.conditions.moq??'—'} шт., кратность {o.conditions.pack_size??'—'} шт., срок {o.conditions.lead_days??'—'} дн.</p>}<label>Количество по текущим условиям, шт.<input type="number" min={1} max={10000000} value={v.quantity} onChange={set('quantity')} required/></label></>}
  {kind==='ship'&&<p className="fat-muted">Отметьте, когда поставщик отгрузил товар. После этого станет доступна приёмка.</p>}
  {kind==='cancel'&&<p className="fat-muted">Связанные задачи на согласование, оплату и перенос закроются. Запись останется в истории.</p>}
  {kind==='reschedule'&&<><DateInput label="Новая дата" value={v.date} onChange={set('date')} required/>
   {v.date>o.expected_on&&<><p className={ship.warn}>Поставка сдвигается позже — закупщику будет поставлена задача разобрать перенос, а прогноз запаса пересчитается.</p><RiskNote o={o} date={v.date} today={today}/></>}</>}
  {kind==='receive'&&<><div className={styles.pair}><HelpField help={{id:'receipt.received'}}>Получено всего, включая брак, шт.<input type="number" step={1} min={1} max={o.outstanding} value={v.received} onChange={set('received')} required/></HelpField>
    <HelpField help={{id:'receipt.defective'}}>Из них брак, шт.<input type="number" step={1} min={0} max={received||0} value={v.defective} onChange={set('defective')}/></HelpField></div>
   <div className={styles.pair}><label>Партия<input value={v.lot} onChange={set('lot')} required maxLength={120} placeholder="Номер партии с упаковки"/></label>
    <DateInput help={{id:'receipt.expires'}} label="Годен до" min={plus(today,1)} value={v.expires} onChange={set('expires')} required/></div>
   <HelpField help={{id:'receipt.close-order'}} className={ship.check}><input type="checkbox" checked={close} onChange={e=>setV({...v,close:e.target.checked})} disabled={received>=o.outstanding}/>Заказ закрыт, больше по нему ничего не придёт</HelpField>
   {received>0&&<p className="fat-muted">На склад добавится {Math.max(0,received-defective)} годных шт.</p>}
   {short&&<p className={ship.warn}>Принято меньше заказанного на {o.outstanding-received} шт. Логисту будет поставлена задача сверить недостачу.</p>}
   {defective>0&&<p className={ship.warn}>Закупщику будет поставлена задача подготовить претензию по браку.</p>}</>}
  <label>{kind==='reschedule'?'Причина переноса':'Комментарий'}<textarea rows={2} value={v.note} onChange={set('note')} maxLength={2000} required={kind==='reschedule'||kind==='cancel'} minLength={kind==='reschedule'||kind==='cancel'?3:undefined}/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{kind==='cancel'?'Отменить заказ':kind==='receive'?'Принять на склад':LABELS[kind]}</Button></GuardedForm>;}

import {HelpField} from '../../ui/ContextHelp';
