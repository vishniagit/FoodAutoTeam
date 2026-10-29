'use client';
import Link from 'next/link';
import {useMemo} from 'react';
import type {ColumnDef} from '@tanstack/react-table';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {ErrorState,Skeleton} from '../../ui';
import {useMobileRows} from '../../ui/MobileList';
import {DataTable} from '../../ui/DataTable';
import {currency,currentDay} from './calculations';
import s from './CalculationCenter.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
type Report={since:string;until:string;complete:boolean;matrix:Record<string,number>;groups:{grade:string;revenue:string;products:number;share:string}[];items:{id:string|null;code:string;name:string;grade:string;xyz:string|null;revenue:string;stock:{provider:string;out:boolean;days:number|null}[]}[]};
type Item=Report['items'][number];
const columns=(asOf:string):ColumnDef<Item>[]=>[
 {id:'name',header:'Товар',meta:{help:{id:'finance-calculation-assortment.638867d5'}},cell:({row:{original:r}})=><>{r.name}<small>{r.code}</small></>},
 {id:'grade',header:'ABC / XYZ',meta:{help:{id:'finance-calculation-assortment.f1e296ab'}},cell:({row:{original:r}})=><>{r.grade}{r.xyz??' · мало истории'}</>},
 {id:'revenue',header:'Выручка',meta:{help:{id:'finance-calculation-assortment.84a44d44'}},cell:({row})=>currency(row.original.revenue)},
 {id:'stock',header:'Запас и действие',meta:{help:{id:'finance-calculation-assortment.4016fbd3'}},cell:({row:{original:r}})=><>{r.stock.map((stock,j)=><small key={j}>{stock.provider.toUpperCase()}: {stock.out?'нет запаса':stock.days+' дней'}</small>)}{r.id&&<Link href={'/finance/calculations/procurement?sku='+encodeURIComponent(r.id)+'&as_of='+asOf}>Рассчитать пополнение</Link>}</>}];
export function CalculationAssortment({asOf}:{asOf:string}){
 const query=useQuery({queryKey:['calculation-abc-current'],enabled:asOf===currentDay(),queryFn:()=>api<Report>('/v2/sales/abc?days=90')});
 const {rows,mobile}=useMobileRows(query.data?.items.slice(0,12)??[],asOf),cols=useMemo(()=>columns(asOf),[asOf]);
 const table=<DataTable data={rows} columns={cols} label="ABC и XYZ ассортимента" mobileCards sortable={false}/>;
 if(asOf!==currentDay())return null;
 return <section className={s.panel} data-help-anchor><HelpHeading as="h2" help={{id:'finance-calculation-assortment.3230c899'}}>Приоритеты ассортимента по фактическим продажам</HelpHeading>{query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
  <p className={s.muted}>{query.data.since} — {query.data.until}. ABC — доля выручки; XYZ — вариация недельных продаж за 8 недель.</p>{!query.data.complete&&<p className={s.warning}>Период загружен не полностью. Классы и суммы требуют сверки источников.</p>}
  <div className={s.grid}>{query.data.groups.map(group=><div className={s.metric} key={group.grade}><span>Группа {group.grade}: {group.products} товаров · {group.share}% выручки</span><strong>{currency(group.revenue)}</strong></div>)}</div>
  {mobile?<details><summary className={s.mobileSummary}>Показать товары ABC / XYZ ({rows.length})</summary>{table}</details>:table}
 </>}</section>;
}
