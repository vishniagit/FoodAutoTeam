'use client';
import {useState} from 'react';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {routes,allowed} from '../../lib/nav';
import {number} from '../../lib/format';
import {helpMoney,type HelpReference} from '../../lib/contextHelp';
import {Badge,EmptyState,EntityHeader,ErrorState,KpiRow,Skeleton,Tabs,Button} from '../../ui';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {FinanceMonthPicker} from './FinanceMonthPicker';
import {useSession} from '../workspace/AppShell';
import {ExpenseStructureChart} from './ExpenseStructureChart';
import {ExpenseStructureMonths} from './ExpenseStructureMonths';
import {shareChange,shareLabel,structureHelp,type ExpenseStructureReport,type StructureRow} from './expenseStructure';
import s from './ExpenseStructure.module.css';
import {ExpenseBasis,useExpenseBasis} from './ExpenseBasis';
import {expenseModeHref} from './expensePlans';
import {ExpensePnlBridge} from './ExpensePnlBridge';
export function ExpenseStructure({embedded=false}:{embedded?:boolean}={}){
 const period=usePeriod(),path=usePathname(),user=useSession(),[opened,setOpened]=useState('marketplace'),[provider,setProvider]=useState('all');
 const basis=useExpenseBasis(),modeQuery=basis.mode==='plan'?'&mode=plan':'';
 const query=useQuery({queryKey:['expense-structure',period,basis.mode],queryFn:()=>api<ExpenseStructureReport>('/v2/finance/structure?'+period.slice(1)+'&months=6'+modeQuery)});
 const data=query.data,tabs=routes.filter(r=>(r.href==='/finance'||r.href.startsWith('/finance/'))&&allowed(r,user.permissions)).map(r=>r.href==='/finance'?{...r,label:'Прибыль'}:r);
 const tools=data&&<><Link className={embedded?'fat-button fat-button-secondary':'fat-link'} href={expenseModeHref('/finance/unit',basis.mode,data)}>Ставки по товарам</Link><a className={embedded?'fat-button fat-button-secondary':'fat-link'} href={'/api/v2/finance/structure.xlsx?'+period.slice(1)+'&months=6'+modeQuery} download>Скачать XLSX</a></>;
 const header=<>{embedded?<h2>Структура расходов</h2>:<><EntityHeader title="Структура расходов" description="Из каждых 100 ₽ выручки: площадки, товар, бизнес и остаток" period={<><PeriodPicker/><FinanceMonthPicker/></>} menu={tools||undefined}/><Tabs items={tabs} active={path}/></>}<ExpenseBasis mode={basis.mode} onChange={basis.change} scenario={data?.scenario}/></>;
 if(query.isPending)return <>{header}<Skeleton label="Загрузка структуры расходов" retry={()=>void query.refetch()}/></>;
 if(query.error||!data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 if(Number(data.total.revenue)<=0)return <>{header}<EmptyState title="Нет продаж за период" description="Выберите период с положительной выручкой после возвратов. При нулевой или отрицательной выручке доли не определяются."/></>;
 const t=data.total,profit=t.profit_net_share??t.profit_net_known_share;
 const select=(key:string)=>{setOpened(key);requestAnimationFrame(()=>document.getElementById('structure-'+key)?.scrollIntoView({block:'start',behavior:'smooth'}))};
 const groups=data.group_totals;
 const kpis=[...(['marketplace','goods','business'] as const).map((key,index)=>{const g=groups.find(g=>g.key===key)!;const delta=shareChange(g?.share,g?.previous_share);return {label:['Площадкам','Товар','Расходы бизнеса'][index],value:shareLabel(g?.share),help:g?structureHelp(data,g):{id:'finance-structure.overview'} as const,delta:delta==null?undefined:(delta>0?'+':'')+number(delta)+' п. п.',deltaTone:delta==null?'neutral' as const:delta>0?'danger' as const:'success' as const,note:g?.complete?'Данные полные':key==='goods'?`Неполная себестоимость · ${t.cost_coverage??'неизвестно'} % выручки`:'Оценка / нет данных'}}),
  {label:'Осталось',value:shareLabel(profit),tone:profit==null?'slate' as const:Number(profit)<0?'rose' as const:'mint' as const,help:{id:'finance-structure.profit',context:{value:t.profit_net??t.profit_net_known,unit:'money',since:data.since,until:data.until,complete:t.profit_net!=null}} as const,note:t.profit_net==null?'Неполный итог · известная часть':basis.mode==='plan'?'Расчёт при плановых расходах':t.profit_basis==='closed_pnl_snapshot'?'Закрытый P&L':data.pnl_bridge?'Начисления до поправок P&L':'Прибыль по источникам',delta:shareChange(profit,data.previous.total.profit_net_share)==null?undefined:number(shareChange(profit,data.previous.total.profit_net_share)!)+' п. п.'}];
 return <div className={s.workspace}>{header}<KpiRow items={kpis} label="Доли расходов и прибыли" help={{id:'finance-structure.overview'}}/>
  <div className={s.toolbar}><p>{data.since} — {data.until} · {helpMoney(t.revenue)} выручки · {number(t.units)} шт.</p>{embedded&&<div className="fat-row">{tools}</div>}</div>
  {data.pnl_bridge&&<ExpensePnlBridge data={data.pnl_bridge}/>}{!data.pnl_bridge&&data.closed_months?.length? <p className={s.panel}>В период входят закрытые месяцы: {data.closed_months.join(', ')}. Для сверки со снимком P&L откройте полный календарный месяц.</p>:null}
  {!!data.quality.length&&<details open className={s.panel} aria-label="Полнота структуры"><summary>Что влияет на точность · {data.quality.length}</summary><ul>{data.quality.map(q=><li key={q.key}>{q.title}{q.href&&<> · <Link className="fat-link" href={q.href}>Исправить</Link></>}</li>)}</ul></details>}
  <ExpenseStructureChart data={data} selected={opened} onSelect={select}/>
  <section className={s.panel} aria-label="Статьи расходов"><HelpHeading as="h2" help={{id:'finance-structure.overview'}}>Статьи расходов</HelpHeading><p>Рост доли расходов отмечен знаком «+». {basis.mode==='plan'?'Сравнение с текущими расходами за тот же период':'Предыдущий период'}: {data.previous.since} — {data.previous.until}. Оплата производства, переводы и тело займов показаны в движении денег и повторно не списываются из прибыли.</p>
   {data.groups.map(group=><details id={'structure-'+group.key} className={s.group} key={group.key} open={opened===group.key} onToggle={event=>{const open=event.currentTarget.open;setOpened(current=>open?group.key:current===group.key?'':current)}}><summary>{group.label} · {shareLabel(groups.find(g=>g.key===group.key)?.share)}</summary>
    {group.key==='marketplace'&&<><div className={s.filters} role="group" aria-label="Площадка удержаний">{[['all','Все'],['wb','WB'],['ozon','Ozon'],['ym','Яндекс Маркет']].map(([key,label])=><Button variant="secondary" type="button" key={key} aria-pressed={provider===key} onClick={()=>setProvider(key)}>{label}</Button>)}</div><p>Отбор меняет только статьи площадок. Доли относятся к выручке выбранной площадки; итог бизнеса остаётся общим.</p></>}
    <StructureTable data={data} rows={data.rows.filter(r=>r.group===group.key)} provider={group.key==='marketplace'?provider:'all'} label={'Статьи: '+group.label}/>
   </details>)}
  </section><ExpenseStructureMonths data={data}/>
 </div>;
}
type Line={row:StructureRow;amount:string|null;share:string|null;complete:boolean;perUnit:string|null|undefined;change:number|null;help:HelpReference;source:string};
const structureColumns:ColumnDef<Line>[]=[
 {id:'label',header:'Статья',cell:({row:{original:{row,help}}})=><><span>{row.href?<Link className="fat-link" href={row.href}>{row.label}</Link>:row.label}<ContextHelp help={help}/></span>{row.included===false&&<small>Источник исключён из прибыли</small>}{row.coverage!=null&&<small>Себестоимость: {row.coverage} % выручки</small>}</>},
 {id:'amount',header:'₽',cell:({row:{original:l}})=><>{l.amount==null?'—':helpMoney(l.amount)}{!l.complete&&<Badge tone="warning">{l.amount==null?'нет данных':'оценка'}</Badge>}</>},
 {id:'share',header:'% выручки',cell:({row})=>shareLabel(row.original.share)},
 {id:'perUnit',header:'₽ на шт.',meta:{help:{id:'finance-structure.per-unit'}},cell:({row:{original:l}})=>l.perUnit==null?'—':helpMoney(l.perUnit,'RUB',6)},
 {id:'change',header:'К прошлому, п. п.',meta:{help:{id:'finance-structure.change'}},cell:({row:{original:{change}}})=><span className={change!=null&&change>0?s.growth:change!=null&&change<0?s.decline:undefined}>{change==null?'—':(change>0?'+':'')+number(change)}</span>},
 {id:'source',header:'Источник',cell:({row})=>row.original.source}];
function StructureTable({data,rows,provider,label}:{data:ExpenseStructureReport;rows:StructureRow[];provider:string;label:string}){
 const lines=rows.map((row):Line=>{
  const parts=provider==='all'?null:row.providers?.filter(p=>p.provider===provider),part=parts?.[0];
  const amount=parts?part?.amount??null:row.amount,share=parts?part?.share??null:row.share,complete=parts?part?.complete??false:row.complete;
  const change=parts?shareChange(part?.share,part?.previous_share):shareChange(row.share,row.previous_share);
  return {row,amount,share,complete,change,perUnit:parts?part?.per_unit:row.per_unit,help:structureHelp(data,{...row,amount,share,complete,source:provider==='all'?row.source:provider==='wb'?'WB':'Ozon'},parts?part?.revenue??null:data.total.revenue),
   source:provider==='all'?row.source:part?.estimate?'оценка WB':part?(data.scenario?.mode==='plan'?'План / отчёт ':'отчёт ')+(provider==='wb'?'WB':provider==='ym'?'Яндекс Маркета':'Ozon'):'нет данных'};
 });
 return <DataTable data={lines} columns={structureColumns} label={label} mobileCards sortable={false} rowId={l=>l.row.key} className={s.table}/>;
}
