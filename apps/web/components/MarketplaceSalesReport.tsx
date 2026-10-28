'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useEffect, useId, useRef, useState} from 'react';
import {ArrowRight, BarChart3, CalendarDays, ChevronLeft, ChevronRight, Clock, Download, Info, Package, RefreshCw, RotateCcw, Search, ShoppingBag, TrendingUp} from 'lucide-react';
import {api} from '../lib/api';
import type {User} from '../lib/types';
import {MARKETPLACE_NAMES,MARKETPLACE_PROVIDERS} from '../lib/marketplaces';
import styles from './MarketplaceSalesReport.module.css';
import {ContextHelp,HelpHeading} from '../ui/ContextHelp';
import {Button} from '../ui';

type Provider = 'wb' | 'ozon' | 'ym';
type Totals = {sales_quantity:number; returns_quantity:number; sales_amount:string; returns_amount:string; net_quantity:number; net_amount:string};
type Product = Totals & {sku:string; article:string; name:string; name_source?:string};
type Day = Totals & {day:string};
type Report = {provider:Provider; since:string; until:string; updated_at:string; notes:string; operation_count:number; totals:Totals; daily:Day[]; products:Product[]};
type Source = {provider:Provider; configured:boolean; report:Report|null; next_retry_at:string|null};
type Sources = {since:string; until:string; sources:Source[]};
type Job = {id:string; since:string; until:string; status:string; progress:string; next_attempt_at?:string; waiting?:boolean; pages?:number; results:Partial<Record<Provider,{ok:boolean; error?:string}>>};
const providers:Provider[] = MARKETPLACE_PROVIDERS;
const names=MARKETPLACE_NAMES;
const rub = (value:string|number) => new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:2}).format(Number(value));
const number = (value:number) => new Intl.NumberFormat('ru-RU').format(value);
const todayAt = (instant:number) => new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Moscow'}).format(instant);
const shiftDay = (day:string,offset:number) => new Date(Date.parse(day+'T00:00:00Z')+offset*86400000).toISOString().slice(0,10);
const shortDay = (day:string) => new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'short',timeZone:'UTC'}).format(new Date(day+'T00:00:00Z'));
const periodText = (since:string,until:string) => since===until?shortDay(since):`${shortDay(since)} — ${shortDay(until)}`;
const message = (error:unknown) => error instanceof Error ? error.message : 'Не удалось загрузить отчёт';
const validPeriod = (since:string,until:string,today:string) => !!since&&!!until&&since<=until&&until<=today&&(Date.parse(until)-Date.parse(since))/86400000<31;

function Brand({provider,small=false}:{provider:Provider;small?:boolean}) {
  return <span className={`${styles.brand} ${small?styles.brandSmall:''}`} data-brand={provider} aria-hidden="true">{provider==='wb'?'WB':provider==='ym'?'ЯМ':'O'}</span>;
}

export function MarketplaceSalesReport({user,initialPeriod,onPeriod}:{user:User;initialPeriod?:{since:string;until:string};onPeriod?:(since:string,until:string)=>void}) {
  const [since,setSince]=useState(()=>initialPeriod?.since??todayAt(Date.now())), [until,setUntil]=useState(()=>initialPeriod?.until??todayAt(Date.now()));
  useEffect(()=>{onPeriod?.(since,until);},[since,until,onPeriod]);
  const [provider,setProvider]=useState<Provider>('wb');
  const [data,setData]=useState<Sources|null>(null), [job,setJob]=useState<Job|null>(null);
  const [error,setError]=useState(''), [loading,setLoading]=useState(true), [starting,setStarting]=useState(false);
  const [revision,setRevision]=useState(0), [clock,setClock]=useState(()=>Date.now());
  useEffect(()=>{const timer=setInterval(()=>setClock(Date.now()),30000);return()=>clearInterval(timer);},[]);
  const live=useRef(true),allowLatest=useRef(true);
  useEffect(()=>{live.current=true;return()=>{live.current=false;};},[]);
  const running=starting || !!job&&['queued','running'].includes(job.status);
  const waiting=running&&!!job?.waiting&&!!job.next_attempt_at&&Date.parse(job.next_attempt_at)>clock;
  const readKey=since+'|'+until+'|'+revision;
  const [previousReadKey,setPreviousReadKey]=useState(readKey);
  const canSync=user.permissions.includes('marketplace_reports.sync');
  const today=todayAt(clock);
  const valid=validPeriod(since,until,today);
  const source=data?.sources.find(item=>item.provider===provider);
  const report=source?.report;
  const cooldown=!!source?.next_retry_at&&Date.parse(source.next_retry_at)>clock;

  if(previousReadKey!==readKey){setPreviousReadKey(readKey);setData(null);setLoading(valid);setError('');}

  useEffect(()=>{
    let active=true;
    if(!valid)return()=>{active=false;};
    api<Sources>('/marketplace-reports?'+new URLSearchParams({since,until})).then(async value=>{
      if(!active)return;
      if(allowLatest.current&&!value.sources.some(item=>item.report)){
        allowLatest.current=false;
        const latest=await api<Sources|null>('/marketplace-reports/latest');
        if(!active)return;
        if(latest&&validPeriod(latest.since,latest.until,todayAt(Date.now()))&&(latest.since!==since||latest.until!==until)){
          setSince(latest.since);setUntil(latest.until);return;
        }
      }
      allowLatest.current=false;setData(value);
    }).catch(e=>{if(active)setError(message(e));}).finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[since,until,revision,valid]);

  useEffect(()=>{
    if(!job||!['queued','running'].includes(job.status))return;
    let active=true;
    const timer=setTimeout(async()=>{
      try {
        const value=await api<Job>('/marketplace-reports/jobs/'+job.id);
        if(!active)return;
        setJob(value);
        if(!['queued','running'].includes(value.status))setRevision(n=>n+1);
      } catch(e){if(active){setError(message(e));setJob(null);}}
    },job.waiting?30000:1500);
    return()=>{active=false;clearTimeout(timer);};
  },[job]);

  async function sync(target:Provider) {
    if(running||!valid)return;
    setStarting(true);setError('');setJob(null);
    try {
      const value=await api<Job>('/marketplace-reports/sync','POST',{since,until,provider:target});
      if(live.current){setSince(value.since);setUntil(value.until);setJob(value);}
    } catch(e){if(live.current)setError(message(e));}
    finally{if(live.current)setStarting(false);}
  }

  function applyPeriod(start:string,end:string){allowLatest.current=false;setJob(null);setSince(start);setUntil(end);setRevision(n=>n+1);}

  return <div className={styles.workspace} data-provider={provider}>
    <header className={styles.hero}>
      <div><span className={styles.eyebrow}><BarChart3 size={15}/> ДАННЫЕ WB / OZON</span><HelpHeading as="h2" help={{id:'marketplace-sales-report.8eb91911'}}>Продажи на маркетплейсах</HelpHeading><p>Продажи и возвраты из API ваших кабинетов.</p></div>
      <div className={styles.heroPeriod}><CalendarDays size={18}/><span>{periodText(since,until)}<small>{since.slice(0,4)} · {since===today&&until===today?'сегодняшний день ещё идёт':'выбранный период'}</small></span></div>
    </header>

    <div className={styles.platforms} role="tablist" aria-label="Площадки отчёта">
      {providers.map((item,index)=>{
        const saved=data?.sources.find(value=>value.provider===item)?.report;
        return <button key={item} type="button" role="tab" id={'report-tab-'+item} aria-selected={provider===item} aria-controls={'report-panel-'+item} tabIndex={provider===item?0:-1} className={"fat-control "+(styles.platformTab)} onClick={()=>setProvider(item)} onKeyDown={event=>{
          if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
          event.preventDefault();const next=event.key==='Home'?0:event.key==='End'?1:(index+1)%2;
          setProvider(providers[next]);document.getElementById('report-tab-'+providers[next])?.focus();
        }}>
          <Brand provider={item}/><span className={styles.platformName}><strong>{names[item]}</strong><small>{saved?'Получено из API':loading?'Читаем данные…':'Нет отчёта за период'}</small></span>
          <span className={styles.platformValue}>{saved?rub(saved.totals.net_amount):'—'}<small>за вычетом возвратов</small></span>
        </button>;
      })}
    </div>

    <PeriodForm key={since+'|'+until} since={since} until={until} today={today} disabled={running} onApply={applyPeriod}/>
    {error&&<div className={styles.error} role="alert"><Info size={18}/>{error}<Button variant="secondary" type="button" onClick={()=>setRevision(n=>n+1)}>Повторить</Button></div>}
    {running&&<div className={styles.notice} role="status">{waiting?<Clock size={17}/>:<RefreshCw size={17} className={styles.spinning}/>}<span><strong>{waiting?'Ожидаем следующего запроса':'Обновляем отчёт'}</strong>{waiting&&job?.next_attempt_at?`Продолжим автоматически после ${new Date(job.next_attempt_at).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit',timeZone:'Europe/Moscow'})} мск, ${shortDay(todayAt(Date.parse(job.next_attempt_at)))}. Осталось ${Math.max(1,Math.ceil((Date.parse(job.next_attempt_at)-clock)/60000))} мин. Сохранено страниц: ${job.pages??0}.`:`${job?.progress||'Запускаем загрузку'} · Загрузка продолжается в фоне; приложение можно закрыть.`}</span></div>}
    {job&&!running&&<div className={styles.notice} role="status"><Info size={17}/><span>{job.status==='done'?'Данные обновлены.':job.status==='partial'?'Обновлена часть данных.':'Обновление не завершено.'}</span></div>}

    {providers.map(item=><section key={item} hidden={provider!==item} id={'report-panel-'+item} role="tabpanel" aria-labelledby={'report-tab-'+item} data-help-anchor>
      {provider===item&&<>
        <div className={styles.sourceNote}><span className={styles.realBadge}><i/>Реальные данные {names[item]}</span><span>{report?'Сохранённый отчёт · '+periodText(report.since,report.until):'Данные за период ещё не загружены'}</span></div><div className={styles.sheetHeading}>
          <div className={styles.sheetTitle}><Brand provider={item} small/><div><h2>{names[item]}</h2><p>{item==='wb'?'По дате продажи и возврата':item==='ym'?'По отчёту реализации':'По дате товарного начисления'} · До комиссий и удержаний</p></div></div>
          <div className={styles.actions}>
            {canSync&&<button type="button" className={`fat-button fat-button-secondary ${styles.outlineButton}`} disabled={running||loading||!valid||!source?.configured||cooldown} onClick={()=>void sync(item)}><RefreshCw size={15}/>Обновить {names[item]}</button>}
            {report&&<a className={`fat-button fat-button-primary ${styles.solidButton}`} href={'/api/marketplace-reports/csv?'+new URLSearchParams({since,until,provider:item})}><Download size={16}/>Скачать CSV</a>}
          </div>
        </div>
        {!loading&&source&&!source.configured&&<div className={styles.error} role="alert"><Info size={18}/>Ключ API не заполнен на сервере.</div>}
        {cooldown&&source?.next_retry_at&&<div className={styles.cooldown} role="status"><Clock size={18}/><span><strong>Следующее обновление — после {new Date(source.next_retry_at).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit',timeZone:'Europe/Moscow'})} мск, {shortDay(todayAt(Date.parse(source.next_retry_at)))}</strong>Площадка ограничила частоту запросов. Сохранённые данные доступны для просмотра и скачивания.</span></div>}
        {job?.results[item]?.error&&<div className={styles.error} role="alert"><Info size={18}/>{job.results[item]?.error}</div>}
        {loading?<ReportSkeleton/>:report?<ReportDashboard key={item+'|'+report.updated_at} report={report}/>:!error&&<div className={styles.empty}><BarChart3 size={36}/><HelpHeading as="h3" help={{id:'marketplace-sales-report.12400df6'}}>За этот период пока нет отчёта</HelpHeading><p>Выберите другой период или обновите данные {names[item]}.{cooldown?' Новая загрузка будет доступна после окончания ограничения.':''}</p></div>}
      </>}
    </section>)}
    <p className={styles.disclaimer}><Info size={14}/> Суммы указаны в ценах продавца. Это выручка до удержаний, а не прибыль или выплата. Даты учёта WB и Ozon различаются.</p>
  </div>;
}

function PeriodForm({since,until,today,disabled,onApply}:{since:string;until:string;today:string;disabled:boolean;onApply:(since:string,until:string)=>void}) {
  const [start,setStart]=useState(since),[end,setEnd]=useState(until);
  const valid=validPeriod(start,end,today);
  const presets=[{label:'Сегодня',start:today,end:today},{label:'Вчера',start:shiftDay(today,-1),end:shiftDay(today,-1)},{label:'7 дней',start:shiftDay(today,-6),end:today},{label:'30 дней',start:shiftDay(today,-29),end:today}];
  return <form className={styles.periodForm} onSubmit={event=>{event.preventDefault();if(valid)onApply(start,end);}} aria-label="Форма периода отчёта">
    <div className={styles.periodTop}><span className={styles.formLabel}><CalendarDays size={16}/>Период отчёта</span><div className={styles.presets} aria-label="Быстрый выбор периода">{presets.map(preset=><button className="fat-control" key={preset.label} type="button" disabled={disabled} aria-pressed={start===preset.start&&end===preset.end} onClick={()=>{setStart(preset.start);setEnd(preset.end);onApply(preset.start,preset.end);}}>{preset.label}</button>)}</div></div>
    <fieldset className={styles.dateFields}><legend>Начало и конец периода</legend>
      <label>Дата начала<input type="date" aria-label="Начало периода продаж" value={start} max={today} disabled={disabled} onChange={event=>setStart(event.target.value)} required/></label>
      <label>Дата окончания<input type="date" aria-label="Конец периода продаж" value={end} min={start} max={today} disabled={disabled} onChange={event=>setEnd(event.target.value)} required/></label>
      <button type="submit" className={`fat-button fat-button-primary ${styles.solidButton}`} disabled={disabled||!valid}>Показать отчёт<ArrowRight size={16}/></button>
      <span className={styles.periodHint}>Период до 31 дня.<br/>Выбор периода не запускает новую загрузку.</span>
    </fieldset>
    {!valid&&<p className={styles.validation} role="alert">Выберите период от 1 до 31 дня, без будущих дат.</p>}
  </form>;
}

function ReportSkeleton(){return <div className={styles.skeleton} role="status" aria-label="Читаем сохранённый отчёт"><div/><div/><div/><div/><span>Читаем сохранённый отчёт…</span></div>;}

function ReportDashboard({report}:{report:Report}) {
  const totals=report.totals;
  const average=totals.sales_quantity?Number(totals.sales_amount)/totals.sales_quantity:null;
  return <>
    <div className={styles.kpis}>
      <article className={`${styles.kpi} ${styles.kpiFeatured}`}><span><TrendingUp size={17}/>Выручка после возвратов</span><strong>{rub(totals.net_amount)}</strong><small>{number(totals.net_quantity)} шт. за вычетом возвратов</small></article>
      <article className={styles.kpi}><span><ShoppingBag size={17}/>Продано</span><strong>{number(totals.sales_quantity)}<em>шт.</em></strong><small>На сумму {rub(totals.sales_amount)}</small></article>
      <article className={styles.kpi}><span><RotateCcw size={17}/>Возвращено</span><strong>{number(totals.returns_quantity)}<em>шт.</em></strong><small>На сумму {rub(totals.returns_amount)}</small></article>
      <article className={styles.kpi}><span><Package size={17}/>Средняя цена продажи</span><strong>{average===null?'—':rub(average)}</strong><small>За один проданный товар</small></article>
    </div>
    <div className={styles.charts}><DailyChart report={report}/><TopProducts report={report}/></div>
    <DetailsTable report={report}/>
    <div className={styles.reportFoot}><span><Clock size={14}/>Получено из API {new Date(report.updated_at).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit',timeZone:'Europe/Moscow'})}</span><details><summary><Info size={14}/>Источник и расчёт</summary><p>{report.notes}</p><p>Товарных операций: {number(report.operation_count)}. Получение данных не происходит автоматически при просмотре отчёта.</p><p>Отсутствие операций за день показано нулём только внутри полностью загруженного периода.</p></details></div>
  </>;
}

function daysOf(report:Report):Day[] {
  const days:Day[]=[];
  for(let day=report.since;day<=report.until;day=shiftDay(day,1)) {
    days.push(report.daily.find(item=>item.day===day)||{day,sales_quantity:0,returns_quantity:0,net_quantity:0,sales_amount:'0.00',returns_amount:'0.00',net_amount:'0.00'});
  }
  return days;
}

function DailyChart({report}:{report:Report}) {
  const [metric,setMetric]=useState<'money'|'quantity'>('money');
  const days=daysOf(report);
  const [activeDay,setActiveDay]=useState(report.until);
  const container=useRef<HTMLDivElement>(null),[width,setWidth]=useState(680);
  useEffect(()=>{
    if(!container.current||typeof ResizeObserver==='undefined')return;
    const observer=new ResizeObserver(entries=>{if(entries[0])setWidth(Math.max(280,entries[0].contentRect.width));});
    observer.observe(container.current);return()=>observer.disconnect();
  },[]);
  const selected=days.find(day=>day.day===activeDay)||days[days.length-1];
  const saleValue=(day:Day)=>metric==='money'?Number(day.sales_amount):day.sales_quantity;
  const returnValue=(day:Day)=>metric==='money'?Number(day.returns_amount):day.returns_quantity;
  const peak=Math.max(1,...days.flatMap(day=>[saleValue(day),returnValue(day)]));
  const magnitude=10**Math.floor(Math.log10(peak/4));
  const step=Math.max(metric==='quantity'?1:0.01,Math.ceil(peak/4/magnitude)*magnitude);
  const maximum=step*4;
  const left=metric==='money'?55:36,right=12,top=20,bottom=205,plotWidth=width-left-right;
  const slot=plotWidth/days.length,barWidth=Math.min(30,slot*0.3),height=(value:number)=>value/maximum*(bottom-top);
  const tickEvery=Math.max(1,Math.ceil(days.length/(width<440?4:7)));
  const chartValue=(value:number)=>metric==='money'?rub(value):number(value)+' шт.';
  return <article className={styles.chartCard} data-help-anchor>
    <div className={styles.cardHeading}><div><HelpHeading as="h3" help={{id:'marketplace-sales-report.5c245422'}}>Динамика продаж</HelpHeading><p>{periodText(report.since,report.until)} · По дням</p></div><div className={styles.metricSwitch} aria-label="Показатель графика"><button className="fat-control" type="button" aria-pressed={metric==='money'} onClick={()=>setMetric('money')} aria-label="Суммы на графике">₽</button><button className="fat-control" type="button" aria-pressed={metric==='quantity'} onClick={()=>setMetric('quantity')} aria-label="Количество на графике">шт.</button></div></div>
    <div className={styles.legend}><span><i/>Продажи</span><span><i/>Возвраты</span><small>{metric==='money'?'Рубли':'Товары, шт.'}</small></div>
    {report.daily.length?<>
      <div className={styles.chartCanvas} ref={container}>
        <svg viewBox={`0 0 ${width} 240`} role="group" aria-label={`График продаж и возвратов ${names[report.provider]}`}>
          <title>Продажи и возвраты по дням. Выберите день для подробностей.</title>
          {[0,1,2,3,4].map(index=>{const value=step*index,y=bottom-height(value);return <g key={index}><line x1={left} x2={width-right} y1={y} y2={y} className={styles.gridLine}/><text x={left-10} y={y+4} textAnchor="end" className={styles.axisLabel}>{new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(value)}</text></g>;})}
          {days.map((day,index)=>{
            const center=left+slot*(index+0.5),sales=height(saleValue(day)),returns=height(returnValue(day));
            return <g key={day.day} role="button" tabIndex={0} aria-label={`${shortDay(day.day)}: продажи ${chartValue(saleValue(day))}, возвраты ${chartValue(returnValue(day))}`} onMouseEnter={()=>setActiveDay(day.day)} onFocus={()=>setActiveDay(day.day)} onClick={()=>setActiveDay(day.day)} onKeyDown={event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();setActiveDay(day.day);}}} className={styles.chartDay}>
              <rect x={center-slot/2+2} y={top-8} width={Math.max(1,slot-4)} height={bottom-top+8} rx="5" fill={day.day===activeDay?'var(--report-soft)':'transparent'}/>
              <rect x={center-barWidth-2} y={bottom-sales} width={barWidth} height={sales} rx="3" className={styles.salesBar}/>
              <rect x={center+2} y={bottom-returns} width={barWidth} height={returns} rx="3" className={styles.returnsBar}/>
              {(index%tickEvery===0||index===days.length-1)&&<text x={center} y={bottom+23} textAnchor="middle" className={styles.axisLabel}>{new Intl.DateTimeFormat('ru-RU',{day:'2-digit',month:'2-digit',timeZone:'UTC'}).format(new Date(day.day+'T00:00:00Z'))}</text>}
            </g>;
          })}
        </svg>
      </div>
      <div className={styles.chartDetail} aria-live="polite"><strong>{shortDay(selected.day)}</strong><span><i/>Продажи <b>{chartValue(saleValue(selected))}</b></span><span><i/>Возвраты <b>{chartValue(returnValue(selected))}</b></span></div>
    </>:<div className={styles.chartEmpty}><BarChart3 size={30}/><p>Продаж и возвратов за этот период нет.</p></div>}
  </article>;
}

function TopProducts({report}:{report:Report}) {
  const products=[...report.products].sort((a,b)=>Number(b.sales_amount)-Number(a.sales_amount)).filter(product=>product.sales_quantity>0).slice(0,5);
  const peak=Math.max(1,...products.map(product=>Number(product.sales_amount)));
  return <article className={styles.chartCard} data-help-anchor>
    <div className={styles.cardHeading}><div><HelpHeading as="h3" help={{id:'marketplace-sales-report.3f7015b9'}}>Товары-лидеры</HelpHeading><p>По сумме продаж, до возвратов</p></div><span className={styles.smallBadge}>ТОП {products.length||'—'}</span></div>
    <ol className={styles.leaders}>{products.map((product,index)=><li key={product.sku}>
      <span className={styles.rank}>{String(index+1).padStart(2,'0')}</span><div className={styles.leaderBody}>
        <div className={styles.leaderName}><strong title={product.name||product.article||product.sku}>{product.name||product.article||'Название недоступно'}</strong><b>{rub(product.sales_amount)}</b></div>
        <div className={styles.leaderBar} aria-hidden="true"><span style={{width:`${Number(product.sales_amount)/peak*100}%`}}/></div>
        <small>{number(product.sales_quantity)} шт. · {product.article?'Артикул '+product.article:'Артикул '+product.sku}</small>
      </div>
    </li>)}</ol>
    {!products.length&&<div className={styles.chartEmpty}><Package size={30}/><p>В этом периоде нет проданных товаров.</p></div>}
    {!!products.length&&<p className={styles.leaderFoot}>Показаны {products.length} из {report.products.length} товаров. Все товары — в расшифровке ниже.</p>}
  </article>;
}

function DetailsTable({report}:{report:Report}) {
  const [view,setView]=useState<'days'|'products'>('products'),[page,setPage]=useState(0);
  const [query,setQuery]=useState(''),[sort,setSort]=useState('net');
  const searchId=useId();
  const products=report.products.filter(product=>[product.sku,product.article,product.name].join(' ').toLocaleLowerCase('ru-RU').includes(query.trim().toLocaleLowerCase('ru-RU'))).sort((a,b)=>sort==='quantity'?b.sales_quantity-a.sales_quantity:sort==='sales'?Number(b.sales_amount)-Number(a.sales_amount):Number(b.net_amount)-Number(a.net_amount));
  const rows=view==='days'?report.daily:products;
  const selected=rows.slice(page*20,(page+1)*20);
  return <section className={styles.tableCard} aria-label="Расшифровка отчёта">
    <div className={styles.tableHeading}><div><HelpHeading as="h3" help={{id:'marketplace-sales-report.e617cd3f'}}>Расшифровка</HelpHeading><p>{view==='products'?`${number(rows.length)} товаров`:`${number(rows.length)} дней с операциями`} · {periodText(report.since,report.until)}</p></div><div className={styles.tableTabs}><button className="fat-control" type="button" aria-pressed={view==='products'} onClick={()=>{setView('products');setPage(0);}}>По товарам</button><button className="fat-control" type="button" aria-pressed={view==='days'} onClick={()=>{setView('days');setPage(0);}}>По дням</button></div></div>
    {view==='products'&&<form className={styles.tableFilters} onSubmit={event=>event.preventDefault()} aria-label="Фильтры товаров">
      <label className={styles.search} htmlFor={searchId}><Search size={17}/><input id={searchId} type="search" aria-label="Поиск товара в отчёте" placeholder="Артикул или название" value={query} onChange={event=>{setQuery(event.target.value);setPage(0);}}/></label>
      <label className={styles.sort}>Сортировка<select aria-label="Сортировка товаров отчёта" value={sort} onChange={event=>{setSort(event.target.value);setPage(0);}}><option value="net">По выручке после возвратов</option><option value="sales">По сумме продаж</option><option value="quantity">По количеству продаж</option></select></label>
    </form>}
    <div className={styles.tableScroll}><AdaptiveTable><thead><tr><th>{view==='days'?'Дата':'Товар / артикул'}</th><th>Продано, шт.<ContextHelp help={{id:'marketplace-sales-report.b3c7955d'}}/></th><th>Продажи, ₽<ContextHelp help={{id:'marketplace-sales-report.aa6a1f8c'}}/></th><th>Возвраты, шт.<ContextHelp help={{id:'marketplace-sales-report.e3a11a6c'}}/></th><th>Возвраты, ₽<ContextHelp help={{id:'marketplace-sales-report.10283211'}}/></th><th>После возвратов, ₽<ContextHelp help={{id:'marketplace-sales-report.7f1eec16'}}/></th></tr></thead><tbody>{selected.map(row=><tr key={'day' in row?row.day:row.sku}>
      <td>{'day' in row?<strong>{shortDay(row.day)}</strong>:<><strong>{row.name||row.article||'Название недоступно'}</strong><small>Артикул {row.sku}{row.article&&row.name?' · Артикул '+row.article:''}</small></>}</td>
      <td>{number(row.sales_quantity)}</td><td>{rub(row.sales_amount)}</td><td>{number(row.returns_quantity)}</td><td>{rub(row.returns_amount)}</td><td className={styles.netCell}>{rub(row.net_amount)}</td>
    </tr>)}</tbody></AdaptiveTable></div>
    {!rows.length&&<p className={styles.tableEmpty}>{query&&view==='products'?'Товары не найдены. Попробуйте другой артикул или название.':'За этот период операций нет.'}</p>}
    <div className={styles.tableFooter}><span>{rows.length?`${page*20+1}–${Math.min((page+1)*20,rows.length)} из ${number(rows.length)}`:'0 записей'}</span><div><button className="fat-icon-button" type="button" aria-label="Предыдущая страница отчёта" disabled={page===0} onClick={()=>setPage(value=>value-1)}><ChevronLeft size={16}/></button><span>Страница {page+1} из {Math.max(1,Math.ceil(rows.length/20))}</span><button className="fat-icon-button" type="button" aria-label="Следующая страница отчёта" disabled={(page+1)*20>=rows.length} onClick={()=>setPage(value=>value+1)}><ChevronRight size={16}/></button></div></div>
  </section>;
}
