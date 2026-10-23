'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {ErrorState,Skeleton} from '../../ui';
import {useMobileRows} from '../../ui/MobileList';
import {currency,currentDay} from './calculations';
import s from './CalculationCenter.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
type Report={since:string;until:string;complete:boolean;matrix:Record<string,number>;groups:{grade:string;revenue:string;products:number;share:string}[];items:{id:string|null;code:string;name:string;grade:string;xyz:string|null;revenue:string;stock:{provider:string;out:boolean;days:number|null}[]}[]};
export function CalculationAssortment({asOf}:{asOf:string}){
 const query=useQuery({queryKey:['calculation-abc-current'],enabled:asOf===currentDay(),queryFn:()=>api<Report>('/v2/sales/abc?days=90')});
 const {rows,mobile}=useMobileRows(query.data?.items.slice(0,12)??[],asOf);
 const table=<div className={s.tableWrap} tabIndex={0} role="region" aria-label="ABC и XYZ ассортимента"><table className={s.table} role="table"><thead><tr><th>Товар<ContextHelp help={{id:'finance-calculation-assortment.638867d5'}}/></th><th>ABC / XYZ<ContextHelp help={{id:'finance-calculation-assortment.f1e296ab'}}/></th><th>Выручка<ContextHelp help={{id:'finance-calculation-assortment.84a44d44'}}/></th><th>Запас и действие<ContextHelp help={{id:'finance-calculation-assortment.4016fbd3'}}/></th></tr></thead><tbody>{rows.map((row,i)=><tr key={row.id??row.code+':'+i}><td data-label="Товар">{row.name}<small>{row.code}</small><span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-assortment.638867d5'}}/></span></td><td data-label="ABC / XYZ">{row.grade}{row.xyz??' · мало истории'}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-assortment.f1e296ab'}}/></span></td><td data-label="Выручка">{currency(row.revenue)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-assortment.84a44d44'}}/></span></td><td data-label="Запас и действие">{row.stock.map((stock,j)=><small key={j}>{stock.provider.toUpperCase()}: {stock.out?'нет запаса':stock.days+' дней'}</small>)}{row.id&&<Link href={'/finance/calculations/procurement?sku='+encodeURIComponent(row.id)+'&as_of='+asOf}>Рассчитать пополнение</Link>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-assortment.4016fbd3'}}/></span></td></tr>)}</tbody></table></div>;
 if(asOf!==currentDay())return null;
 return <section className={s.panel} data-help-anchor><HelpHeading as="h2" help={{id:'finance-calculation-assortment.3230c899'}}>Приоритеты ассортимента по фактическим продажам</HelpHeading>{query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
  <p className={s.muted}>{query.data.since} — {query.data.until}. ABC — доля выручки; XYZ — вариация недельных продаж за 8 недель.</p>{!query.data.complete&&<p className={s.warning}>Период загружен не полностью. Классы и суммы требуют сверки источников.</p>}
  <div className={s.grid}>{query.data.groups.map(group=><div className={s.metric} key={group.grade}><span>Группа {group.grade}: {group.products} товаров · {group.share}% выручки</span><strong>{currency(group.revenue)}</strong></div>)}</div>
  {mobile?<details><summary className={s.mobileSummary}>Показать товары ABC / XYZ ({rows.length})</summary>{table}</details>:table}
 </>}</section>;
}
