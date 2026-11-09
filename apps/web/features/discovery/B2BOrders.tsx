'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {useSession} from '../workspace/AppShell';
import {EntityHeader,Button,Badge,DateInput,Select,ErrorState,EmptyState,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {SearchInput} from '../../ui/SearchInput';
import styles from './B2BOrders.module.css';

type Line={sku_id:string;sku_version:number;name:string;code:string;quantity:number;unit_price:string;shipped_quantity:number;remaining_quantity:number};
type Allocation={id:string;source_ref:string;occurred_on:string;void?:boolean;quantity?:number;sku_id?:string;amount?:string;cash_entry_id?:string};
export type CustomerOrder={id:string;revision:number;status:'draft'|'confirmed'|'completed'|'cancelled';reference:string;customer_id:string;customer:string;deal_id:string;deal:string;source_ref:string;note:string;delivery_on:string;payment_due_on:string;repeat_of:string|null;
 lines:Line[];shipments:Allocation[];payments:Allocation[];can_edit:boolean;can_record_payment:boolean;summary:{total:string;shipped_value:string|null;paid:string|null;known_paid:string;remaining_payment:string|null;receivable:string|null;overdue_receivable:string|null;complete:boolean;warnings:string[];cogs?:string|null;contribution?:string|null};
 history?:{id:string;revision:number;action:string;source_ref:string;note:string;occurred_on:string}[]};
type DealOption={id:string;version:number;title:string;customer:string;customer_id:string};
type Source={id:string;quantity?:number;reference?:string;day?:string;amount?:string;counterparty?:string;source_hash:string};
type Operation='revise'|'confirm'|'cancel'|'shipment'|'payment'|'payment_void'|'shipment_void'|'complete'|'reopen';
type Ask={operation:Operation;target?:string};
const BASE='/v2/b2b/orders';
const statusNames:Record<CustomerOrder['status'],string>={draft:'Черновик',confirmed:'Подтверждён',completed:'Отгружен полностью',cancelled:'Отменён'};
const operationNames:Record<Operation,string>={revise:'Исправить черновик заказа',confirm:'Подтвердить условия заказа',cancel:'Отменить заказ',shipment:'Связать складскую отгрузку',payment:'Связать поступление',payment_void:'Отменить связь поступления',shipment_void:'Отменить связь отгрузки',complete:'Заказ отгружен полностью',reopen:'Вернуть заказ на сверку'};
function day(offset=0){const date=new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});return new Date(Date.parse(date+'T12:00:00Z')+offset*86400000).toISOString().slice(0,10)}

export function B2BOrders(){
 const user=useSession(),params=useSearchParams(),cache=useQueryClient();
 const [offset,setOffset]=useState(0),[identity,setIdentity]=useState<string|null>(params.get('order'));
 const [editor,setEditor]=useState<{repeat?:CustomerOrder;edit?:CustomerOrder}|null>(null);
 const deal=params.get('deal'),customer=params.get('customer');
 const query=useQuery({queryKey:['b2b-orders',deal,customer,offset],queryFn:()=>api<{items:CustomerOrder[];has_more:boolean}>(BASE+'?'+new URLSearchParams({offset:String(offset),...(deal?{deal_id:deal}:{}),...(customer?{customer_id:customer}:{})}))});
 const saved=(id:string)=>{setEditor(null);setIdentity(id);void cache.invalidateQueries({queryKey:['b2b-orders']})};
 return <div className={styles.workspace}><EntityHeader title="Заказы B2B" description="Позиции заказа, согласованные цены, складские отгрузки и привязанные поступления" action={user.permissions.includes('crm.write')?<Button onClick={()=>setEditor({})}>Новый заказ клиента</Button>:undefined} menu={<><Link className="fat-button fat-button-ghost" href="/sales/b2b">Запуски B2B</Link>{user.permissions.includes('crm.read')&&<Link className="fat-button fat-button-ghost" href="/sales/clients">Клиенты и сделки</Link>}</>}/>
  {(deal||customer)&&<p className="fat-muted">Показаны заказы выбранной сделки или клиента. <Link className="fat-link" href="/sales/b2b/orders">Все заказы</Link></p>}
  <p className="fat-muted">Отгрузки связываются с уже проведённым складским выбытием. Поступление связывает финансист по документу и клиенту. Новых движений склада и денег эти действия не создают.</p>
  {query.isPending?<Skeleton/>:query.error&&!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
   {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
   {query.data.items.length?<section className={styles.grid} aria-label="Заказы клиентов">{query.data.items.map(order=><article className="fat-panel" key={order.id}><div className={styles.heading}><h2>{order.reference}</h2><Badge tone={order.status==='completed'?'success':'neutral'}>{statusNames[order.status]}</Badge></div><p><strong>{order.customer}</strong> · {order.deal}</p><OrderMetrics order={order}/><p className="fat-muted">Поставка {order.delivery_on} · оплата {order.payment_due_on}</p>{order.repeat_of&&<p className="fat-muted">Повторный заказ</p>}{!order.summary.complete&&<p className="fat-notice">Есть изменившиеся источники — нужна сверка.</p>}<Button variant="secondary" onClick={()=>setIdentity(order.id)}>Открыть заказ</Button></article>)}</section>:<EmptyState title="Заказов клиентов пока нет" description="Создайте клиента и сделку, затем внесите товарные позиции и согласованные цены. Отгрузки и деньги подтверждаются отдельно."/>}
   <div className={styles.actions}><Button variant="secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-25))}>Предыдущие заказы</Button><Button variant="secondary" disabled={!query.data.has_more} onClick={()=>setOffset(offset+25)}>Следующие заказы</Button><Button variant="ghost" onClick={()=>void query.refetch()}>Обновить</Button></div>
  </>}
  <GuardedDialog open={editor!==null} onOpenChange={open=>{if(!open)setEditor(null)}} title={editor?.edit?'Исправить черновик заказа':editor?.repeat?'Повторный заказ клиента':'Новый заказ клиента'}>{editor&&<OrderForm key={editor.edit?.id??editor.repeat?.id??'new'} initialDeal={deal} repeat={editor.repeat} edit={editor.edit} onSaved={saved}/>}</GuardedDialog>
  <GuardedDialog open={identity!==null} onOpenChange={open=>{if(!open)setIdentity(null)}} title="Заказ клиента">{identity&&<OrderDetails id={identity} repeat={order=>{setIdentity(null);setEditor({repeat:order})}} edit={order=>{setIdentity(null);setEditor({edit:order})}}/>}</GuardedDialog>
 </div>;
}

function OrderMetrics({order}:{order:CustomerOrder}){const s=order.summary;return <dl className={styles.metrics}><div><dt>Заказ</dt><dd>{money(s.total)}</dd></div><div><dt>Отгружено</dt><dd>{s.shipped_value===null?'Нужна сверка':money(s.shipped_value)}</dd></div><div><dt>Связано оплат</dt><dd>{s.paid===null?'Нужна сверка':money(s.paid)}</dd></div><div><dt>Дебиторская задолженность</dt><dd>{s.receivable===null?'Неизвестна':money(s.receivable)}</dd></div>{'contribution' in s&&<div><dt>Оценка вклада по зарегистрированной себестоимости</dt><dd>{s.contribution===null?'Себестоимость не подтверждена':money(s.contribution)}</dd></div>}</dl>}

type DraftLine={product:CatalogValue|null;quantity:string;price:string};
function OrderForm({initialDeal,repeat,edit,onSaved}:{initialDeal:string|null;repeat?:CustomerOrder;edit?:CustomerOrder;onSaved:(id:string)=>void}){
 const identity=useRequestIdentity();const [deal,setDeal]=useState<DealOption|null>(null),[q,setQ]=useState(''),[search,setSearch]=useState(''),[offset,setOffset]=useState(0);
 const sourceOrder=edit??repeat;
 const [v,setV]=useState({reference:edit?.reference??'',source_ref:edit?.source_ref??'',note:'',delivery_on:edit?.delivery_on??day(7),payment_due_on:edit?.payment_due_on??day(7)});
 const [lines,setLines]=useState<DraftLine[]>(sourceOrder?sourceOrder.lines.map(l=>({product:{id:l.sku_id,version:l.sku_version,name:l.name,code:l.code,status:'active'},quantity:String(l.quantity),price:l.unit_price})):[{product:null,quantity:'1',price:''}]);
 const selected=sourceOrder?.deal_id??initialDeal;
 const options=useQuery({queryKey:['b2b-order-deals',search,offset],queryFn:()=>api<{items:DealOption[];has_more:boolean}>(BASE+'/deal-options?'+new URLSearchParams({q:search,offset:String(offset)}))});
 const exact=useQuery({queryKey:['b2b-order-deal',selected],queryFn:()=>api<{items:DealOption[]}>(BASE+'/deal-options?identity='+encodeURIComponent(selected!)),enabled:!!selected&&!deal});
 const chosen=deal??exact.data?.items[0]??null;
 const change=(index:number,changes:Partial<DraftLine>)=>setLines(values=>values.map((line,i)=>i===index?{...line,...changes}:line));
 const draft={deal_id:chosen?.id,deal_version:chosen?.version,...v,repeat_of:repeat?.id??null,lines:lines.map(l=>({sku_id:l.product?.id,sku_version:l.product?.version,quantity:Number(l.quantity),unit_price:l.price}))};
 const verify=useMutation({mutationFn:()=>Promise.all(lines.map(line=>line.product?api<CatalogValue>('/catalog-options/'+encodeURIComponent(line.product.id)):Promise.resolve(null))),onSuccess:values=>setLines(current=>current.map((line,index)=>values[index]?.id===line.product?.id?{...line,product:values[index]}:line))});
 const save=useMutation({mutationFn:()=>edit?api<CustomerOrder>(BASE+'/'+edit.id+'/events','POST',identity({revision:edit.revision,action:'revise',source_ref:v.source_ref,note:v.note,occurred_on:day(),delivery_on:v.delivery_on,payment_due_on:v.payment_due_on,lines:draft.lines},'request_key')):api<CustomerOrder>(BASE,'POST',identity(draft,'request_key')),onSuccess:order=>onSaved(order.id)});
 return <GuardedForm draft={draft} busy={save.isPending||verify.isPending} error={save.error} unsafeCreate clean={save.isSuccess} reviewHref="/sales/b2b/orders" className={styles.form} onSubmit={()=>save.mutateAsync()}>
  {repeat&&<p className="fat-notice">Повтор заказа {repeat.reference}. Проверьте заново количество, цены и основания условий.</p>}
  <SearchInput label="Поиск сделки для заказа" value={q} onValueChange={setQ} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();setSearch(q.trim());setOffset(0)}}}/><Button type="button" variant="secondary" onClick={()=>{setSearch(q.trim());setOffset(0)}}>Найти сделку</Button>
  <Select label="Сделка заказа" disabled={!!edit} required value={chosen?.id??''} onChange={e=>setDeal(options.data?.items.find(d=>d.id===e.target.value)??null)}><option value="">Выберите сделку</option>{chosen&&!options.data?.items.some(d=>d.id===chosen.id)&&<option value={chosen.id}>{chosen.customer} · {chosen.title}</option>}{options.data?.items.map(d=><option key={d.id} value={d.id}>{d.customer} · {d.title}</option>)}</Select>
  {(options.error||exact.error)&&<ErrorState error={options.error??exact.error}/>}
  <div className={styles.actions}><Button type="button" variant="ghost" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-10))}>Предыдущие сделки</Button><Button type="button" variant="ghost" disabled={!options.data?.has_more} onClick={()=>setOffset(offset+10)}>Следующие сделки</Button></div>
  <label>Номер заказа клиента<input readOnly={!!edit} required minLength={3} maxLength={120} value={v.reference} onChange={e=>setV({...v,reference:e.target.value})}/></label>
  {lines.map((line,index)=><fieldset className={styles.line} key={index}><legend>Позиция {index+1}</legend><CatalogField label={'Товар позиции '+(index+1)} value={line.product} onChange={product=>change(index,{product})} exclude={lines.filter((_,i)=>i!==index).flatMap(l=>l.product?[l.product.id]:[])}/><div className={styles.pair}><label>Количество, единиц каталога<input type="number" min={1} max={1000000} step={1} required value={line.quantity} onChange={e=>change(index,{quantity:e.target.value})}/></label><label>Согласованная цена за единицу, ₽<input type="number" min="0.01" step="0.01" max={1000000000} required value={line.price} onChange={e=>change(index,{price:e.target.value})}/></label></div>{lines.length>1&&<Button type="button" variant="ghost" onClick={()=>setLines(values=>values.filter((_,i)=>i!==index))}>Убрать позицию {index+1}</Button>}</fieldset>)}
  <Button type="button" variant="secondary" disabled={lines.length>=50} onClick={()=>setLines([...lines,{product:null,quantity:'1',price:''}])}>Добавить позицию</Button>
  <Button type="button" variant="ghost" disabled={verify.isPending||lines.every(l=>!l.product)} onClick={()=>verify.mutate()}>Проверить актуальные товары</Button>{verify.error&&<ErrorState error={verify.error}/>}
  <div className={styles.pair}><DateInput label="Дата поставки клиенту" required value={v.delivery_on} onChange={e=>setV({...v,delivery_on:e.target.value})}/><DateInput label="Срок оплаты клиентом" required value={v.payment_due_on} onChange={e=>setV({...v,payment_due_on:e.target.value})}/></div>
  <label>Основание согласованных условий<input required minLength={3} maxLength={1000} value={v.source_ref} onChange={e=>setV({...v,source_ref:e.target.value})}/></label><label>{edit?'Причина исправления':'Комментарий к заказу'}<textarea required={!!edit} minLength={edit?3:undefined} maxLength={2000} value={v.note} onChange={e=>setV({...v,note:e.target.value})}/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||verify.isPending||!chosen||lines.some(l=>!l.product?.version||l.product.status!=='active')}>Сохранить черновик заказа</Button>
 </GuardedForm>;
}

function OrderDetails({id,repeat,edit}:{id:string;repeat:(order:CustomerOrder)=>void;edit:(order:CustomerOrder)=>void}){
 const cache=useQueryClient(),user=useSession(),[ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['b2b-order',id],queryFn:()=>api<CustomerOrder>(BASE+'/'+encodeURIComponent(id))});
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const order=query.data;const done=()=>{setAsk(null);void query.refetch();void cache.invalidateQueries({queryKey:['b2b-orders']})};
 return <div className={styles.workspace}><div className={styles.heading}><h2>{order.reference}</h2><Badge>{statusNames[order.status]}</Badge></div><p><strong>{order.customer}</strong> · {order.deal}</p><OrderMetrics order={order}/>
  {order.summary.warnings.map(message=><p className="fat-notice" key={message}>{message}</p>)}
  <p className="fat-muted">Дебиторская задолженность — стоимость отгруженного минус связанные поступления. До оплаты всего заказа осталось {order.summary.remaining_payment===null?'уточнить после сверки':money(order.summary.remaining_payment)}. Просроченная задолженность: {order.summary.overdue_receivable===null?'неизвестна':money(order.summary.overdue_receivable)}.</p>
  {'contribution' in order.summary&&<p className="fat-muted">Оценка вклада использует зарегистрированную себестоимость каталога на дату отгрузки, до общих расходов и налогов. Стоимость фактически отпущенных партий может отличаться; эта оценка не проводится в P&amp;L.</p>}
  <section><h3>Позиции и согласованные цены</h3><ul className={styles.lines}>{order.lines.map(line=><li key={line.sku_id}><strong>{line.name}</strong><span>{line.code} · {number(line.quantity)} × {money(line.unit_price)}</span><span>Отгружено {number(line.shipped_quantity)}; осталось {number(line.remaining_quantity)} шт.</span></li>)}</ul></section>
  <p>Поставка {order.delivery_on}; оплата {order.payment_due_on}. Основание: {order.source_ref}.</p>
  {user.permissions.includes('crm.read')&&<Link className="fat-link" href={'/sales/clients?deal='+order.deal_id}>Сделка в CRM</Link>}
  {!ask&&<div className={styles.actions}>
   {order.can_edit&&order.status==='draft'&&<><Button onClick={()=>setAsk({operation:'confirm'})}>Подтвердить условия</Button><Button variant="secondary" onClick={()=>edit(order)}>Изменить черновик</Button></>}
   {order.can_edit&&order.status==='confirmed'&&<><Button onClick={()=>setAsk({operation:'shipment'})}>Связать отгрузку</Button><Button variant="secondary" onClick={()=>setAsk({operation:'complete'})}>Заказ выполнен</Button></>}
   {order.can_record_payment&&['confirmed','completed'].includes(order.status)&&<Button onClick={()=>setAsk({operation:'payment'})}>Связать поступление</Button>}
   {order.can_edit&&order.status==='completed'&&<><Button disabled={!order.summary.complete} onClick={()=>repeat(order)}>Повторить заказ</Button><Button variant="secondary" onClick={()=>setAsk({operation:'reopen'})}>Вернуть на сверку</Button></>}
   {order.can_edit&&['draft','confirmed'].includes(order.status)&&<Button variant="secondary" onClick={()=>setAsk({operation:'cancel'})}>Отменить заказ</Button>}
   <Button variant="ghost" onClick={()=>void query.refetch()}>Обновить источники</Button>
  </div>}
  {ask&&<EventForm key={ask.operation+':'+(ask.target??'')+':'+order.revision} order={order} ask={ask} done={done}/>}
  <AllocationList title="Связанные отгрузки" rows={order.shipments} canVoid={order.can_edit&&order.status==='confirmed'} onVoid={target=>setAsk({operation:'shipment_void',target})}/>
  <AllocationList title="Связанные поступления" rows={order.payments} canVoid={order.can_record_payment&&order.status!=='cancelled'} onVoid={target=>setAsk({operation:'payment_void',target})}/>
  <details><summary>История и основания ({order.history?.length??0})</summary><ol>{order.history?.map(item=><li key={item.id}>{item.occurred_on} · {item.action==='created'?'Создан заказ':operationNames[item.action as Operation]??item.action}<p>{item.source_ref} · {item.note}</p></li>)}</ol></details>
 </div>;
}

function AllocationList({title,rows,canVoid,onVoid}:{title:string;rows:Allocation[];canVoid:boolean;onVoid:(id:string)=>void}){return <section><h3>{title}</h3>{rows.length?<ul className={styles.lines}>{rows.map(row=><li key={row.id}><span>{row.occurred_on} · {row.source_ref}</span><strong>{row.amount!==undefined?money(row.amount):number(row.quantity)+' шт.'}{row.void?' · связь отменена':''}</strong>{canVoid&&!row.void&&<Button variant="ghost" onClick={()=>onVoid(row.id)}>Отменить связь</Button>}</li>)}</ul>:<p className="fat-muted">Связей пока нет.</p>}</section>}

function EventForm({order,ask,done}:{order:CustomerOrder;ask:Ask;done:()=>void}){
 const user=useSession(),identity=useRequestIdentity(),[sku,setSku]=useState(order.lines[0]?.sku_id??''),[source,setSource]=useState<Source|null>(null),[offset,setOffset]=useState(0),[q,setQ]=useState(''),[search,setSearch]=useState(''),[confirmed,setConfirmed]=useState(false);
 const [v,setV]=useState({quantity:'1',amount:'',source_ref:'',note:'',occurred_on:day()});
 const linking=ask.operation==='payment'||ask.operation==='shipment';
 const options=useQuery({queryKey:['b2b-order-sources',ask.operation,sku,search,offset],queryFn:()=>api<{items:Source[];has_more:boolean}>(BASE+(ask.operation==='payment'?'/cash-options?'+new URLSearchParams({q:search,offset:String(offset)}):'/issue-options?'+new URLSearchParams({sku_id:sku,offset:String(offset)}))),enabled:linking});
 const body={revision:order.revision,action:ask.operation,source_ref:v.source_ref,note:v.note,occurred_on:ask.operation==='payment'?source?.day??v.occurred_on:v.occurred_on,
  ...(ask.operation==='shipment'?{sku_id:sku,quantity:Number(v.quantity),inventory_issue_id:source?.id,source_hash:source?.source_hash}:{}),
  ...(ask.operation==='payment'?{cash_entry_id:source?.id,source_hash:source?.source_hash,amount:v.amount,customer_id:order.customer_id,attribution:confirmed?'confirmed_customer_order':null}:{}),
  ...(ask.target?{target_event_id:ask.target}:{})};
 const save=useMutation({mutationFn:()=>api(BASE+'/'+order.id+'/events','POST',identity(body,'request_key')),onSuccess:done});
 return <GuardedForm draft={body} busy={save.isPending} error={save.error} unsafeCreate clean={save.isSuccess} reviewHref={'/sales/b2b/orders?order='+order.id} className={styles.form} onSubmit={()=>save.mutateAsync()}>
  <h3>{operationNames[ask.operation]}</h3>
  {ask.operation==='shipment'&&<Select label="Товар отгрузки" value={sku} onChange={e=>{setSku(e.target.value);setSource(null);setOffset(0)}}>{order.lines.map(line=><option key={line.sku_id} value={line.sku_id}>{line.name} · осталось {line.remaining_quantity} шт.</option>)}</Select>}
  {ask.operation==='shipment'&&user.permissions.includes('procurement.read')&&<p><Link className="fat-link" href={'/supply/issues?sku='+encodeURIComponent(sku)} target="_blank" rel="noopener noreferrer">Оформить отпуск со склада</Link>. Проведённый отпуск можно связать с этим заказом.</p>}
  {ask.operation==='payment'&&<><SearchInput label="Поиск поступления по контрагенту" value={q} onValueChange={setQ} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();setSearch(q.trim());setOffset(0)}}}/><Button variant="secondary" type="button" onClick={()=>{setSearch(q.trim());setOffset(0)}}>Найти поступление</Button></>}
  {linking&&<><Select label={ask.operation==='payment'?'Проверенное поступление':'Проведённое складское выбытие'} required value={source?.id??''} onChange={e=>setSource(options.data?.items.find(item=>item.id===e.target.value)??null)}><option value="">Выберите источник</option>{source&&!options.data?.items.some(item=>item.id===source.id)&&<option value={source.id}>{source.counterparty??source.reference} · {source.amount!==undefined?money(source.amount):number(source.quantity)+' шт.'}</option>}{options.data?.items.map(item=><option key={item.id} value={item.id}>{item.counterparty??item.reference} · {item.day??''} · {item.amount!==undefined?money(item.amount):number(item.quantity)+' шт.'}</option>)}</Select>
   {options.error&&<ErrorState error={options.error}/>}<div className={styles.actions}><Button type="button" variant="ghost" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-25))}>Более новые источники</Button><Button type="button" variant="ghost" disabled={!options.data?.has_more} onClick={()=>setOffset(offset+25)}>Более ранние источники</Button></div>
  </>}
  {ask.operation==='shipment'&&<label>Количество из складского документа<input type="number" required min={1} max={1000000} step={1} value={v.quantity} onChange={e=>setV({...v,quantity:e.target.value})}/></label>}
  {ask.operation==='payment'&&<><label>Сумма, относящаяся к заказу, ₽<input type="number" required min="0.01" step="0.01" value={v.amount} onChange={e=>setV({...v,amount:e.target.value})}/></label><p className="fat-muted">Дата поступления: {source?.day??'выберите источник'}.</p><label className={styles.check}><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>Подтверждаю: выбранное поступление относится к клиенту {order.customer} и заказу {order.reference}</label></>}
  {ask.operation!=='payment'&&<DateInput label="Дата фактического действия" value={v.occurred_on} max={day()} required onChange={e=>setV({...v,occurred_on:e.target.value})}/>}
  <label>Документ или основание<input required minLength={3} maxLength={1000} value={v.source_ref} onChange={e=>setV({...v,source_ref:e.target.value})}/></label><label>Результат или причина<textarea required minLength={3} maxLength={2000} value={v.note} onChange={e=>setV({...v,note:e.target.value})}/></label>
  {ask.operation.endsWith('_void')&&<p className="fat-notice">Отменяется только связь с заказом. Исходное поступление или складское выбытие остаётся в своём журнале.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||linking&&!source||ask.operation==='payment'&&!confirmed}>Сохранить действие</Button>
 </GuardedForm>;
}
