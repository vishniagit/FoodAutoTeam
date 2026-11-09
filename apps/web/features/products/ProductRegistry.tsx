'use client';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {Info,LayoutGrid,SlidersHorizontal,Table2} from 'lucide-react';
import {useRouter,usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {download} from '../../lib/csv';
import {EntityHeader,EmptyState,ErrorState,Skeleton,Button,Select} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {SearchInput} from '../../ui/SearchInput';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import type {Product} from './types';
import {ExportLink,PickedBar} from './Attention';
import {productHref} from '../../lib/productContext';
import {useCatalogView} from './ProductRegistryView';
import {catalogCollection,catalogCounts,filterCatalog,type CatalogPage} from './ProductRegistryData';
import {ProductActions,ProductTile,ProductName,ChannelChips,Missing,productChannels,channelName} from './ProductRegistryTile';
import own from './ProductRegistry.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
const PROVIDERS=['wb','ozon','ym'] as const;
const cover=(days:Product['days_stock'])=>days===null?'unknown':Number(days)<14?'low':Number(days)<21?'medium':'high';
export function ProductRegistry(){
 const params=useSearchParams(),router=useRouter(),path=usePathname(),user=useSession(),period=usePeriod(),can=(permission:string)=>user.permissions.includes(permission);
 const q=params.get('q')??'',status=params.get('status')??'active',offset=Math.max(0,Number(params.get('offset')??0)||0),problem=params.get('problem')??'',provider=['wb','ozon','ym'].includes(params.get('provider')??'')?params.get('provider')!:'',lowStock=params.get('stock')==='low';
 const layout=useCatalogView(params.get('view')),view=layout.view,pageSize=25,clientFilter=!!provider||lowStock;
 const [picked,setPicked]=useState<string[]>([]),[picking,setPicking]=useState(false),[filtersOpen,setFiltersOpen]=useState(true),writable=can('tasks.write')||can('catalog.write'),finance=can('finance.read');
 const base='&status='+encodeURIComponent(status)+'&q='+encodeURIComponent(q)+period;
 const collection=useQuery({queryKey:['products','collection',q,status,period],queryFn:({signal})=>catalogCollection(base,signal),staleTime:30000});
 const query=useQuery({queryKey:['products',q,status,offset,period,problem],queryFn:({signal})=>api<CatalogPage>('/v2/products?limit='+pageSize+'&offset='+offset+base+(problem?'&problem='+encodeURIComponent(problem):''),'GET',undefined,{signal}),enabled:!clientFilter,placeholderData:(previous,previousQuery)=>{const key=previousQuery?.queryKey;return key?.[1]===q&&key[2]===status&&key[3]===offset&&key[5]===problem?previous:undefined}});
 const filteredCollection=filterCatalog(collection.data?.items??[],{problem,provider,lowStock}),data=clientFilter?collection.data?{...collection.data,items:filteredCollection.slice(offset,offset+pageSize),total:filteredCollection.length}:undefined:query.data;
 const pending=clientFilter?collection.isPending:query.isPending,error=clientFilter?collection.error:query.error,fetching=clientFilter?collection.isFetching:query.isFetching,refresh=()=>void(clientFilter?collection.refetch():query.refetch());
 const counts=collection.data?catalogCounts(collection.data.items):undefined,filtered=!!q||status!=='active'||!!problem||clientFilter,active=[status!=='active',!!provider,!!problem,lowStock].filter(Boolean).length;
 const now=new Date(),defaultUntil=now.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}),defaultSince=new Date(now.getTime()-29*86400000).toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
 const range=data?.since&&data.until?{since:data.since,until:data.until}:params.get('from')&&params.get('to')?{since:params.get('from')!,until:params.get('to')!}:{since:defaultSince,until:defaultUntil};
 const update=(values:Record<string,string>)=>{const next=new URLSearchParams(params);for(const [key,value] of Object.entries(values)){if(value)next.set(key,value);else next.delete(key)}if(Object.keys(values).some(key=>!['offset','view'].includes(key))){next.delete('offset');setPicked([])}router.push(path+(next.size?'?'+next:''),{scroll:false})};
 const clearFilters=()=>{const next=new URLSearchParams(params);for(const key of ['q','status','offset','problem','stock','provider'])next.delete(key);setPicked([]);router.push(path+(next.size?'?'+next:''),{scroll:false})};
 const select=(id:string,selected:boolean)=>setPicked(ids=>selected?[...new Set([...ids,id])]:ids.filter(value=>value!==id));
 const pickAll=(selected:boolean)=>setPicked(selected?data?.items.map(product=>product.id)??[]:[]);const allPicked=!!data?.items.length&&data.items.every(product=>picked.includes(product.id));
 const columns:ColumnDef<Product>[]=[
  ...(writable&&picking?[{id:'pick',enableSorting:false,header:()=><input type="checkbox" aria-label="Выбрать все товары на странице" checked={allPicked} onChange={event=>pickAll(event.target.checked)}/>,cell:({row}:{row:{original:Product}})=><input type="checkbox" aria-label={'Выбрать: '+row.original.name} checked={picked.includes(row.original.id)} onChange={event=>select(row.original.id,event.target.checked)}/>} as ColumnDef<Product>]:[]),
  {accessorKey:'name',header:'Товар',meta:{help:{id:'products-product-registry.638867d5'} as const},cell:({row})=><ProductName product={row.original} href={productHref(row.original.id,params)}/>},
  {accessorKey:'channels',header:'Площадки',meta:{help:{id:'products-product-registry.c7397f0b'} as const},enableSorting:false,cell:({row})=><ChannelChips product={row.original}/>},
  {accessorKey:'units',header:'Продажи, шт.',meta:{numeric:true,help:{id:'products-product-registry.6738f365'} as const},cell:({row})=>number(row.original.units)},
  {accessorKey:'stock',header:'Запас, шт.',meta:{numeric:true,help:{id:'products-product-registry.e61a21e2'} as const},cell:({row})=>row.original.stock===null?<Missing/>:number(row.original.stock)},
  {accessorKey:'days_stock',header:'Дней запаса',meta:{numeric:true,help:{id:'products-product-registry.0d0c8853'} as const},cell:({row})=>row.original.days_stock===null?<Missing/>:<span className={own.cover} data-coverage={cover(row.original.days_stock)}>{number(row.original.days_stock)}</span>},
  ...(finance?[{accessorKey:'revenue',header:'Выручка',meta:{numeric:true,help:{id:'products-product-registry.84a44d44'} as const},cell:({row}:{row:{original:Product}})=>row.original.revenue===null?<Missing/>:money(row.original.revenue)}]:[]),
  {id:'actions',header:()=><span className="fat-sr">Действия</span>,enableSorting:false,cell:({row})=><ProductActions product={row.original} href={productHref(row.original.id,params)}/>},
 ];
 const exportFiltered=()=>download('catalog.csv',[
  ['Артикул','Название','Площадки','Продажи, шт.','Запас, шт.','Дней запаса',...(can('finance.read')?['Выручка, руб.']:[])],
  ...filteredCollection.map(product=>[product.code,product.name,productChannels(product).map(channelName).join(', '),String(product.units),product.stock===null?'':String(product.stock),product.days_stock??'',...(can('finance.read')?[product.revenue??'']:[])]),
 ]);
 const partial=[...new Set((data?.items??[]).flatMap(product=>Object.entries(product.channels).filter(([,channel])=>!channel.sales_complete).map(([provider])=>channelName(provider))))];
 const n=(value:number|undefined)=>value===undefined?'…':number(value);
 const providerCount=(key:string)=>collection.data?' · '+number(collection.data.items.filter(product=>Object.hasOwn(product.channels,key)).length):'';
 const chips=[{key:'any',label:'Требуют внимания',count:counts?.attention,on:problem==='any',toggle:()=>update({problem:problem==='any'?'':'any'})},{key:'stock',label:'Мало запаса',count:counts?.stock,on:lowStock,toggle:()=>update({stock:lowStock?'':'low'})},...(finance?[{key:'cost',label:'Без себестоимости',count:counts?.cost,on:problem==='cost',toggle:()=>update({problem:problem==='cost'?'':'cost'})}]:[])].filter(chip=>chip.on||chip.count!==0);
 return <div ref={layout.container} className={own.page}>
  <EntityHeader title="Товары" description="Каталог вашей команды · WB, Ozon и Яндекс Маркет" period={<PeriodPicker/>} action={can('ideas.read')?<Link className="fat-button fat-button-primary" href="/products/new">Новый товар</Link>:undefined} menu={<>{clientFilter?<Button variant="ghost" disabled={!collection.data} onClick={exportFiltered}>Выгрузить в CSV</Button>:<ExportLink q={q} status={status} problem={problem} period={period}/>} {writable&&<Button variant="ghost" onClick={event=>{setPicking(value=>!value);setPicked([]);event.currentTarget.closest('details')?.removeAttribute('open')}}>{picking?'Завершить выбор':'Массовое изменение'}</Button>}</>}/>
  <section className={own.controls} aria-label="Поиск и фильтры каталога">
   <div className={own.searchRow}><ProductSearch value={q} onSearch={value=>update({q:value})}/><Button variant="secondary" className={own.filtersToggle} aria-expanded={filtersOpen} aria-controls="catalog-filters" onClick={()=>setFiltersOpen(value=>!value)}><SlidersHorizontal size={15} aria-hidden="true"/>Фильтры{active?' · '+active:''}</Button></div>
   <div id="catalog-filters" className={own.filters} data-open={filtersOpen}>
    <Select label="Статус" hideLabel value={status} onChange={event=>update({status:event.target.value})}><option value="active">В работе</option><option value="">Все статусы</option><option value="draft">Черновики</option><option value="archived">Архив</option></Select>
    <Select label="Площадка" hideLabel value={provider} onChange={event=>update({provider:event.target.value})}><option value="">Все площадки</option>{PROVIDERS.map(key=><option key={key} value={key}>{channelName(key)}{providerCount(key)}</option>)}</Select>
    {chips.length>0&&<div className={own.chips} role="group" aria-label="Проблемы товаров">{chips.map(chip=><button key={chip.key} type="button" className="fat-control" aria-pressed={chip.on} onClick={chip.toggle}>{chip.label} <span>{n(chip.count)}</span></button>)}</div>}
    {filtered&&<button type="button" className={'fat-link-button '+own.reset} onClick={clearFilters}>Сбросить</button>}
   </div>
   {!clientFilter&&collection.error&&<p className={own.note}>Не удалось проверить счётчики по всему каталогу. <button className="fat-link-button" onClick={()=>void collection.refetch()}>Повторить</button></p>}
  </section>
  <div className={own.loadingStatus} role="status">{fetching?(data?'Обновляем показатели…':'Загружаем товары…'):null}</div><PickedBar ids={picked} clear={()=>setPicked([])}/>
  {pending?<div className={own.loadingGrid} aria-label="Загрузка каталога">{Array.from({length:6},(_,index)=><Skeleton key={index}/>)}</div>:error||!data?<ErrorState error={error} retry={refresh}/>:<>
   <div className={own.registryBar}><div className={own.registryTitle}><HelpHeading as="h2" help={{id:'products-product-registry.cd93c207'}}>Ассортимент <span>· {number(data.total)}</span></HelpHeading>{writable&&picking&&view==='tiles'&&<label><input type="checkbox" aria-label="Выбрать все товары на странице" checked={allPicked} onChange={event=>pickAll(event.target.checked)}/>Выбрать все</label>}</div><div className={own.view} role="group" aria-label="Вид ассортимента">{([{key:'tiles',label:'Карточки',icon:LayoutGrid},{key:'table',label:'Таблица',icon:Table2}] as const).map(item=><button className="fat-control" type="button" key={item.key} aria-label={item.label} aria-pressed={view===item.key} onClick={()=>{layout.remember(item.key);update({view:item.key})}}><item.icon size={16} aria-hidden="true"/><span>{item.label}</span></button>)}</div></div>
   {partial.length>0&&<p className={own.partial}><Info size={14} aria-hidden="true"/><span>Продажи {partial.join(', ')} за период ещё загружаются. Дни запаса рассчитаны по загруженным площадкам. {can('integrations.read')&&<Link className="fat-link" href="/settings/integrations">Состояние загрузок</Link>}</span></p>}
   {data.items.length?<>{view==='table'?<div className={own.table} data-picking={writable&&picking}><DataTable data={data.items} columns={columns} label="Товары" stickyColumn="name"/></div>:<section className={own.grid} aria-label="Карточки товаров">{data.items.map(product=><ProductTile key={product.id} product={product} href={productHref(product.id,params)} range={range} selectable={writable&&picking} selected={picked.includes(product.id)} onSelected={selected=>select(product.id,selected)} finance={can('finance.read')}/>)}</section>}<div className="fat-pagination"><Button variant="secondary" disabled={offset===0} onClick={()=>update({offset:String(Math.max(0,offset-pageSize))})}>Назад</Button><span>{offset+1}–{offset+data.items.length} из {data.total}</span><Button variant="secondary" disabled={offset+pageSize>=data.total} onClick={()=>update({offset:String(offset+pageSize)})}>Далее</Button></div></>:<EmptyState title={filtered?'Нет товаров по выбранным условиям':'Ассортимент пока пуст'} description={filtered?'Измените поиск или фильтры. Период продаж сохранится.':'Подключите маркетплейсы и загрузите ассортимент.'} action={filtered?<Button variant="secondary" onClick={clearFilters}>Сбросить поиск и фильтры</Button>:undefined} href={can('integrations.read')?'/settings/integrations':undefined} label="Подключить источники"/>}
  </>}
 </div>;
}
/** Server-side search: applies after a pause in typing or at once on Enter; a URL change while typing keeps the draft. */
function ProductSearch({value,onSearch}:{value:string;onSearch:(value:string)=>void}){
 const [search,setSearch]=useState({applied:value,sent:value,draft:value}),latest=useRef(onSearch);
 if(search.applied!==value)setSearch({applied:value,sent:value,draft:value===search.sent?search.draft:value});
 const draft=search.applied===value?search.draft:value,send=(text:string)=>{setSearch(state=>({...state,sent:text}));latest.current(text)};
 useEffect(()=>{latest.current=onSearch});
 useEffect(()=>{const text=draft.trim();if(text===value)return;const timer=setTimeout(()=>{setSearch(state=>({...state,sent:text}));latest.current(text)},450);return()=>clearTimeout(timer)},[draft,value]);
 return <form className={own.search} role="search" onSubmit={event=>{event.preventDefault();send(draft.trim())}}><SearchInput label="Поиск по товару" name="q" value={draft} onValueChange={draft=>setSearch(state=>({...state,applied:value,draft}))} onClear={()=>{if(value)send('')}} maxLength={120} placeholder="Название или артикул"/></form>;
}
