'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useState,type CSSProperties} from 'react';
import {ArrowUpRight,Truck,ShoppingBag,PackageCheck,CircleHelp,Package} from 'lucide-react';
import Link from 'next/link';
import {useRouter,usePathname} from 'next/navigation';
import {useQuery,useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,money} from '../../lib/format';
import {EntityHeader,Button,Tabs,Dialog,ErrorState,EmptyState,Select,DateInput} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
import {SupplySummary,SupplySkeleton} from './SupplyTiles';
import {SearchInput} from '../../ui/SearchInput';
import {useMobileRows,MobileListMore,MobileRecordList,MobileRecordCard} from '../../ui/MobileList';
import {SupplyAnalytics} from './SupplyAnalytics';
import styles from './Supply.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
type Recommendation={enough:boolean;id:string;code:string;name:string;version:number;parameter_version?:number|null;stock:number|null;days_stock:string|null;quantity:number|null;estimate_quantity?:number|null;parameters_complete?:boolean;missing_parameters?:string[];reason:string|null;note:string|null;supplier_id:string|null;supplier_version:number|null;supplier_name:string|null;lead_days:number|null;moq:number|null;pack_size:number|null};
type Supplier={id:string;name:string;version:number;moq:number;pack_size:number;lead_days:number};
type Line={sku_id:string;sku_version:number;parameter_version?:number|null;supplier_id:string;supplier_version:number;quantity:number;unit_cost:string;expected_on:string};
type Preview={items:{sku:string;supplier:string;quantity:number;unit_cost:string;amount:string;expected_on:string}[];total:string};
const byUrgency=(a:Recommendation,b:Recommendation)=>Number(a.days_stock??Infinity)-Number(b.days_stock??Infinity)||(b.quantity??0)-(a.quantity??0)||a.name.localeCompare(b.name,'ru');
type Filter='all'|'order'|'enough'|'unknown';
export function Supply(){
 const user=useSession(),path=usePathname();
 const canOrder=user.permissions.includes('procurement.order.write');
 const [selected,setSelected]=useState<string[]>([]),[wizard,setWizard]=useState(false),[filter,setFilter]=useState<Filter>('all'),[search,setSearch]=useState('');
 const query=useQuery({queryKey:['supply-recommendations'],queryFn:()=>api<{items:Recommendation[];suppliers:Supplier[]}>('/v2/supply/recommendations')});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const items=query.data?.items??[];
 const ready=items.filter(p=>p.quantity!==null&&(p.quantity>0||p.enough)).sort(byUrgency),unknown=items.filter(p=>p.quantity===null||(p.quantity===0&&!p.enough)).sort(byUrgency);
 const order=ready.filter(p=>(p.quantity??0)>0),enough=ready.filter(p=>p.quantity===0);
 const selectedProducts=order.filter(p=>selected.includes(p.id));
 const rows=(filter==='order'?order:filter==='enough'?enough:filter==='unknown'?unknown:[...ready,...unknown]).filter(p=>textMatches(search,p.name,p.code,p.supplier_name));
 const mobile=useMobileRows(rows,filter+'|'+search);
 const toggle=(id:string,on:boolean)=>setSelected(current=>on?[...new Set([...current,id])]:current.filter(value=>value!==id));
 const filters:{value:Filter;label:string;count:number}[]=[{value:'all',label:'Все товары',count:items.length},{value:'order',label:'Нужно заказать',count:order.length},{value:'enough',label:'Запаса хватает',count:enough.length},{value:'unknown',label:'Нет данных',count:unknown.length}];
 return <><EntityHeader title="Пополнение" description="Планируйте закупки и следите за запасом товаров" action={canOrder?<Button disabled={!selectedProducts.length} aria-describedby="supply-selection-hint" onClick={()=>setWizard(true)}><ShoppingBag size={17} aria-hidden="true"/>Сформировать заказы{selectedProducts.length?` (${selectedProducts.length})`:''}</Button>:undefined}/><Tabs active={path} items={tabs}/>
 {query.isPending?<SupplySkeleton/>:query.error||!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<div className={styles.workspace}>
  <SupplySummary eyebrow="ПЛАН ЗАКУПОК" title="Пополняйте запас вовремя" description="Рекомендации по загруженным продажам и остаткам" metrics={[{label:'Нужно заказать',help:{id:'workspace-supply.92597326'} as const,value:order.length,icon:ShoppingBag},{label:'Запаса хватает',help:{id:'workspace-supply.1aaad9ee'} as const,value:enough.length,icon:PackageCheck},{label:'Нет данных',help:{id:'workspace-supply.d0dd940c'} as const,value:unknown.length,icon:CircleHelp}]}/>
  {canOrder&&<details className={styles.help}><summary>Как сформировать заказ</summary><ol><li><strong>Выберите товары</strong><span>Отметьте нужные позиции в карточках.</span></li><li><strong>Проверьте условия</strong><span>Укажите поставщика, цену и дату поставки.</span></li><li><strong>Отправьте на согласование</strong><span>Будут созданы черновики и задачи руководителю.</span></li></ol></details>}
  <details className={styles.help}><summary>Аналитика закупок и график запаса</summary><SupplyAnalytics items={items}/></details>
  <div className={styles.toolbar}><div><HelpHeading as="h2" help={{id:'workspace-supply.c0bb527f'}} id="supply-products-title">Рекомендации к закупке <span>{number(rows.length)}</span></HelpHeading><span className={styles.caption}>Сначала товары с наименьшим запасом в днях</span></div><SearchInput className={styles.search} label="Поиск товара для закупки" placeholder="Товар, артикул или поставщик" value={search} onValueChange={setSearch}/></div>
  <div className={styles.filters} role="group" aria-label="Фильтр рекомендаций">{filters.map(item=><button className="fat-control" key={item.value} type="button" aria-pressed={filter===item.value} onClick={()=>setFilter(item.value)}>{item.label}<span>{number(item.count)}</span></button>)}</div>
  {canOrder&&<div className={styles.selectionBar} data-active={selectedProducts.length>0}><p id="supply-selection-hint" role="status">{selectedProducts.length?`Выбрано товаров: ${selectedProducts.length}. Нажмите «Сформировать заказы», чтобы проверить условия.`:'Отметьте товары в карточках — после этого станет доступна кнопка «Сформировать заказы».'}</p>{selectedProducts.length>0&&<div><Button variant="secondary" onClick={()=>setSelected([])}>Снять выбор</Button><Button onClick={()=>setWizard(true)}>Перейти к оформлению</Button></div>}</div>}
  <ListCount shown={mobile.shown} total={items.length}/>
  {rows.length?mobile.mobile?<><MobileRecordList>{mobile.rows.map(p=><MobileRecordCard key={p.id} title={<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>} identity={<>{p.code}{p.parameters_complete===false&&<span>· Заполните параметры закупки</span>}</>} metrics={[{label:'Запас, шт.',value:number(p.stock)},{label:'Хватит, дн.',value:number(p.days_stock)},{label:p.parameters_complete===false?'Ориентир, шт.':'Заказать, шт.',value:number(p.parameters_complete===false?p.estimate_quantity:p.quantity)}]}>
    {p.parameters_complete===false&&<p>Ориентир по запасу без подтверждённых условий поставки. <Link className="fat-link" href="/supply/parameters">Заполнить параметры закупки</Link></p>}
    {p.reason&&<p>{p.reason}</p>}{p.note&&<p>{p.note}</p>}{p.supplier_name&&<p>Поставщик: {p.supplier_name} · срок {number(p.lead_days)} дн. · мин. заказ {number(p.moq)} шт.</p>}
    {canOrder&&(p.quantity??0)>0&&<label className={styles.selection}><input aria-label={'Выбрать '+p.name} type="checkbox" checked={selectedProducts.some(item=>item.id===p.id)} onChange={e=>toggle(p.id,e.target.checked)}/><span>В заказ</span></label>}
    <Link className="fat-link" href={'/products/'+p.id+'/channels'}>Проверить данные</Link>
   </MobileRecordCard>)}</MobileRecordList><MobileListMore remaining={mobile.remaining} onMore={mobile.more}/></>:<section className={styles.grid} aria-labelledby="supply-products-title">{rows.map((p,index)=>{
   const needsOrder=(p.quantity??0)>0,missing=unknown.includes(p);
   const tone=missing?'slate':!needsOrder?'mint':p.days_stock!==null&&Number(p.days_stock)<14?'rose':'amber';
   return <article data-ui="record-card" key={p.id} className={styles.tile} data-tone={tone} data-selected={selectedProducts.some(item=>item.id===p.id)} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}>
    <div className={styles.tileHead}><span className={styles.icon}><Package size={23} strokeWidth={1.8} aria-hidden="true"/></span><span className={styles.status} data-tone={tone}><i aria-hidden="true"/>{missing?'Нужны данные':!needsOrder?'Запаса хватает':tone==='rose'?'Запас заканчивается':'Нужно заказать'}</span></div>
    <h3 className={styles.productName}><Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link></h3><span className={styles.code}>{p.code}</span>
    <dl className={styles.metrics}><div><dt>Запас, шт.<ContextHelp help={{id:'workspace-supply.e61a21e2'}}/></dt><dd>{number(p.stock)}</dd></div><div><dt>Хватит, дн.<ContextHelp help={{id:'workspace-supply.74fdc5cd'}}/></dt><dd>{number(p.days_stock)}</dd></div><div className={styles.accentMetric}><dt>{p.parameters_complete===false?'Ориентир, шт.':'Заказать, шт.'}</dt><dd>{number(p.parameters_complete===false?p.estimate_quantity:p.quantity)}</dd></div></dl>
    {p.parameters_complete===false&&<p className={styles.note}>Ориентир по запасу без подтверждённых условий. <Link className="fat-link" href="/supply/parameters">Заполнить параметры закупки</Link></p>}
    {missing?<div className={styles.dataNote}><CircleHelp size={16} aria-hidden="true"/><span>{p.reason??p.note??'Проверьте источники продаж и остатков'}</span></div>:<><div className={styles.supplier}><Truck size={16} aria-hidden="true"/><span>{p.supplier_name??'Поставщик не выбран'}</span></div><div className={styles.conditions}><span>Срок поставки: {number(p.lead_days)} дн.</span><span>Мин. заказ: {number(p.moq)} шт.</span><span>Упаковка: {number(p.pack_size)} шт.</span></div></>}
    {p.note&&<p className={styles.note}>{p.note}</p>}
    <div className={styles.tileFooter}>{canOrder&&!missing&&<label className={styles.selection}><input aria-label={'Выбрать '+p.name} type="checkbox" checked={selectedProducts.some(item=>item.id===p.id)} disabled={!needsOrder} onChange={e=>toggle(p.id,e.target.checked)}/><span>{needsOrder?'В заказ':'Заказ не нужен'}</span></label>}<Link className={`fat-button fat-button-secondary ${styles.tileLink}`} href={'/products/'+p.id+(missing?'/channels':'')} aria-label={`${missing?'Проверить данные':'Открыть товар'}: ${p.name}`}>{missing?'Проверить данные':'Открыть товар'}<ArrowUpRight size={16} aria-hidden="true"/></Link></div>
   </article>;
  })}</section>:<EmptyState title={items.length?'Товары не найдены':'Пока нечего рассчитать'} description={items.length?'Измените поиск или выберите другой фильтр.':'Рекомендации появятся, когда для товаров будут загружены продажи за 30 дней и остатки на всех площадках.'} href={!items.length&&user.permissions.includes('integrations.read')?'/settings/integrations':undefined} label="Проверить загрузку данных" action={items.length?<Button variant="secondary" onClick={()=>{setSearch('');setFilter('all')}}>Сбросить фильтры</Button>:undefined}/>}
  <Dialog open={wizard} onOpenChange={setWizard} title="Заказы поставщикам" description="Сначала проверьте состав и условия. После подтверждения будут созданы черновики заказов для согласования.">{wizard&&<OrderWizard products={selectedProducts} suppliers={query.data.suppliers}/>}</Dialog>
 </div>}</>;
}
function OrderWizard({products,suppliers}:{products:Recommendation[];suppliers:Supplier[]}){const router=useRouter();const [key]=useState(()=>crypto.randomUUID()),[lines,setLines]=useState<Line[]>(()=>products.map(p=>({sku_id:p.id,sku_version:p.version,parameter_version:p.parameter_version,supplier_id:p.supplier_id??'',supplier_version:p.supplier_version??0,quantity:p.quantity??1,unit_cost:'',expected_on:new Date(Date.now()+(p.lead_days??0)*86400000).toISOString().slice(0,10)})));const [preview,setPreview]=useState<Preview|null>(null);
 const check=useMutation({mutationFn:()=>api<Preview>('/v2/supply/orders/preview','POST',{idempotency_key:key,items:lines}),onSuccess:setPreview});
 const create=useMutation({mutationFn:()=>api<{orders:{id:string}[]}>('/v2/supply/orders','POST',{idempotency_key:key,items:lines}),onSuccess:result=>router.push(result.orders.length===1?'/supply/orders/'+result.orders[0].id:'/supply/orders')});
 const update=(index:number,changes:Partial<Line>)=>{setPreview(null);setLines(lines.map((line,i)=>i===index?{...line,...changes}:line));};
 return <><p>{preview?'Шаг 2 из 2 · проверка и согласование':'Шаг 1 из 2 · состав заказа'}</p>{!preview?<form onSubmit={e=>{e.preventDefault();check.mutate();}}>{lines.map((line,i)=><fieldset key={line.sku_id} className="fat-panel"><legend>{products[i].name}</legend><Select label="Поставщик" required value={line.supplier_id} onChange={e=>{const s=suppliers.find(s=>s.id===e.target.value);update(i,{supplier_id:e.target.value,supplier_version:s?.version??0});}}><option value="">Выберите поставщика</option>{suppliers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</Select><label>Количество<input type="number" required min={1} value={line.quantity} onChange={e=>update(i,{quantity:Number(e.target.value)})}/></label><label>Закупочная цена, ₽<input type="number" required min="0.01" step="0.01" value={line.unit_cost} onChange={e=>update(i,{unit_cost:e.target.value})}/></label><DateInput label="Ожидаемая дата" required value={line.expected_on} onChange={e=>update(i,{expected_on:e.target.value})}/></fieldset>)}{!suppliers.length&&<p><Link className="fat-button fat-button-secondary" href="/supply/suppliers">Сначала добавьте поставщика →</Link></p>}{check.error&&<ErrorState error={check.error}/>}<Button disabled={check.isPending||!suppliers.length} type="submit">Проверить заказ</Button></form>:<><ul className="fat-list">{preview.items.map((line,i)=><li key={i}>{line.supplier} · {line.sku}<br/>{line.quantity} шт. × {money(line.unit_cost)} = {money(line.amount)}<br/><small>Ожидается {line.expected_on}</small></li>)}</ul><p><strong>Итого: {money(preview.total)}</strong></p><p>Будет создано отдельных заказов: {preview.items.length}. Руководитель получит задачи на согласование.</p>{create.error&&<ErrorState error={create.error}/>}<div className="fat-row"><Button variant="secondary" disabled={create.isPending} onClick={()=>setPreview(null)}>Изменить</Button><Button disabled={create.isPending} onClick={()=>create.mutate()}>Создать черновики и отправить на согласование</Button></div></>}</>;
}
