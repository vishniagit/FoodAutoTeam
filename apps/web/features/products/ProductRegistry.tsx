'use client';
import {useEffect,useMemo,useRef,useState,type MouseEvent} from 'react';
import Image from 'next/image';
import {Package,LayoutGrid,Table2,ArrowUpRight,Ellipsis,ChevronDown,TriangleAlert} from 'lucide-react';
import styles from '../../ui/OverviewTiles.module.css';
import own from './ProductRegistry.module.css';
import Link from 'next/link';
import {useRouter,usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Badge,EmptyState,ErrorState,Skeleton,Button,Select} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {SearchInput} from '../../ui/SearchInput';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import type {Product} from './types';
import {ProblemChips,ProblemBadges,ExportLink,PickedBar} from './Attention';
import {productHref} from '../../lib/productContext';
export function ProductRegistry(){
 const params=useSearchParams(),router=useRouter(),path=usePathname(),user=useSession(),period=usePeriod();const q=params.get('q')??'',status=params.get('status')??'active',offset=Number(params.get('offset')??0)||0,problem=params.get('problem')??'';
 const view=params.get('view')==='tiles'?'tiles':'table';
 const pageSize=25;
 const [picked,setPicked]=useState<string[]>([]);const writable=user.permissions.includes('tasks.write');
 const query=useQuery({queryKey:['products',q,status,offset,period,problem],queryFn:({signal})=>api<{items:Product[];total:number}>('/v2/products?limit='+pageSize+'&offset='+offset+'&status='+status+'&q='+encodeURIComponent(q)+(problem?'&problem='+problem:'')+period,'GET',undefined,{signal}),placeholderData:(previous,previousQuery)=>{const key=previousQuery?.queryKey;return key?.[1]===q&&key[2]===status&&key[3]===offset&&key[5]===problem?previous:undefined}});
 const update=(key:string,value:string)=>{const next=new URLSearchParams(params);if(value)next.set(key,value);else next.delete(key);if(!['offset','view'].includes(key)){next.delete('offset');setPicked([]);}router.push(path+'?'+next.toString(),{scroll:false});};
 const clearFilters=()=>{const next=new URLSearchParams(params);next.delete('q');next.delete('status');next.delete('offset');next.delete('problem');setPicked([]);router.push(path+(next.size?'?'+next.toString():''),{scroll:false});};
 const filtered=!!q||status!=='active'||!!problem;
 const incomplete=(items:Product[])=>[...new Set(items.flatMap(p=>Object.entries(p.channels).filter(([,c])=>!c.sales_complete).map(([k])=>k==='wb'?'WB':'Ozon')))];
 const columns=useMemo<ColumnDef<Product>[]>(()=>[
 ...(writable?[{id:'pick',enableSorting:false,header:()=><input type="checkbox" aria-label="Выбрать все товары на странице" checked={!!query.data?.items.length&&query.data.items.every(p=>picked.includes(p.id))} onChange={e=>setPicked(e.target.checked?query.data?.items.map(p=>p.id)??[]:[])}/>,cell:({row}:{row:{original:Product}})=><input type="checkbox" aria-label={'Выбрать: '+row.original.name} checked={picked.includes(row.original.id)} onChange={e=>setPicked(ids=>e.target.checked?[...ids,row.original.id]:ids.filter(x=>x!==row.original.id))}/>} as ColumnDef<Product>]:[]),
 {accessorKey:'name',header:'Товар',cell:({row})=><Link className="fat-link fat-product-identity" href={productHref(row.original.id,params)}>{row.original.name}<small>{row.original.code}</small></Link>},
 {accessorKey:'channels',header:'Площадки',enableSorting:false,cell:({row})=><>{Object.entries(row.original.channels).map(([p,c])=><span key={p} title={c.sales_complete?undefined:'Продажи за период загружены не полностью'} className={c.sales_complete?undefined:'fat-faded'}><Badge tone={p}>{p==='wb'?'WB':'Ozon'}</Badge></span>)}</>},
 {id:'attention',header:'Внимание',enableSorting:false,cell:({row})=><ProblemBadges product={row.original}/>},
 {accessorKey:'units',header:'Продажи, шт.',cell:({row})=><>{number(row.original.units)}</>},
 {accessorKey:'stock',header:'Запас, шт.',cell:({row})=>number(row.original.stock)},
 {accessorKey:'days_stock',header:'Дней запаса',cell:({row})=><Badge tone={row.original.days_stock===null?'neutral':Number(row.original.days_stock)<14?'error':Number(row.original.days_stock)<30?'warning':'success'}>{number(row.original.days_stock)}</Badge>},
 ...(user.permissions.includes('finance.read')?[{accessorKey:'revenue',header:'Выручка',cell:({row}:{row:{original:Product}})=>money(row.original.revenue)}]:[]),
 {id:'actions',header:'Действия',enableSorting:false,cell:({row})=><ProductMenu href={productHref(row.original.id,params)} name={row.original.name} finance={user.permissions.includes('finance.read')}/>},
 ],[params,user.permissions,writable,picked,query.data]);
 return <div className={`${styles.workspace} ${own.page}`}>
  <EntityHeader title="Товары" description="Каталог вашей команды · WB и Ozon" action={<div className={own.headerActions}><details className={own.tools}><summary className={own.filterTrigger}>Действия <ChevronDown size={15} aria-hidden="true"/></summary><nav className={own.toolsPanel} aria-label="Действия каталога"><ExportLink q={q} status={status} problem={problem} period={period}/><Link href="/products/quality">Сопоставление с WB и Ozon</Link><Link href="/products/content">Контент карточек</Link>{user.permissions.includes('design.read')&&<Link href="/products/design">ИИ-студия</Link>}</nav></details>{user.permissions.includes('ideas.read')&&<Link className="fat-button fat-button-primary" href="/products/new">Новый товар</Link>}</div>}/>
  <section className={own.controls} aria-label="Поиск и фильтры каталога"><div className={own.searchRow}><ProductSearch value={q} onSearch={value=>update('q',value)}/><span className={own.filterContext}>{status==='archived'?'Архив':status==='draft'?'Черновики':'В работе'} · {params.get('from')&&params.get('to')?`${params.get('from')!.slice(8,10)}.${params.get('from')!.slice(5,7)}–${params.get('to')!.slice(8,10)}.${params.get('to')!.slice(5,7)}`:`${params.get('period')??'30'} дней`}</span></div><ProblemChips status={status} problem={problem} onChange={value=>update('problem',value)} controls={<><Select label="Статус" value={status} onChange={e=>update('status',e.target.value)}><option value="active">В работе</option><option value="draft">Черновики</option><option value="archived">Архив</option></Select><PeriodPicker/></>}/>{filtered&&<button className="fat-link-button" onClick={clearFilters}>Сбросить поиск и фильтры</button>}</section>
  <div className={own.loadingStatus} role="status">{query.isFetching?(query.data?'Обновляем показатели…':'Загружаем товары…'):'Порядок: по названию'}</div><PickedBar ids={picked} clear={()=>setPicked([])}/>
  {query.isPending?<div className={own.loadingGrid} aria-label="Загрузка каталога">{Array.from({length:pageSize},(_,i)=><Skeleton key={i}/>)}</div>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
  <div className={own.summary} role="group" aria-label="Сводка каталога"><span>Найдено <strong>{number(query.data.total)}</strong></span><span>Продано на странице <strong>{number(query.data.items.reduce((sum,p)=>sum+p.units,0))} шт.</strong></span><span>Запаса меньше 21 дня <strong>{query.data.items.filter(p=>p.days_stock!==null&&Number(p.days_stock)<21).length}</strong><small>на странице</small></span></div>
  {incomplete(query.data.items).length>0&&<p className="fat-notice">Продажи {incomplete(query.data.items).join(', ')} за период ещё загружаются: продажи и дни запаса пока считаются по остальным площадкам. <Link className="fat-link" href="/settings/integrations">Состояние загрузок →</Link></p>}{query.data.items.length?<><div className={own.registryBar}><div className={own.registryTitle}><h2>Ассортимент</h2>{writable&&view==='tiles'&&<label className={styles.selection}><input type="checkbox" aria-label="Выбрать все товары на странице" checked={!!query.data?.items.length&&query.data.items.every(p=>picked.includes(p.id))} onChange={e=>setPicked(e.target.checked?query.data?.items.map(p=>p.id)??[]:[])}/><span>Выбрать все</span></label>}</div><div className={styles.view} role="group" aria-label="Вид ассортимента"><button className="fat-control" type="button" aria-label="Карточки" aria-pressed={view==='tiles'} onClick={()=>update('view','tiles')}><LayoutGrid size={16} aria-hidden="true"/><span className={own.viewLabel}>Карточки</span></button><button className="fat-control" type="button" aria-label="Таблица" aria-pressed={view==='table'} onClick={()=>update('view','table')}><Table2 size={16} aria-hidden="true"/><span className={own.viewLabel}>Таблица</span></button></div></div>{view==='table'?<DataTable data={query.data.items} columns={columns} label="Товары" stickyColumn="name"/>:<section className={`${styles.grid} ${styles.productGrid} ${own.grid}`} aria-label="Карточки товаров">{query.data.items.map(p=>{
 const href=productHref(p.id,params);
 const issues=(p.attention??[]).filter(item=>item.key!=='cost');
 return <article data-ui="record-card" data-sku={p.id} className={`${styles.card} ${styles.productCard} ${own.productCard}`} key={p.id} data-selected={picked.includes(p.id)}>
  <div className={`${styles.productCardHead} ${own.identity}`}>
   <div className={own.media}>{p.photo_url?<Image src={p.photo_url} alt="" width={72} height={72} style={{width:'100%',height:'100%',objectFit:'contain'}} unoptimized/>:<Package size={26} aria-hidden="true"/>}</div>
   <Link className={`fat-entity-link ${styles.productTitle} ${own.title}`} href={href} title={p.name}><span>{p.name}</span><small>{p.code}</small></Link>
   <div className={own.cardControls}><ProductMenu href={href} name={p.name} finance={user.permissions.includes('finance.read')}/>{writable&&<label className={styles.productSelection}><input type="checkbox" aria-label={'Выбрать: '+p.name} checked={picked.includes(p.id)} onChange={e=>setPicked(ids=>e.target.checked?[...new Set([...ids,p.id])]:ids.filter(id=>id!==p.id))}/></label>}</div>
  </div>
  <div className={own.context}><div className={styles.meta}>{Object.entries(p.channels).map(([provider,channel])=><span key={provider} title={channel.sales_complete?undefined:'Продажи за период загружены не полностью'} className={channel.sales_complete?undefined:'fat-faded'}><Badge tone={provider}>{provider==='wb'?'WB':'Ozon'}</Badge></span>)}</div>{issues.length>0&&<details className={own.issue} name="product-issues" onKeyDown={event=>{if(event.key==='Escape'){event.currentTarget.open=false;event.currentTarget.querySelector('summary')?.focus();}}}><summary data-tone={issues[0].tone}><TriangleAlert size={14} aria-hidden="true"/>{issues[0].label}{issues.length>1&&<small>+{issues.length-1}</small>}</summary><div><ProblemBadges product={p}/>{issues[0].detail&&<p>{issues[0].detail}</p>}</div></details>}</div>
  <dl className={styles.cardNumbers}><div><dt>Продажи, шт.</dt><dd>{number(p.units)}</dd></div><div><dt>Запас, шт.</dt><dd>{number(p.stock)}</dd></div><div data-coverage={p.days_stock===null?'unknown':Number(p.days_stock)<14?'low':Number(p.days_stock)<30?'medium':'high'}><dt>Дней запаса</dt><dd>{number(p.days_stock)}</dd></div></dl>
  <div className={`${styles.cardFooter} ${own.footer}`}>{user.permissions.includes('finance.read')&&<div className={styles.meta}>Выручка <strong>{money(p.revenue)}</strong></div>}<Link className={own.detailLink} href={href} aria-label={'Открыть товар: '+p.name}>Подробнее <ArrowUpRight size={14} aria-hidden="true"/></Link></div>
 </article>;
 })}</section>}<div className="fat-pagination"><Button variant="secondary" disabled={offset===0} onClick={()=>update('offset',String(Math.max(0,offset-pageSize)))}>Назад</Button><span>{offset+1}–{offset+query.data.items.length} из {query.data.total}</span><Button variant="secondary" disabled={offset+pageSize>=query.data.total} onClick={()=>update('offset',String(offset+pageSize))}>Далее</Button></div></>:<EmptyState title={filtered?'Нет товаров по выбранным условиям':'Ассортимент пока пуст'} description={filtered?'Попробуйте другое название или вернитесь к товарам в работе. Период продаж сохранится.':'Подключите маркетплейсы и загрузите ассортимент, чтобы начать работу с товарами.'} action={filtered?<Button variant="secondary" onClick={clearFilters}>Сбросить поиск и фильтры</Button>:undefined} href={user.permissions.includes('integrations.read')?'/settings/integrations':undefined} label="Подключить источники"/>}</>}</div>;
}

function ProductSearch({value,onSearch}:{value:string;onSearch:(value:string)=>void}){const [search,setSearch]=useState({applied:value,draft:value});if(search.applied!==value)setSearch({applied:value,draft:value});const draft=search.applied===value?search.draft:value;return <form className={own.search} onSubmit={event=>{event.preventDefault();onSearch(draft);}}><label><span className={own.srOnly}>Поиск по товару</span><SearchInput label="Поиск по товару" name="q" value={draft} onValueChange={draft=>setSearch({applied:value,draft})} onClear={()=>{if(value)onSearch('');}} maxLength={120} placeholder="Название, артикул или штрихкод"/></label><Button variant="secondary" type="submit">Найти</Button></form>;}

function ProductMenu({href,name,finance}:{href:string;name:string;finance:boolean}){
 const menu=useRef<HTMLDetailsElement>(null);
 useEffect(()=>{
  const host=menu.current;if(!host)return;
  const position=()=>{if(!host.open)return;const panel=host.querySelector<HTMLElement>('nav'),trigger=host.querySelector('summary');if(!panel||!trigger)return;
   const rect=trigger.getBoundingClientRect();panel.style.position='fixed';panel.style.maxHeight='calc(100dvh - 32px)';panel.style.overflowY='auto';panel.style.top=Math.max(16,Math.min(rect.bottom+6,innerHeight-panel.offsetHeight-16))+'px';panel.style.left=Math.max(16,Math.min(rect.right-panel.offsetWidth,innerWidth-panel.offsetWidth-16))+'px';panel.style.right='auto';
  };
  const dismiss=(event:Event)=>{if(!host.contains(event.target as Node))host.open=false;};
  host.addEventListener('toggle',position);document.addEventListener('pointerdown',dismiss);window.addEventListener('resize',position);window.addEventListener('scroll',position,true);
  return()=>{host.removeEventListener('toggle',position);document.removeEventListener('pointerdown',dismiss);window.removeEventListener('resize',position);window.removeEventListener('scroll',position,true);};
 },[]);
 const [path,query]=href.split('?');const close=(event:MouseEvent<HTMLAnchorElement>)=>event.currentTarget.closest('details')?.removeAttribute('open');
 return <details ref={menu} className={own.cardMenu} onKeyDown={event=>{if(event.key==='Escape'){event.currentTarget.open=false;event.currentTarget.querySelector('summary')?.focus();}}}><summary aria-label={'Действия с товаром: '+name}><Ellipsis size={18} aria-hidden="true"/></summary><nav aria-label={'Переходы товара: '+name}>{[['','Открыть карточку'],['sales','Продажи'],['stock','Остатки'],...(finance?[['economics','Экономика']]:[])].map(([tab,label])=><Link key={tab} href={path+(tab?'/'+tab:'')+(query?'?'+query:'')} onClick={close}>{label}</Link>)}</nav></details>;
}
