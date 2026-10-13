'use client';
import {useMemo,useState} from 'react';
import Link from 'next/link';
import {useRouter,usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,KpiTile,Badge,EmptyState,ErrorState,Skeleton,Button} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import type {Product} from './types';
import {ProblemChips,ProblemBadges,ExportLink,PickedBar} from './Attention';
export function ProductRegistry(){
 const params=useSearchParams(),router=useRouter(),path=usePathname(),user=useSession(),period=usePeriod();const q=params.get('q')??'',status=params.get('status')??'active',offset=Number(params.get('offset')??0)||0,problem=params.get('problem')??'';
 const pageSize=25;
 const [picked,setPicked]=useState<string[]>([]);const writable=user.permissions.includes('tasks.write');
 const query=useQuery({queryKey:['products',q,status,offset,period,problem],queryFn:()=>api<{items:Product[];total:number}>('/v2/products?limit='+pageSize+'&offset='+offset+'&status='+status+'&q='+encodeURIComponent(q)+(problem?'&problem='+problem:'')+period)});
 const update=(key:string,value:string)=>{const next=new URLSearchParams(params);if(value)next.set(key,value);else next.delete(key);if(key!=='offset')next.delete('offset');router.push(path+'?'+next.toString());};
 const incomplete=(items:Product[])=>[...new Set(items.flatMap(p=>Object.entries(p.channels).filter(([,c])=>!c.sales_complete).map(([k])=>k==='wb'?'WB':'Ozon')))];
 const columns=useMemo<ColumnDef<Product>[]>(()=>[
 ...(writable?[{id:'pick',enableSorting:false,header:()=><input type="checkbox" aria-label="Выбрать все товары на странице" checked={!!query.data?.items.length&&query.data.items.every(p=>picked.includes(p.id))} onChange={e=>setPicked(e.target.checked?query.data?.items.map(p=>p.id)??[]:[])}/>,cell:({row}:{row:{original:Product}})=><input type="checkbox" aria-label={'Выбрать: '+row.original.name} checked={picked.includes(row.original.id)} onChange={e=>setPicked(ids=>e.target.checked?[...ids,row.original.id]:ids.filter(x=>x!==row.original.id))}/>} as ColumnDef<Product>]:[]),
 {accessorKey:'name',header:'Товар',cell:({row})=><Link href={'/products/'+row.original.id+(params.toString()?'?'+params.toString():'')}>{row.original.name}<small>{row.original.code}</small></Link>},
 {accessorKey:'channels',header:'Каналы',enableSorting:false,cell:({row})=><>{Object.entries(row.original.channels).map(([p,c])=><span key={p} title={c.sales_complete?undefined:'Продажи за период загружены не полностью'} className={c.sales_complete?undefined:'fat-faded'}><Badge tone={p}>{p==='wb'?'WB':'Ozon'}</Badge></span>)}</>},
 {id:'attention',header:'Внимание',enableSorting:false,cell:({row})=><ProblemBadges product={row.original}/>},
 {accessorKey:'units',header:'Продажи, шт.',cell:({row})=><>{number(row.original.units)}</>},
 {accessorKey:'stock',header:'Запас, шт.',cell:({row})=>number(row.original.stock)},
 {accessorKey:'days_stock',header:'Дней запаса',cell:({row})=><Badge tone={row.original.days_stock===null?'neutral':Number(row.original.days_stock)<14?'error':Number(row.original.days_stock)<30?'warning':'success'}>{number(row.original.days_stock)}</Badge>},
 ...(user.permissions.includes('finance.read')?[{accessorKey:'revenue',header:'Выручка',cell:({row}:{row:{original:Product}})=>money(row.original.revenue)}]:[]),
 ],[params,user.permissions,writable,picked,query.data]);
 return <><EntityHeader title="Товары" description="Единый ассортимент WB и Ozon" action={user.permissions.includes('ideas.read')?<Link className="fat-button fat-button-primary" href="/products/new">Запустить новинку</Link>:undefined}/><div className="fat-filters"><form onSubmit={e=>{e.preventDefault();update('q',String(new FormData(e.currentTarget).get('q')??''));}}><label>Поиск по товару<input name="q" key={q} defaultValue={q} maxLength={120} placeholder="Название, артикул или EAN"/></label></form><label>Статус<select value={status} onChange={e=>update('status',e.target.value)}><option value="active">В работе</option><option value="draft">Черновики</option><option value="archived">Архив</option></select></label><PeriodPicker/><Link href="/products/quality">Проблемы данных</Link><Link href="/products/content">Контент</Link></div><div style={{display:'flex',gap:12,flexWrap:'wrap',justifyContent:'space-between',alignItems:'flex-start'}}><ProblemChips status={status} problem={problem} onChange={value=>update('problem',value)}/><ExportLink q={q} status={status} problem={problem} period={period}/></div><PickedBar ids={picked} clear={()=>setPicked([])}/>{query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<><div className="fat-kpis"><KpiTile label="Товаров" value={number(query.data.total)}/><KpiTile label="Продажи на странице" value={number(query.data.items.reduce((sum,p)=>sum+p.units,0))}/><KpiTile label="Заканчиваются на странице" value={query.data.items.filter(p=>p.days_stock!==null&&Number(p.days_stock)<21).length}/></div>{incomplete(query.data.items).length>0&&<p className="fat-notice">Продажи {incomplete(query.data.items).join(', ')} за период ещё загружаются: продажи и дни запаса пока считаются по остальным площадкам. <Link href="/settings/integrations">Состояние загрузок →</Link></p>}{query.data.items.length?<><DataTable data={query.data.items} columns={columns}/><div className="fat-pagination"><Button variant="secondary" disabled={offset===0} onClick={()=>update('offset',String(Math.max(0,offset-pageSize)))}>Назад</Button><span>{offset+1}–{offset+query.data.items.length} из {query.data.total}</span><Button variant="secondary" disabled={offset+pageSize>=query.data.total} onClick={()=>update('offset',String(offset+pageSize))}>Далее</Button></div></>:<EmptyState title="Товары ещё не найдены" description={q?'Измените поисковый запрос или фильтр.':'Подключите маркетплейсы и загрузите ассортимент.'} href="/settings/integrations" label="Подключить источники"/>}</>}</>;
}
