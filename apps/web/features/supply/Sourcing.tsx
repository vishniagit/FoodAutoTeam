'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {productHref} from '../../lib/productContext';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useSupplyRequest} from './useSupplyRequest';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import list from './SupplyOperations.module.css';
import {SupplyDialog as Dialog,SupplySummary,SupplyToolbar,useSupplyGuard,useSupplyScope,supplyMatches} from './SupplyWorkspace';
import styles from './Suppliers.module.css';
import own from './Lots.module.css';
import {ProductScope} from '../products/ProductScope';
import {stateCounts} from '../../lib/productContext';
type Binding={id:string;version:number;supplier_id:string;supplier:string;supplier_blocked:boolean;assignment:'primary'|'reserve'|'unassigned';role:string;state:'active'|'suspended';
 outdated?:boolean;source_state?:string;lead_days:number|null;moq:number|null;pack_units:number|null;conditions:string;source_ref:string;effective_on:string;price:string|null};
type Item={sku_id:string;sku_version:number;name:string;code:string;state:'none'|'single'|'covered';state_name:string;primary_id:string|null;conditions_supplier_id?:string|null;conditions_supplier_name?:string|null;bindings:Binding[]};
type Supplier={id:string;name:string;version:number;lead_days:number;moq:number;pack_size:number};
type Data={items:Item[];suppliers:Supplier[];prices:{supplier_id:string;sku_id:string;unit:string}[];summary:Record<Item['state'],number>;today:string;can:{write:boolean}};
const TONE:Record<Item['state'],'neutral'|'warning'|'success'|'error'>={none:'error',single:'warning',covered:'success'};
const RANK:Record<Item['state'],number>={none:0,single:1,covered:2};
/** Only explicitly registered terms; empty fields remain unknown. */
export function terms(b:{lead_days:number|null;moq:number|null;pack_units:number|null}){
 const lead=b.lead_days,moq=b.moq,pack=b.pack_units;
 return [lead!=null&&`срок ${lead} дн.`,moq!=null&&`от ${moq} шт.`,pack!=null&&pack>1&&`кратно ${pack}`].filter(Boolean).join(' · ');}
/** What happens to the current primary supplier when another one becomes primary. */
export function replaces<B extends {id:string;supplier_id:string}>(item:{primary_id:string|null;bindings:B[]},supplier:string,role:string){
 if(role!=='primary'||!item.primary_id)return null;const current=item.bindings.find(b=>b.id===item.primary_id);return current&&current.supplier_id!==supplier?current:null;}
type Ask={item:Item;binding?:Binding};
/** Who supplies each product: primary and reserve suppliers with the terms for it. */
export function Sourcing(props:{supplier?:string;sku?:string}={}){const scope=useSupplyScope();return <SourcingWorkspace key={scope+'|'+(props.sku??'all')+':'+(props.supplier??'')} {...props}/>;}
function SourcingWorkspace({supplier,sku}:{supplier?:string;sku?:string}={}){const scope=useSupplyScope(),params=useSearchParams(),client=useQueryClient();const [view,setView]=useState(supplier||sku?'all':'attention');const [q,setQ]=useState('');const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['sourcing',scope],queryFn:()=>api<Data>('/v2/supply/sourcing')});
 const header=<EntityHeader title="Кто поставляет" description="Основной и резервные поставщики каждого товара и условия именно для него" menu={<Link className="fat-link" href="/supply/suppliers">Поставщики</Link>}/>;
 if(query.isPending)return <>{header}{sku&&<ProductScope sku={sku}/>}<Skeleton/></>;
 if(!query.data)return <>{header}{sku&&<ProductScope sku={sku}/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const all=query.data,items=all.items.filter(item=>(!sku||item.sku_id===sku)&&(!supplier||item.bindings.some(binding=>binding.supplier_id===supplier)));
 const d={...all,items,summary:sku||supplier?stateCounts(items,Object.keys(all.summary) as Item['state'][]):all.summary},s=d.summary,columns=sourcingColumns(d,params,setAsk);
 const groups:[string,string,(i:Item)=>boolean][]=[['attention','Требуют внимания',i=>i.state!=='covered'],['none','Нет актуального основного',i=>i.state==='none'],['single','Без резервного',i=>i.state==='single'],['covered','Есть резерв',i=>i.state==='covered'],['all','Все',()=>true]];
 const shown=d.items.filter(i=>!supplier||i.bindings.some(b=>b.supplier_id===supplier)).filter(i=>!sku||i.sku_id===sku).filter(groups.find(g=>g[0]===view)![2]).filter(i=>supplyMatches(q,i.name,i.code,...i.bindings.map(b=>b.supplier)));
 return <>{header}{sku&&<ProductScope sku={sku}/>}
  <SupplySummary items={[{label:'Нет актуального основного',value:s.none,tone:'error'},{label:'Без резервного',value:s.single,tone:'warning'},{label:'Есть резерв',value:s.covered,tone:'success'}]}/>
  {sku&&<p className="fat-muted">Показан один товар · <Link className="fat-link" href="/supply/sourcing">все товары</Link></p>}
  {supplier&&<p className="fat-muted">Только товары поставщика «{d.suppliers.find(x=>x.id===supplier)?.name??'—'}» · <Link className="fat-link" href="/supply/sourcing">все товары</Link> · <Link className="fat-link" href={'/supply/suppliers/'+supplier}>карточка поставщика</Link></p>}
  <SupplyToolbar label="Поиск товара" placeholder="Товар, артикул или поставщик" search={q} onSearch={setQ} view={view} onView={setView} views={groups.map(([k,label,f])=>[k,label,d.items.filter(f).length])} shown={shown.length} total={d.items.length} initialView={supplier||sku?'all':'attention'} reset={()=>{setQ('');setView(supplier||sku?'all':'attention')}}/>
  <details className={own.flowHelp}><summary>Как работают основной и резервный поставщики</summary><p className="fat-muted">Заказы и рекомендации закупки опираются на основного поставщика. Резервный нужен, если основной сорвёт поставку. Для заказа нужны подтверждённые условия именно этого товара. Пустое поле остаётся неизвестным; общие значения поставщика служат подсказкой.</p><p className="fat-muted">Нет основного — назначьте основного поставщика или обновите устаревшие условия. Без резервного — добавьте резервного на случай срыва. Есть резерв — проверьте закупку с актуальными условиями.</p></details>
  {shown.length?<DataTable data={shown} columns={columns} label="Поставщики товаров" stickyColumn="name" cards="sales" rowId={i=>i.sku_id} frameClassName={list.frame+' '+list.sourcing}/>
   :<EmptyState title={d.items.length?'Товаров по этому фильтру нет':'Товаров нет'} description="Назначьте основного и резервного поставщика для товара из реестра." action={d.items.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all');}}>Показать все товары</Button>:<Link className="fat-link" href="/products">Открыть товары</Link>}/>}
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={ask?.binding?'Условия поставщика для товара':'Поставщик товара'}>{ask&&<Form {...ask} data={d} done={()=>{setAsk(null);for(const key of ['sourcing','supply-recommendations','product-supply'])void client.invalidateQueries({queryKey:[key]});}}/>}</Dialog>
 </>;}
/** Columns of the sourcing table: product, state in words, suppliers with their terms and the edit links. */
function sourcingColumns(d:Data,params:Parameters<typeof productHref>[1],setAsk:(a:Ask)=>void):ColumnDef<Item>[]{return [
 {id:'name',header:'Товар',accessorFn:i=>i.name+' '+i.code,cell:({row:{original:i}})=><div className={list.product}><Link className="fat-link" href={productHref(i.sku_id,params,'supply')}>{i.name}</Link><small>{i.code}</small></div>},
 {id:'state',header:'Состояние',accessorFn:i=>RANK[i.state],cell:({row:{original:i}})=><span className={list.state} data-tone={TONE[i.state]}><i aria-hidden="true"/>{i.state_name}</span>},
 {id:'bindings',header:'Поставщики и условия',accessorFn:i=>i.bindings.map(b=>b.supplier).join(' '),enableSorting:false,cell:({row:{original:i}})=><div className={list.bindings}>{i.conditions_supplier_id&&!i.primary_id&&<p>Поставщик из <Link className="fat-link" href={'/supply/parameters?sku='+i.sku_id}>параметров закупки</Link>: {i.conditions_supplier_name}</p>}{i.bindings.length>0?<ul className={styles.history}>{i.bindings.map(b=><li key={b.id} className={b.state!=='active'||b.supplier_blocked?own.off:undefined}><b>{b.role}{b.state!=='active'?' · приостановлен':''}{b.supplier_blocked?' · поставщик заблокирован':''}:</b> <Link className="fat-link" href={'/supply/suppliers/'+b.supplier_id}>{b.supplier}</Link>
    {terms(b)&&<> · {terms(b)}</>}{b.price&&<> · по КП {Number(b.price).toLocaleString('ru-RU')} ₽/шт.</>}{b.conditions&&<> · {b.conditions}</>}{b.outdated&&<> · <span className={list.stale}>{b.source_state==='future'?'будущая дата условий':b.source_state==='invalid'?'проверьте основание условий':'условия не актуальны'}</span></>}
    {d.can.write&&<button type="button" className={"fat-link-button "+own.link+' '+list.bindingAction} onClick={()=>setAsk({item:i,binding:b})}>{b.outdated?'обновить условия':'изменить'}</button>}</li>)}</ul>:!d.can.write&&<span className="fat-muted">—</span>}
  {d.can.write&&<button type="button" className="fat-link-button" onClick={()=>setAsk({item:i})}>{i.state==='none'?'Назначить поставщика':'Добавить поставщика'}</button>}</div>},
];}
function Form({item,binding:b,data,done}:Ask&{data:Data;done:()=>void}){
 const taken=new Set(item.bindings.map(x=>x.supplier_id));const free=data.suppliers.filter(s=>b?s.id===b.supplier_id:!taken.has(s.id));
 const [v,setV]=useState(()=>({supplier:b?.supplier_id??free[0]?.id??'',role:b?.assignment??(item.state==='none'?'primary':'reserve'),active:b?b.state==='active':true,lead:b?.lead_days==null?'':String(b.lead_days),moq:b?.moq==null?'':String(b.moq),pack:b?.pack_units==null?'':String(b.pack_units),conditions:b?.conditions??'',source:b?.source_ref??'',on:b?.effective_on??data.today}));
 const s=data.suppliers.find(x=>x.id===v.supplier),old=replaces(item,v.supplier,v.active?v.role:'');
 const num=(x:string)=>x.trim()===''?null:Number(x);
 const identity=useSupplyRequest();
 const save=useMutation({mutationFn:()=>api('/supplier-sku-conditions/pair/'+item.sku_id+'/'+v.supplier,'PUT',identity({version:b?.version??0,sku_version:item.sku_version,supplier_version:s?.version,assignment:v.role,state:v.active?'active':'suspended',
  lead_days:num(v.lead),moq:num(v.moq),pack_units:num(v.pack),conditions:v.conditions.trim(),source_ref:v.source.trim(),effective_on:v.on,...(old?{replace_primary:{binding_id:old.id,version:item.bindings.find(x=>x.id===old.id)!.version}}:{})})),onSuccess:done});
 useSupplyGuard(v,save.isPending);
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 if(!free.length)return <p>{data.suppliers.length?'Все доступные поставщики уже связаны с этим товаром.':'Нет доступных поставщиков.'} Новых можно завести в разделе <Link className="fat-link" href="/supply/suppliers">Поставщики</Link>.</p>;
 return <form className={own.form} onSubmit={e=>{e.preventDefault();if(!save.isPending)save.mutate();}}><fieldset className={list.fields} disabled={save.isPending}>
  <p><b>{item.name}</b> · {item.code}</p>
  <div className={styles.pair}><Select label="Поставщик" value={v.supplier} onChange={set('supplier')} disabled={!!b}>{free.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</Select>
   <Select label="Роль" value={v.role} onChange={set('role')}><option value="primary">Основной</option><option value="reserve">Резервный</option><option value="unassigned">Без роли</option></Select></div>
  {old&&<p className={own.warn}>Сейчас основной — {old.supplier}. После сохранения он станет резервным.</p>}
  {s&&<p className="fat-muted">Общие условия поставщика: срок {s.lead_days} дн., от {s.moq} шт., кратно {s.pack_size}. Это подсказки. Перенесите подходящие значения и укажите основание, чтобы подтвердить их для товара.</p>}
  {s&&<Button type="button" variant="secondary" onClick={()=>setV({...v,lead:String(s.lead_days),moq:String(s.moq),pack:String(s.pack_size)})}>Перенести общие значения для проверки</Button>}
  <div className={styles.three}><label>Срок, дн.<input type="number" min={0} max={365} value={v.lead} onChange={set('lead')} placeholder={s?String(s.lead_days):''}/></label>
   <label>Мин. партия, шт.<input type="number" min={1} value={v.moq} onChange={set('moq')} placeholder={s?String(s.moq):''}/></label>
   <label>Кратность, шт.<input type="number" min={1} value={v.pack} onChange={set('pack')} placeholder={s?String(s.pack_size):''}/></label></div>
  <label>Особые условия<textarea rows={2} value={v.conditions} onChange={set('conditions')} maxLength={2000} placeholder="Например: отгрузка только по вторникам"/></label>
  <div className={styles.pair}><label>Откуда условия<input value={v.source} onChange={set('source')} required minLength={3} maxLength={200} placeholder="Например: письмо от 10.10, договор 14/26"/></label>
   <DateInput label="Действуют с" max={data.today} value={v.on} onChange={set('on')} required/></div>
  {b&&<label className={own.check}><input type="checkbox" checked={v.active} onChange={e=>setV({...v,active:e.target.checked})}/>Работаем с поставщиком по этому товару</label>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!s}>Сохранить</Button></fieldset></form>;}
