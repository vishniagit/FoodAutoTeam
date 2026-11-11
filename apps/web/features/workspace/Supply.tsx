'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useRef,useState} from 'react';
import {ShoppingBag} from 'lucide-react';
import Link from 'next/link';
import {useRouter,usePathname} from 'next/navigation';
import {useQuery,useMutation} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {number,money} from '../../lib/format';
import {EntityHeader,Button,Tabs,Dialog,ErrorState,EmptyState,Select,DateInput,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
import {SearchInput} from '../../ui/SearchInput';
import {useMobileRows,MobileListMore} from '../../ui/MobileList';
import {SupplyAnalytics} from './SupplyAnalytics';
import styles from './Supply.module.css';
import {ContextHelp} from '../../ui/ContextHelp';
import {GuardedDialog,useFormGuard} from '../../ui/FormGuard';
import {ReplenishmentDetails,type ReplenishmentEvidence,type ProcurementFunding} from './ReplenishmentDetails';
type Recommendation={enough:boolean;id:string;code:string;name:string;version:number;parameter_version?:number|null;stock:number|null;days_stock:string|null;quantity:number|null;estimate_quantity?:number|null;parameters_complete?:boolean;missing_parameters?:string[];reason:string|null;note:string|null;supplier_id:string|null;supplier_version:number|null;supplier_name:string|null;lead_days:number|null;moq:number|null;pack_size:number|null;pipeline?:ReplenishmentEvidence;funding?:ProcurementFunding;recommendation_hash?:string;conditions_fingerprint?:string|null};
type Supplier={id:string;name:string;version:number;moq:number;pack_size:number;lead_days:number};
type Line={sku_id:string;sku_version:number;parameter_version?:number|null;supplier_id:string;supplier_version:number;quantity:number;unit_cost:string;expected_on:string;recommendation_hash?:string;conditions_fingerprint?:string|null};
type Preview={items:{sku:string;supplier:string;quantity:number;unit_cost:string;amount:string;expected_on:string}[];total:string};
const byUrgency=(a:Recommendation,b:Recommendation)=>Number(a.days_stock??Infinity)-Number(b.days_stock??Infinity)||(b.quantity??0)-(a.quantity??0)||a.name.localeCompare(b.name,'ru');
type Filter='all'|'order'|'enough'|'unknown';
const fig=(value:number|string|null|undefined)=>value==null?<span className={styles.none}>—</span>:number(value);
const PARAMETERS='Заполните параметры закупки';
function state(p:Recommendation,missing:boolean){const needs=(p.quantity??0)>0,tone=missing?'slate':!needs?'mint':p.days_stock!==null&&Number(p.days_stock)<14?'rose':'amber';return {tone,label:missing?'Нужны данные':!needs?'Запаса хватает':tone==='rose'?'Запас заканчивается':'Нужно заказать'};}
export function Supply(){
 const user=useSession(),path=usePathname();
 const canOrder=user.permissions.includes('procurement.order.write');
 const [selected,setSelected]=useState<string[]>([]),[wizard,setWizard]=useState(false),[filter,setFilter]=useState<Filter>('all'),[search,setSearch]=useState(''),[detail,setDetail]=useState<Recommendation|null>(null);
 const query=useQuery({queryKey:['supply-recommendations'],queryFn:()=>api<{items:Recommendation[];suppliers:Supplier[];has_more?:boolean;total?:number}>('/v2/supply/recommendations')});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const items=query.data?.items??[];
 const ready=items.filter(p=>p.quantity!==null&&(p.quantity>0||p.enough)).sort(byUrgency),unknown=items.filter(p=>p.quantity===null||(p.quantity===0&&!p.enough)).sort(byUrgency);
 const order=ready.filter(p=>(p.quantity??0)>0),enough=ready.filter(p=>p.quantity===0),missing=new Set(unknown.map(p=>p.id));
 const selectedProducts=order.filter(p=>selected.includes(p.id));
 const rows=(filter==='order'?order:filter==='enough'?enough:filter==='unknown'?unknown:[...ready,...unknown]).filter(p=>textMatches(search,p.name,p.code,p.supplier_name));
 const mobile=useMobileRows(rows,filter+'|'+search,30);
 const toggle=(ids:string[],on:boolean)=>setSelected(current=>on?[...new Set([...current,...ids])]:current.filter(value=>!ids.includes(value)));
 const filters:{value:Filter;label:string;count:number;tone?:string}[]=[{value:'all',label:'Все',count:items.length},{value:'order',label:'Нужно заказать',count:order.length,tone:'amber'},{value:'enough',label:'Запаса хватает',count:enough.length,tone:'mint'},{value:'unknown',label:'Нет данных',count:unknown.length,tone:'slate'}];
 const pageOrder=mobile.rows.filter(p=>(p.quantity??0)>0).map(p=>p.id),incomplete=items.filter(p=>p.parameters_complete===false).length;
 const columns:ColumnDef<Recommendation>[]=[
  ...(canOrder&&order.length?[{id:'pick',header:()=><input type="checkbox" aria-label="Выбрать все товары к заказу на странице" checked={pageOrder.length>0&&pageOrder.every(id=>selected.includes(id))} disabled={!pageOrder.length} onChange={e=>toggle(pageOrder,e.target.checked)}/>,meta:{label:'В заказ',className:styles.cPick},cell:({row:{original:p}})=>(p.quantity??0)>0&&<input type="checkbox" aria-label={'Выбрать '+p.name} checked={selected.includes(p.id)} onChange={e=>toggle([p.id],e.target.checked)}/>} satisfies ColumnDef<Recommendation>]:[]),
  {id:'name',header:'Товар',meta:{className:styles.cName},cell:({row:{original:p}})=><Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>},
  {id:'code',header:'Артикул',meta:{className:styles.cCode},cell:({row:{original:p}})=>p.code},
  {id:'stock',header:'Запас, шт',meta:{numeric:true,className:styles.cNum,help:{id:'workspace-supply.e61a21e2'}},cell:({row:{original:p}})=>fig(p.stock)},
  {id:'days',header:'Хватит, дн',meta:{numeric:true,className:styles.cNum,help:{id:'workspace-supply.74fdc5cd'}},cell:({row:{original:p}})=>fig(p.days_stock)},
  {id:'quantity',header:'Ориентир к заказу, шт',meta:{numeric:true,className:styles.cNum},cell:({row:{original:p}})=>{const value=p.parameters_complete===false?p.estimate_quantity:p.quantity;return value?<strong>{number(value)}</strong>:fig(value)}},
  {id:'pipeline',header:'Склад и поставки',meta:{className:styles.cFull},cell:({row:{original:p}})=>p.pipeline?<><span>Свободно {number(p.pipeline.available_for_horizon)} · в пути {number(p.pipeline.incoming)}</span><small>{p.pipeline.early_gap>0?'Дефицит до поставки: '+number(p.pipeline.early_gap)+' шт.':p.pipeline.order_by?'Заказать до '+p.pipeline.order_by:'Проверьте открытые заказы'}</small><button className="fat-link-button" type="button" onClick={()=>setDetail(p)} aria-label={'Расчёт закупки: '+p.name}>Расчёт и документы</button></>:fig(null)},
  ...(items.some(p=>p.funding)?[{id:'funding',header:'Сумма закупки',meta:{numeric:true,className:styles.cFull},cell:({row:{original:p}})=>p.funding?.amount==null?fig(null):money(p.funding.amount)} satisfies ColumnDef<Recommendation>]:[]),
  {id:'state',header:'Статус',meta:{className:styles.cWide+' '+styles.cState},cell:({row:{original:p}})=>{const gap=missing.has(p.id),s=state(p,gap),why=gap?p.reason??p.note??'Проверьте источники продаж и остатков':p.note;return gap?<span className={styles.state} data-tone={s.tone} title={s.label}><i aria-hidden="true"/><span className="fat-sr">{s.label}: </span><Link className={styles.why} href={p.parameters_complete===false&&p.reason===PARAMETERS?'/supply/parameters':'/products/'+p.id+'/channels'} aria-label={why+' — '+(p.reason===PARAMETERS?'заполнить параметры закупки':'проверить данные')+': '+p.name}>{why}</Link></span>:<><span className={styles.state} data-tone={s.tone}><i aria-hidden="true"/>{s.label}</span>{why&&<small>{why}</small>}</>}},
  ...(items.some(p=>p.supplier_name)?[{id:'supplier',header:'Поставщик',meta:{className:styles.cWide},cell:({row:{original:p}})=>p.supplier_name?<>{p.supplier_name}<small>{number(p.lead_days)} дн. · от {number(p.moq)} шт. · уп. {number(p.pack_size)}</small></>:fig(null)} satisfies ColumnDef<Recommendation>]:[]),
 ];
 const pick=canOrder?<div className={styles.pick}><span id="supply-selection-hint" role="status">{selectedProducts.length?`Выбрано: ${selectedProducts.length}`:query.data?order.length?'Выберите товары в таблице':'Нет товаров к заказу':''}</span>{selectedProducts.length>0&&<button type="button" className="fat-link-button" onClick={()=>setSelected([])}>Снять выбор</button>}<Button disabled={!selectedProducts.length} aria-describedby="supply-selection-hint" onClick={()=>setWizard(true)}><ShoppingBag size={17} aria-hidden="true"/>Сформировать заказы{selectedProducts.length?` (${selectedProducts.length})`:''}</Button></div>:undefined;
 return <><EntityHeader title="Пополнение" description="Планируйте закупки и следите за запасом товаров" action={pick}/><Tabs active={path} items={tabs}/>
 {query.isPending?<Skeleton/>:query.error||!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<div className={styles.workspace}>
  <p className="fat-muted">Из потребности площадок вычитаются свободный запас своего склада и поставки в пределах горизонта. Просроченные заказы требуют отдельной проверки. <button type="button" className="fat-link-button" onClick={()=>void query.refetch()}>Обновить рекомендации</button></p>
  {query.data.has_more&&<p className="fat-notice">Показаны первые {number(items.length)} из {number(query.data.total??items.length)} товаров. Для остальных расчёт не выполнен.</p>}
  {incomplete>0&&<p className={'fat-notice '+styles.line} role="note">{query.data.suppliers.length?<><span>У {number(incomplete)} из {number(items.length)} товаров нет поставщика или условий закупки — по ним только ориентир, заказ не собрать.</span><Link className="fat-link" href="/supply/parameters">Заполнить параметры закупки</Link></>:<><span>Поставщиков пока нет — показан только ориентир по запасу, заказ не собрать.</span><Link className="fat-link" href="/supply/suppliers">Добавить поставщика</Link></>}</p>}
  <div className={styles.bar}><div className={styles.filter}><div className={styles.segments} role="group" aria-label="Фильтр рекомендаций">{filters.map(item=><button key={item.value} type="button" aria-pressed={filter===item.value} onClick={()=>setFilter(item.value)}>{item.tone&&<i data-tone={item.tone} aria-hidden="true"/>}{item.label}<strong>{number(item.count)}</strong></button>)}</div><ContextHelp help={{id:'workspace-supply.c0bb527f'}}/></div><SearchInput className={styles.search} label="Поиск товара для закупки" placeholder="Товар, артикул или поставщик" value={search} onValueChange={setSearch}/></div>
  {rows.length?<div className={styles.list}><div className={styles.count}><ListCount shown={mobile.shown} total={items.length}/><span>Сначала товары с наименьшим запасом в днях</span></div><DataTable data={mobile.rows} columns={columns} label="Рекомендации к закупке" rowId={p=>p.id} sortable={false} mobileCards fullHeight className={styles.table} rowProps={p=>({'data-selected':selected.includes(p.id)||undefined})}/><MobileListMore remaining={mobile.remaining} step={mobile.step} onMore={mobile.more}/></div>:<EmptyState title={items.length?'Товары не найдены':'Пока нечего рассчитать'} description={items.length?'Измените поиск или выберите другой фильтр.':'Рекомендации появятся, когда для товаров будут загружены продажи за 30 дней и остатки на всех площадках.'} href={!items.length&&user.permissions.includes('integrations.read')?'/settings/integrations':undefined} label="Проверить загрузку данных" action={items.length?<Button variant="secondary" onClick={()=>{setSearch('');setFilter('all')}}>Сбросить фильтры</Button>:undefined}/>}
  <div className={styles.more}>{canOrder&&<details className={styles.help}><summary>Как сформировать заказ</summary><ol><li><strong>Выберите товары</strong><span>Отметьте нужные позиции в таблице.</span></li><li><strong>Проверьте условия</strong><span>Укажите поставщика, цену и дату поставки.</span></li><li><strong>Отправьте на согласование</strong><span>Будут созданы черновики и задачи руководителю.</span></li></ol></details>}
  <details className={styles.help}><summary>Аналитика закупок и график запаса</summary><SupplyAnalytics items={items}/></details></div>
  <GuardedDialog open={wizard} onOpenChange={setWizard} title="Заказы поставщикам" description="Сначала проверьте состав и условия. После подтверждения будут созданы черновики заказов для согласования.">{wizard&&<OrderWizard products={selectedProducts} suppliers={query.data.suppliers}/>}</GuardedDialog>
  <Dialog open={detail!==null} onOpenChange={open=>{if(!open)setDetail(null)}} title={detail?.name??'Расчёт закупки'}>{detail?.pipeline&&<ReplenishmentDetails pipeline={detail.pipeline} funding={detail.funding} quantity={detail.quantity}/>}</Dialog>
 </div>}</>;
}
function OrderWizard({products,suppliers}:{products:Recommendation[];suppliers:Supplier[]}){
 const router=useRouter(),lock=useRef(false);
 const [original]=useState(products),[key]=useState(()=>crypto.randomUUID());
 const [lines,setLines]=useState<Line[]>(()=>original.map(p=>({sku_id:p.id,sku_version:p.version,parameter_version:p.parameter_version,
  supplier_id:p.supplier_id??'',supplier_version:p.supplier_version??0,quantity:p.quantity??1,unit_cost:p.funding?.unit_cost??'',
  expected_on:p.pipeline?.expected_on??new Date(Date.now()+(p.lead_days??0)*86400000).toISOString().slice(0,10),recommendation_hash:p.recommendation_hash,conditions_fingerprint:p.conditions_fingerprint})));
 const [preview,setPreview]=useState<Preview|null>(null);
 const check=useMutation({mutationFn:()=>api<Preview>('/v2/supply/orders/preview','POST',{idempotency_key:key,items:lines}),onSuccess:setPreview});
 const create=useMutation({mutationFn:()=>api<{orders:{id:string}[]}>('/v2/supply/orders','POST',{idempotency_key:key,items:lines}),onSuccess:result=>router.push(result.orders.length===1?'/supply/orders/'+result.orders[0].id:'/supply/orders')});
 const status=(create.error as {status?:number}|null)?.status,uncertain=!!create.error&&(!status||status===408||status>=500);
 useFormGuard(lines,check.isPending||create.isPending,create.isSuccess,uncertain);
 const update=(index:number,changes:Partial<Line>)=>{setPreview(null);setLines(lines.map((line,i)=>i===index?{...line,...changes}:line))};
 const save=async()=>{if(lock.current||uncertain)return;lock.current=true;try{await create.mutateAsync()}catch{/* The draft and error stay visible. */}finally{lock.current=false}};
 return <><p>{preview?'Шаг 2 из 2 · проверка и согласование':'Шаг 1 из 2 · состав заказа'}</p>
  {!preview?<form onSubmit={event=>{event.preventDefault();if(!check.isPending)check.mutate()}}>
   {lines.map((line,i)=><fieldset key={line.sku_id} className="fat-panel" disabled={check.isPending||create.isPending||uncertain}>
    <legend>{original[i].name}</legend>
    <Select label="Поставщик" required value={line.supplier_id} onChange={e=>{const supplier=suppliers.find(s=>s.id===e.target.value);update(i,{supplier_id:e.target.value,supplier_version:supplier?.version??0})}}><option value="">Выберите поставщика</option>{suppliers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</Select>
    <label>Количество<input type="number" required min={1} max={10000000} step={1} value={line.quantity} onChange={e=>update(i,{quantity:Number(e.target.value)})}/></label>
    <label>Закупочная цена, ₽<input type="number" required min="0.01" step="0.01" value={line.unit_cost} onChange={e=>update(i,{unit_cost:e.target.value})}/></label>
    {original[i].funding?.source_ref&&<p className="fat-muted">Основание предложенной цены: {original[i].funding?.source_ref}. Проверьте цену при изменении поставщика или количества.</p>}
    <DateInput label="Ожидаемая дата" required value={line.expected_on} onChange={e=>update(i,{expected_on:e.target.value})}/>
   </fieldset>)}
   {!suppliers.length&&<Link className="fat-button fat-button-secondary" href="/supply/suppliers">Сначала добавьте поставщика →</Link>}
   {check.error&&<ErrorState error={check.error}/>}<Button disabled={check.isPending||!suppliers.length} type="submit">Проверить заказ</Button>
  </form>:<>
   <ul className="fat-list">{preview.items.map((line,i)=><li key={i}>{line.supplier} · {line.sku}<br/>{line.quantity} шт. × {money(line.unit_cost)} = {money(line.amount)}<br/><small>Ожидается {line.expected_on}</small></li>)}</ul>
   <p><strong>Итого: {money(preview.total)}</strong></p><p>Будет создано отдельных заказов: {preview.items.length}. Руководитель получит задачи на согласование.</p>
   {create.error&&<ErrorState error={create.error}/>}
   {uncertain&&<p className="fat-notice">Результат создания неизвестен. <Link className="fat-link" href="/supply/orders" target="_blank">Проверьте заказы</Link> перед новой записью.</p>}
   <div className="fat-row"><Button variant="secondary" disabled={create.isPending||uncertain} onClick={()=>setPreview(null)}>Изменить</Button><Button disabled={create.isPending||uncertain} onClick={()=>void save()}>Создать черновики и отправить на согласование</Button></div>
  </>}
 </>;
}
