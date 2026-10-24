'use client';
import {useState} from 'react';
import Link from 'next/link';
import {LayoutGrid,Table2} from 'lucide-react';
import {useRouter,usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {download} from '../../lib/csv';
import {EntityHeader,Badge,EmptyState,ErrorState,Skeleton,Button,Select} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {SearchInput} from '../../ui/SearchInput';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import type {Product} from './types';
import {ExportLink,PickedBar} from './Attention';
import {productHref} from '../../lib/productContext';
import {useCatalogView} from './ProductRegistryView';
import {catalogCollection,catalogCounts,filterCatalog,type CatalogPage} from './ProductRegistryData';
import {ProductActions,ProductTile,ProductIssue,productChannels} from './ProductRegistryTile';
import own from './ProductRegistry.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
export function ProductRegistry(){
 const params=useSearchParams(),router=useRouter(),path=usePathname(),user=useSession(),period=usePeriod(),can=(permission:string)=>user.permissions.includes(permission);
 const q=params.get('q')??'',status=params.get('status')??'active',offset=Math.max(0,Number(params.get('offset')??0)||0),problem=params.get('problem')??'',provider=['wb','ozon','ym'].includes(params.get('provider')??'')?params.get('provider')!:'',lowStock=params.get('stock')==='low';
 const layout=useCatalogView(params.get('view')),view=layout.view,pageSize=25,clientFilter=!!provider||lowStock;
 const [picked,setPicked]=useState<string[]>([]),[picking,setPicking]=useState(false),writable=can('tasks.write')||can('catalog.write'),finance=can('finance.read');
 const base='&status='+encodeURIComponent(status)+'&q='+encodeURIComponent(q)+period;
 const collection=useQuery({queryKey:['products','collection',q,status,period],queryFn:({signal})=>catalogCollection(base,signal),staleTime:30000});
 const query=useQuery({queryKey:['products',q,status,offset,period,problem],queryFn:({signal})=>api<CatalogPage>('/v2/products?limit='+pageSize+'&offset='+offset+base+(problem?'&problem='+encodeURIComponent(problem):''),'GET',undefined,{signal}),enabled:!clientFilter,placeholderData:(previous,previousQuery)=>{const key=previousQuery?.queryKey;return key?.[1]===q&&key[2]===status&&key[3]===offset&&key[5]===problem?previous:undefined}});
 const filteredCollection=filterCatalog(collection.data?.items??[],{problem,provider,lowStock}),data=clientFilter?collection.data?{...collection.data,items:filteredCollection.slice(offset,offset+pageSize),total:filteredCollection.length}:undefined:query.data;
 const pending=clientFilter?collection.isPending:query.isPending,error=clientFilter?collection.error:query.error,fetching=clientFilter?collection.isFetching:query.isFetching,refresh=()=>void(clientFilter?collection.refetch():query.refetch());
 const counts=collection.data?catalogCounts(collection.data.items):undefined,filtered=!!q||status!=='active'||!!problem||clientFilter;
 const now=new Date(),defaultUntil=now.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}),defaultSince=new Date(now.getTime()-29*86400000).toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
 const range=data?.since&&data.until?{since:data.since,until:data.until}:params.get('from')&&params.get('to')?{since:params.get('from')!,until:params.get('to')!}:{since:defaultSince,until:defaultUntil};
 const update=(values:Record<string,string>)=>{const next=new URLSearchParams(params);for(const [key,value] of Object.entries(values)){if(value)next.set(key,value);else next.delete(key)}if(Object.keys(values).some(key=>!['offset','view'].includes(key))){next.delete('offset');setPicked([])}router.push(path+(next.size?'?'+next:''),{scroll:false})};
 const clearFilters=()=>{const next=new URLSearchParams(params);for(const key of ['q','status','offset','problem','stock','provider'])next.delete(key);setPicked([]);router.push(path+(next.size?'?'+next:''),{scroll:false})};
 const select=(id:string,selected:boolean)=>setPicked(ids=>selected?[...new Set([...ids,id])]:ids.filter(value=>value!==id));
 const pickAll=(selected:boolean)=>setPicked(selected?data?.items.map(product=>product.id)??[]:[]);const allPicked=!!data?.items.length&&data.items.every(product=>picked.includes(product.id));
 const columns:ColumnDef<Product>[]=[
  ...(writable&&picking?[{id:'pick',enableSorting:false,header:()=><input type="checkbox" aria-label="Выбрать все товары на странице" checked={allPicked} onChange={event=>pickAll(event.target.checked)}/>,cell:({row}:{row:{original:Product}})=><input type="checkbox" aria-label={'Выбрать: '+row.original.name} checked={picked.includes(row.original.id)} onChange={event=>select(row.original.id,event.target.checked)}/>} as ColumnDef<Product>]:[]),
  {accessorKey:'name',header:'Товар',meta:{help:{id:'products-product-registry.638867d5'} as const},cell:({row})=><div><Link className="fat-link fat-product-identity" href={productHref(row.original.id,params)}>{row.original.name}<small>{row.original.code}</small></Link><ProductIssue product={row.original}/></div>},
  {accessorKey:'channels',header:'Площадки',meta:{help:{id:'products-product-registry.c7397f0b'} as const},enableSorting:false,cell:({row})=><span className={own.channels}>{productChannels(row.original).map(provider=><Badge key={provider} tone={provider}>{provider==='wb'?'WB':provider==='ym'?'Яндекс Маркет':'Ozon'}</Badge>)}</span>},
  {accessorKey:'units',header:'Продажи, шт.',meta:{help:{id:'products-product-registry.6738f365'} as const},cell:({row})=>number(row.original.units)},
  {accessorKey:'stock',header:'Запас, шт.',meta:{help:{id:'products-product-registry.e61a21e2'} as const},cell:({row})=>number(row.original.stock)},
  {accessorKey:'days_stock',header:'Дней запаса',meta:{help:{id:'products-product-registry.0d0c8853'} as const},cell:({row})=><Badge tone={row.original.days_stock===null?'neutral':Number(row.original.days_stock)<14?'error':Number(row.original.days_stock)<21?'warning':'success'}>{number(row.original.days_stock)}</Badge>},
  ...(finance?[{accessorKey:'revenue',header:'Выручка',meta:{help:{id:'products-product-registry.84a44d44'} as const},cell:({row}:{row:{original:Product}})=>money(row.original.revenue)}]:[]),
  {id:'actions',header:()=><span className="fat-sr">Действия</span>,enableSorting:false,cell:({row})=><ProductActions product={row.original} href={productHref(row.original.id,params)}/>},
 ];
 const exportFiltered=()=>download('catalog.csv',[
  ['Артикул','Название','Площадки','Продажи, шт.','Запас, шт.','Дней запаса',...(can('finance.read')?['Выручка, руб.']:[])],
  ...filteredCollection.map(product=>[product.code,product.name,productChannels(product).map(provider=>provider==='wb'?'WB':provider==='ym'?'Яндекс Маркет':'Ozon').join(', '),String(product.units),product.stock===null?'':String(product.stock),product.days_stock??'',...(can('finance.read')?[product.revenue??'']:[])]),
 ]);
 const partial=[...new Set((data?.items??[]).flatMap(product=>Object.entries(product.channels).filter(([,channel])=>!channel.sales_complete).map(([provider])=>provider==='wb'?'WB':provider==='ym'?'Яндекс Маркет':'Ozon')))];
 const n=(value:number|undefined)=>value===undefined?'…':number(value);
 return <div className={own.page}>
  <EntityHeader title="Товары" description="Каталог вашей команды · WB, Ozon и Яндекс Маркет" period={<PeriodPicker/>} action={can('ideas.read')?<Link className="fat-button fat-button-primary" href="/products/new">Новый товар</Link>:undefined} menu={<>{clientFilter?<Button variant="ghost" disabled={!collection.data} onClick={exportFiltered}>Выгрузить в CSV</Button>:<ExportLink q={q} status={status} problem={problem} period={period}/>} {writable&&<Button variant="ghost" onClick={event=>{setPicking(value=>!value);setPicked([]);event.currentTarget.closest('details')?.removeAttribute('open')}}>{picking?'Завершить выбор':'Массовое изменение'}</Button>}</>}/>
  <section className={own.controls} aria-label="Поиск и фильтры каталога"><div className={own.searchRow}><ProductSearch value={q} onSearch={value=>update({q:value})}/><Select label="Статус" hideLabel value={status} onChange={event=>update({status:event.target.value})}><option value="active">В работе</option><option value="">Все статусы</option><option value="draft">Черновики</option><option value="archived">Архив</option></Select></div>
   <div className={own.chips} role="group" aria-label="Проблемы товаров"><button className="fat-control" aria-pressed={!problem&&!clientFilter} onClick={()=>update({problem:'',stock:'',provider:''})}>Все товары</button><button className="fat-control" aria-pressed={problem==='any'} onClick={()=>update({problem:problem==='any'?'':'any'})}>Требуют внимания <span>{n(counts?.attention)}</span></button><button className="fat-control" aria-pressed={lowStock} onClick={()=>update({stock:lowStock?'':'low'})}>Мало запаса <span>{n(counts?.stock)}</span></button>{can('finance.read')&&<button className="fat-control" aria-pressed={problem==='cost'} onClick={()=>update({problem:problem==='cost'?'':'cost'})}>Без себестоимости <span>{n(counts?.cost)}</span></button>}{(['wb','ozon','ym'] as const).map(key=><button key={key} className="fat-control" aria-pressed={provider===key} onClick={()=>update({provider:provider===key?'':key})}>Только {key==='wb'?'WB':key==='ym'?'Яндекс Маркет':'Ozon'}</button>)}</div>
   {filtered&&<button className="fat-link-button" onClick={clearFilters}>Сбросить поиск и фильтры</button>}
   {!clientFilter&&collection.error&&<p className={own.note}>Не удалось проверить счётчики по всему каталогу. <button className="fat-link-button" onClick={()=>void collection.refetch()}>Повторить</button></p>}
  </section>
  <div className={own.loadingStatus} role="status">{fetching?(data?'Обновляем показатели…':'Загружаем товары…'):null}</div><PickedBar ids={picked} clear={()=>setPicked([])}/>
  {pending?<div className={own.loadingGrid} aria-label="Загрузка каталога">{Array.from({length:6},(_,index)=><Skeleton key={index}/>)}</div>:error||!data?<ErrorState error={error} retry={refresh}/>:<>
   <div className={own.registryBar}><div className={own.registryTitle}><HelpHeading as="h2" help={{id:'products-product-registry.cd93c207'}}>Ассортимент <span>· {number(data.total)}</span></HelpHeading>{writable&&picking&&view==='tiles'&&<label><input type="checkbox" aria-label="Выбрать все товары на странице" checked={allPicked} onChange={event=>pickAll(event.target.checked)}/>Выбрать все</label>}</div><div className={own.view} role="group" aria-label="Вид ассортимента">{([{key:'tiles',label:'Карточки',icon:LayoutGrid},{key:'table',label:'Таблица',icon:Table2}] as const).map(item=><button className="fat-control" type="button" key={item.key} aria-label={item.label} aria-pressed={view===item.key} onClick={()=>{layout.remember(item.key);update({view:item.key})}}><item.icon size={16} aria-hidden="true"/><span>{item.label}</span></button>)}</div></div>
   {partial.length>0&&<p className="fat-notice">Продажи {partial.join(', ')} за период ещё загружаются. Дни запаса рассчитаны по загруженным площадкам. {can('integrations.read')&&<Link className="fat-link" href="/settings/integrations">Состояние загрузок</Link>}</p>}
   {data.items.length?<>{view==='table'?<div className={own.table} data-picking={writable&&picking}><DataTable data={data.items} columns={columns} label="Товары" stickyColumn="name"/></div>:<section className={own.grid} aria-label="Карточки товаров">{data.items.map(product=><ProductTile key={product.id} product={product} href={productHref(product.id,params)} range={range} selectable={writable&&picking} selected={picked.includes(product.id)} onSelected={selected=>select(product.id,selected)} finance={can('finance.read')}/>)}</section>}<div className="fat-pagination"><Button variant="secondary" disabled={offset===0} onClick={()=>update({offset:String(Math.max(0,offset-pageSize))})}>Назад</Button><span>{offset+1}–{offset+data.items.length} из {data.total}</span><Button variant="secondary" disabled={offset+pageSize>=data.total} onClick={()=>update({offset:String(offset+pageSize)})}>Далее</Button></div></>:<EmptyState title={filtered?'Нет товаров по выбранным условиям':'Ассортимент пока пуст'} description={filtered?'Измените поиск или фильтры. Период продаж сохранится.':'Подключите маркетплейсы и загрузите ассортимент.'} action={filtered?<Button variant="secondary" onClick={clearFilters}>Сбросить поиск и фильтры</Button>:undefined} href={can('integrations.read')?'/settings/integrations':undefined} label="Подключить источники"/>}
  </>}
 </div>;
}
function ProductSearch({value,onSearch}:{value:string;onSearch:(value:string)=>void}){
 const [search,setSearch]=useState({applied:value,draft:value});if(search.applied!==value)setSearch({applied:value,draft:value});const draft=search.applied===value?search.draft:value;
 return <form className={own.search} onSubmit={event=>{event.preventDefault();onSearch(draft)}}><SearchInput label="Поиск по товару" name="q" value={draft} onValueChange={draft=>setSearch({applied:value,draft})} onClear={()=>{if(value)onSearch('')}} maxLength={120} placeholder="Название или артикул"/><Button variant="secondary" type="submit">Найти</Button></form>;
}
