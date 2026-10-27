'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useState} from 'react';
import {ArrowUpRight, BarChart3, Package, Plus, RefreshCw, Search, ShieldAlert, TrendingUp} from 'lucide-react';
import type {User} from '../lib/types';
import {formatDashboardMoney} from './roleDashboardCharts';
import styles from './CommerceDashboard.module.css';
import {Select} from '../ui';
import {ContextHelp,HelpHeading,HelpAction} from '../ui/ContextHelp';

type Row=Record<string,unknown>;
const numeric=(value:unknown)=>value===null||value===undefined||value===''?null:Number.isFinite(Number(value))?Number(value):null;
const text=(value:unknown)=>value===null||value===undefined?'—':String(value);
const quantity=(value:unknown)=>{const number=numeric(value);return number===null?'—':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(number);};
export function SalesOverview({rows,user,loading,busy,onAdd,onPrice,onRefresh}:{rows:Row[];user:User;loading:boolean;busy:boolean;onAdd:()=>void;onPrice:()=>void;onRefresh:()=>void}) {
 const [query,setQuery]=useState(''),[filter,setFilter]=useState('all');
 const matching=rows.filter(row=>[row.name,row.code].join(' ').toLocaleLowerCase('ru-RU').includes(query.trim().toLocaleLowerCase('ru-RU'))&&(filter==='all'||filter==='stock'&&!!row.stock_risk||filter==='ads'&&!!row.drr_exceeded_3_days||filter==='missing'&&numeric(row.cover_days)===null));
 const risky=rows.filter(row=>!!row.stock_risk).length,ads=rows.filter(row=>!!row.drr_exceeded_3_days).length,missing=rows.filter(row=>numeric(row.cover_days)===null).length;
 return <div className={styles.workspace}>
  <header className={styles.hero}><div><span className={styles.eyebrow}><BarChart3 size={16}/> ПРОДАЖИ И ЗАПАС</span><HelpHeading as="h2" help={{id:'sales-overview.b81372a5'}}>Контроль продаж</HelpHeading><p>Цены, рекламные расходы и товары, которым нужно внимание.</p></div><div className={styles.actions}>{user.permissions.includes('sales.write')&&<><button className={`fat-button fat-button-secondary ${styles.secondary}`} disabled={busy} onClick={onPrice}>Проверить изменение цены</button><button className={`fat-button fat-button-primary ${styles.primary}`} disabled={busy} onClick={onAdd}><Plus size={16}/>Добавить дневные данные</button></>}<button className={`fat-icon-button ${styles.iconButton}`} disabled={busy} aria-label="Обновить показатели продаж" onClick={onRefresh}><RefreshCw size={17}/></button></div></header>
  {user.permissions.includes('marketplace_reports.read')&&<a className={"fat-link "+(styles.reportLink)} href="/reports/marketplaces"><span className={styles.reportBrands}><b>WB</b><b>O</b></span><span><strong>Отчёт по продажам WB и Ozon</strong><small>Выручка, возвраты, графики по дням и выгрузка CSV</small></span><ArrowUpRight size={22}/></a>}
  {loading?<div className={styles.loading} role="status">Загружаем показатели продаж…</div>:<>
   <div className={styles.metrics}>
    {[{help:'monitor.total' as const,label:'Товаров в мониторинге',count:rows.length,icon:Package,filter:'all',note:'Все товары в этом списке'},{help:'monitor.stock' as const,label:'Риск дефицита',count:risky,icon:ShieldAlert,filter:'stock',note:'Запас ниже заданного порога'},{help:'monitor.ads' as const,label:'Превышение ДРР',count:ads,icon:TrendingUp,filter:'ads',note:'Превышен три дня подряд'},{help:'monitor.missing' as const,label:'Нет расчёта покрытия',count:missing,icon:BarChart3,filter:'missing',note:'Нет данных для расчёта'}].map(card=><HelpAction key={card.filter} help={{id:card.help,context:{value:card.count,unit:'number'}}}><button type="button" className={"fat-record-option "+(styles.metric)} data-tone={card.filter} aria-pressed={filter===card.filter} onClick={()=>setFilter(card.filter)}><span><card.icon size={17}/>{card.label}</span><strong>{card.count}</strong><small>{card.note}</small></button></HelpAction>)}
   </div>
   <div className={styles.charts}><MonitorChart rows={rows} kind="cover"/><MonitorChart rows={rows} kind="drr"/></div>
   <section className={styles.panel}><div className={styles.panelHeading}><div><HelpHeading as="h3" help={{id:'sales-overview.d153d0fe'}}>Показатели по товарам</HelpHeading><p>Найдено {matching.length} из {rows.length} товаров</p></div></div>
    <form className={styles.filters} onSubmit={event=>event.preventDefault()} aria-label="Фильтры продаж"><label className={styles.search}><Search size={17}/><input type="search" aria-label="Поиск товара в продажах" placeholder="Название или артикул" value={query} onChange={event=>setQuery(event.target.value)}/></label><Select label="Показать" aria-label="Фильтр показателей продаж" value={filter} onChange={event=>setFilter(event.target.value)}><option value="all">Все товары</option><option value="stock">Риск дефицита</option><option value="ads">Превышение ДРР</option><option value="missing">Нет расчёта покрытия</option></Select></form>
    <div className={styles.tableScroll}><AdaptiveTable mobileLayout="table"><thead><tr><th>Товар / артикул<ContextHelp help={{id:'sales-overview.06e55d22'}}/></th><th>Цена<ContextHelp help={{id:'sales-overview.367e2792'}}/></th><th>Ценовой коридор<ContextHelp help={{id:'sales-overview.9b0bc0a3'}}/></th><th>Покрытие, дней<ContextHelp help={{id:'sales-overview.4aa6b70d'}}/></th><th>ДРР<ContextHelp help={{id:'sales-overview.97c80432'}}/></th><th>Обновлено<ContextHelp help={{id:'sales-overview.484f3ba9'}}/></th></tr></thead><tbody>{matching.map(row=><tr key={text(row.sku_id)}><td><strong>{text(row.name)}</strong><small>{text(row.code)}</small></td><td>{formatDashboardMoney(text(row.price))}</td><td>{quantity(row.price_floor)} — {quantity(row.price_ceiling)} ₽</td><td>{quantity(row.cover_days)} {!!row.stock_risk&&<span className={styles.badge} data-tone="stock">Риск дефицита</span>}</td><td>{quantity(row.drr_pct)}{numeric(row.drr_pct)!==null?'%':''} {!!row.drr_exceeded_3_days&&<span className={styles.badge} data-tone="ads">Превышен 3 дня</span>}</td><td>{row.updated_at?text(row.updated_at).slice(0,19).replace('T',' '):'—'}</td></tr>)}</tbody></AdaptiveTable></div>
    {!matching.length&&<p className={styles.empty}>{rows.length?'Товары не найдены. Измените поиск или фильтр.':'Показателей пока нет. Добавьте дневные данные для расчёта.'}</p>}
   </section>
  </>}
  <details className={styles.help}><summary>Как рассчитываются показатели</summary><p>Дни покрытия и ДРР считаются по загруженным ежедневным наблюдениям. Нет продаж — нет значения покрытия. Для рекламного сигнала нужны три последовательных дня и минимум 30 кликов в каждый. Графики показывают текущие показатели товаров, независимо от фильтра таблицы.</p></details>
 </div>;
}
function MonitorChart({rows,kind}:{rows:Row[];kind:'cover'|'drr'}) {
 const field=kind==='cover'?'cover_days':'drr_pct';
 const records=rows.filter(row=>numeric(row[field])!==null).sort((a,b)=>kind==='cover'?Number(a[field])-Number(b[field]):Number(b[field])-Number(a[field])).slice(0,6);
 const maximum=Math.max(1,...records.map(row=>Number(row[field])));
 return <article className={styles.chart}><div className={styles.panelHeading}><div><HelpHeading as="h3" help={{id:kind==='cover'?'monitor.stock':'monitor.ads'}}>{kind==='cover'?'Покрытие запасом':'Расходы на рекламу'}</HelpHeading><p>{kind==='cover'?'Товары с наименьшим покрытием · дни':'Наибольший ДРР · доля расходов от выручки'}</p></div><span className={styles.chartTag}>ТОП {records.length||'—'}</span></div>
  {records.length?<ul className={styles.barList}>{records.map(row=><li key={text(row.sku_id)}><div><span title={text(row.name)}>{text(row.name)}</span><strong>{quantity(row[field])}{kind==='drr'?'%':' дн.'}</strong></div><svg viewBox="0 0 400 10" role="img" aria-label={text(row.name)+': '+quantity(row[field])+(kind==='drr'?'%':' дней')}><rect width="400" height="10" rx="5" fill="var(--chart-track)"/><rect width={Math.max(0,Number(row[field]))/maximum*400} height="10" rx="5" fill={kind==='cover'?(row.stock_risk?'var(--chart-6)':'var(--chart-1)'):(row.drr_exceeded_3_days?'var(--chart-6)':'var(--chart-4)')}/></svg></li>)}</ul>:<div className={styles.chartEmpty}><BarChart3 size={30}/><p>Нет данных для построения графика</p><small>Добавьте ежедневные наблюдения</small></div>}
 </article>;
}
