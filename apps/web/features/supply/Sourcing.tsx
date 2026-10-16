'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from './Suppliers.module.css';
import own from './Lots.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Binding={id:string;version:number;supplier_id:string;supplier:string;supplier_blocked:boolean;assignment:'primary'|'reserve'|'unassigned';role:string;state:'active'|'suspended';
 lead_days:number|null;moq:number|null;pack_units:number|null;conditions:string;source_ref:string;effective_on:string;price:string|null};
type Item={sku_id:string;sku_version:number;name:string;code:string;state:'none'|'single'|'covered';state_name:string;primary_id:string|null;bindings:Binding[]};
type Supplier={id:string;name:string;version:number;lead_days:number;moq:number;pack_size:number};
type Data={items:Item[];suppliers:Supplier[];prices:{supplier_id:string;sku_id:string;unit:string}[];summary:Record<Item['state'],number>;today:string;can:{write:boolean}};
const TONE:Record<Item['state'],'neutral'|'warning'|'success'|'error'>={none:'error',single:'warning',covered:'success'};
/** Terms in words; the supplier's general terms fill what the product leaves empty. */
export function terms(b:{lead_days:number|null;moq:number|null;pack_units:number|null},s?:{lead_days:number;moq:number;pack_size:number}){
 const lead=b.lead_days??s?.lead_days,moq=b.moq??s?.moq,pack=b.pack_units??s?.pack_size;
 return [lead!=null&&`срок ${lead} дн.`,moq!=null&&`от ${moq} шт.`,pack!=null&&pack>1&&`кратно ${pack}`].filter(Boolean).join(' · ');}
/** What happens to the current primary supplier when another one becomes primary. */
export function replaces<B extends {id:string;supplier_id:string}>(item:{primary_id:string|null;bindings:B[]},supplier:string,role:string){
 if(role!=='primary'||!item.primary_id)return null;const current=item.bindings.find(b=>b.id===item.primary_id);return current&&current.supplier_id!==supplier?current:null;}
type Ask={item:Item;binding?:Binding};
/** Who supplies each product: primary and reserve suppliers with the terms for it. */
export function Sourcing({supplier,sku}:{supplier?:string;sku?:string}={}){const client=useQueryClient();const [view,setView]=useState(supplier||sku?'all':'attention');const [q,setQ]=useState('');const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['sourcing'],queryFn:()=>api<Data>('/v2/supply/sourcing')});
 const header=<EntityHeader title="Кто поставляет" description="Основной и резервные поставщики каждого товара и условия именно для него" action={<Link className="fat-button fat-button-secondary" href="/supply/suppliers">Поставщики</Link>}/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary,by=Object.fromEntries(d.suppliers.map(x=>[x.id,x]));
 const groups:[string,string,(i:Item)=>boolean][]=[['attention','Без резерва',i=>i.state!=='covered'],['none','Без основного',i=>i.state==='none'],['all','Все',()=>true]];
 const words=q.toLowerCase().split(/\s+/).filter(Boolean);
 const shown=d.items.filter(i=>!supplier||i.bindings.some(b=>b.supplier_id===supplier)).filter(i=>!sku||i.sku_id===sku).filter(groups.find(g=>g[0]===view)![2]).filter(i=>words.every(w=>(i.name+' '+i.code+' '+i.bindings.map(b=>b.supplier).join(' ')).toLowerCase().includes(w)));
 return <>{header}<SectionTabs/>
  <div className={own.tiles}><article data-bad={s.none>0}><span>Нет основного поставщика</span><strong>{s.none}</strong></article><article data-warn={s.single>0}><span>Только основной, без резерва</span><strong>{s.single}</strong></article><article><span>Есть резерв</span><strong>{s.covered}</strong></article></div>
  {sku&&<p className="fat-muted">Показан один товар · <Link className="fat-link" href="/supply/sourcing">все товары</Link></p>}
  {supplier&&<p className="fat-muted">Только товары поставщика «{d.suppliers.find(x=>x.id===supplier)?.name??'—'}» · <Link className="fat-link" href="/supply/sourcing">все товары</Link> · <Link className="fat-link" href={'/supply/suppliers/'+supplier}>карточка поставщика</Link></p>}
  <div className={own.tools}><div className="fat-chips" role="group" aria-label="Товары">{groups.map(([k,label,f])=><button className="fat-control" key={k} aria-pressed={view===k} onClick={()=>setView(k)}>{label} · {d.items.filter(f).length}</button>)}</div>
   <input type="search" value={q} onChange={e=>setQ(e.target.value)} placeholder="Товар, артикул или поставщик" aria-label="Поиск товара"/></div>
  <p className="fat-muted">Заказы и рекомендации закупки опираются на основного поставщика. Резервный нужен, если основной сорвёт поставку. Условия для товара важнее общих условий поставщика: пустое поле берётся из карточки поставщика.</p>
  {shown.length?<ul className={list.list}>{shown.map(i=><li key={i.sku_id} className={list.item}><div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={'/products/'+i.sku_id+'/supply'}><strong>{i.name}</strong></Link><Badge tone={TONE[i.state]}>{i.state_name}</Badge></div>
   <small className={list.meta}><span>{i.code}</span></small>
   {i.bindings.length>0&&<ul className={styles.history}>{i.bindings.map(b=><li key={b.id} className={b.state!=='active'||b.supplier_blocked?own.off:undefined}><b>{b.role}{b.state!=='active'?' · приостановлен':''}{b.supplier_blocked?' · поставщик заблокирован':''}:</b> <Link className="fat-link" href={'/supply/suppliers/'+b.supplier_id}>{b.supplier}</Link>
    {terms(b,by[b.supplier_id])&&<> · {terms(b,by[b.supplier_id])}</>}{b.price&&<> · по КП {Number(b.price).toLocaleString('ru-RU')} ₽/шт.</>}{b.conditions&&<> · {b.conditions}</>}
    {d.can.write&&<button type="button" className={"fat-link-button "+(own.link)} onClick={()=>setAsk({item:i,binding:b})}>изменить</button>}</li>)}</ul>}
  </div><div className={list.actions}>{d.can.write&&<Button variant={i.state==='none'?'primary':'secondary'} onClick={()=>setAsk({item:i})}>{i.state==='none'?'Назначить поставщика':'Добавить поставщика'}</Button>}</div></li>)}</ul>
   :<EmptyState title={d.items.length?'Здесь пусто':'Товаров нет'} description="В этом фильтре товаров нет."/>}
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={ask?.binding?'Условия поставщика для товара':'Поставщик товара'}>{ask&&<Form {...ask} data={d} done={()=>{setAsk(null);void client.invalidateQueries({queryKey:['sourcing']});}}/>}</Dialog>
 </>;}
function Form({item,binding:b,data,done}:Ask&{data:Data;done:()=>void}){
 const taken=new Set(item.bindings.map(x=>x.supplier_id));const free=data.suppliers.filter(s=>b?s.id===b.supplier_id:!taken.has(s.id));
 const [v,setV]=useState(()=>({supplier:b?.supplier_id??free[0]?.id??'',role:b?.assignment??(item.primary_id?'reserve':'primary'),active:b?b.state==='active':true,lead:b?.lead_days==null?'':String(b.lead_days),moq:b?.moq==null?'':String(b.moq),pack:b?.pack_units==null?'':String(b.pack_units),conditions:b?.conditions??'',source:b?.source_ref??'',on:data.today}));
 const s=data.suppliers.find(x=>x.id===v.supplier),old=replaces(item,v.supplier,v.active?v.role:'');
 const num=(x:string)=>x.trim()===''?null:Number(x);
 const save=useMutation({mutationFn:()=>api('/supplier-sku-conditions/pair/'+item.sku_id+'/'+v.supplier,'PUT',{version:b?.version??0,sku_version:item.sku_version,supplier_version:s?.version,assignment:v.role,state:v.active?'active':'suspended',
  lead_days:num(v.lead),moq:num(v.moq),pack_units:num(v.pack),conditions:v.conditions.trim(),source_ref:v.source.trim(),effective_on:v.on,idempotency_key:crypto.randomUUID(),...(old?{replace_primary:{binding_id:old.id,version:item.bindings.find(x=>x.id===old.id)!.version}}:{})}),onSuccess:done});
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 if(!free.length)return <p>Все поставщики уже связаны с этим товаром. Новых можно завести в разделе <Link className="fat-link" href="/supply/suppliers">Поставщики</Link>.</p>;
 return <form className={own.form} onSubmit={e=>{e.preventDefault();save.mutate();}}>
  <p><b>{item.name}</b> · {item.code}</p>
  <div className={styles.pair}><label>Поставщик<select value={v.supplier} onChange={set('supplier')} disabled={!!b}>{free.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
   <label>Роль<select value={v.role} onChange={set('role')}><option value="primary">Основной</option><option value="reserve">Резервный</option><option value="unassigned">Без роли</option></select></label></div>
  {old&&<p className={own.warn}>Сейчас основной — {old.supplier}. После сохранения он станет резервным.</p>}
  {s&&<p className="fat-muted">Общие условия поставщика: срок {s.lead_days} дн., от {s.moq} шт., кратно {s.pack_size}. Заполните, только если для этого товара иначе.</p>}
  <div className={styles.three}><label>Срок, дн.<input type="number" min={0} max={365} value={v.lead} onChange={set('lead')} placeholder={s?String(s.lead_days):''}/></label>
   <label>Мин. партия, шт.<input type="number" min={1} value={v.moq} onChange={set('moq')} placeholder={s?String(s.moq):''}/></label>
   <label>Кратность, шт.<input type="number" min={1} value={v.pack} onChange={set('pack')} placeholder={s?String(s.pack_size):''}/></label></div>
  <label>Особые условия<textarea rows={2} value={v.conditions} onChange={set('conditions')} maxLength={2000} placeholder="Например: отгрузка только по вторникам"/></label>
  <div className={styles.pair}><label>Откуда условия<input value={v.source} onChange={set('source')} required minLength={3} maxLength={200} placeholder="Например: письмо от 10.10, договор 14/26"/></label>
   <label>Действуют с<input type="date" max={data.today} value={v.on} onChange={set('on')} required/></label></div>
  {b&&<label className={own.check}><input type="checkbox" checked={v.active} onChange={e=>setV({...v,active:e.target.checked})}/>Работаем с поставщиком по этому товару</label>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!s}>Сохранить</Button></form>;}
