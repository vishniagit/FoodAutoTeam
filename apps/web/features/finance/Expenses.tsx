'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useEffect,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {ArrowDownLeft,ArrowUpRight,ChartNoAxesCombined,CircleHelp,Info,Plus} from 'lucide-react';
import {api} from '../../lib/api';
import {Button,EmptyState,EntityHeader,ErrorState,Skeleton,Badge} from '../../ui';
import {MetricTiles} from '../../ui/OverviewTiles';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {SearchInput} from '../../ui/SearchInput';
import {DataTable} from '../../ui/DataTable';
import Link from 'next/link';
import {CashWorkspace,type CashCreate,type CashMode} from './CashWorkspace';
import {FinanceMonthPicker} from './FinanceMonthPicker';
import {useSession} from '../workspace/AppShell';
import {FinancialChart} from './FinancialChart';
import s from './FinanceModules.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import {ExpenseStructure} from './ExpenseStructure';
type ExpenseData={since:string;until:string;total:string;articles:{key:string;label:string;amount:string;unknown?:boolean}[];summary?:{debits:string;credits:string;net_expense:string;operations:number;unmatched:number};unmatched:number;imports:{id:string;source:string;channel:string;account:string;revision:number;rows:number;unmatched:number;updated_at:string}[];policies:unknown[]};
const money=(value:string|number)=>new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',minimumFractionDigits:0,maximumFractionDigits:2}).format(Number(value));
const date=(value:string)=>new Date(value.length===10?value+'T12:00:00':value).toLocaleDateString('ru-RU');
const importColumns:ColumnDef<ExpenseData['imports'][number]>[]=[
 {accessorKey:'source',header:'Документ / отчёт',meta:{help:{id:'finance-expenses.ca6983b8'}},cell:({row:{original:r}})=><>{r.source}<small>Версия {r.revision}</small></>},
 {id:'channel',accessorFn:r=>r.channel==='manual'?'Вручную':r.channel,header:'Источник',meta:{help:{id:'finance-expenses.8290a3db'}},cell:({row,getValue})=><>{getValue<string>()}<small>{row.original.account||'Без счёта'}</small></>},
 {accessorKey:'rows',header:'Строк',meta:{help:{id:'finance-expenses.8593c9fe'}}},
 {accessorKey:'unmatched',header:'Без статьи',meta:{help:{id:'finance-expenses.6f4584d5'}},cell:({row:{original:r}})=>r.unmatched?<Badge tone="warning">{r.unmatched}</Badge>:'0'},
 {accessorKey:'updated_at',header:'Загружен',meta:{help:{id:'finance-expenses.3ba57366'}},cell:({row})=>date(row.original.updated_at)}];
export function Expenses(){
 const user=useSession(),period=usePeriod();
 const cashTabs=['journal','matrix','cashflow','review','imports','payouts'];
 const [tab,setTab]=useState('journal'),[search,setSearch]=useState(''),[open,setOpen]=useState<CashCreate|false>(false);
 const q=useQuery({queryKey:['expenses',period],queryFn:()=>api<ExpenseData>('/v2/finance/expenses?'+period.replace(/^&/,'')),enabled:!cashTabs.includes(tab)&&tab!=='scenario'});
 const write=user.permissions.includes('finance.write'),data=q.data;
 useEffect(()=>{const params=new URLSearchParams(window.location.search);const requested=params.get('tab');if(requested&&['journal','matrix','cashflow','review','imports','payouts','scenario'].includes(requested))queueMicrotask(()=>setTab(requested));if(params.get('quick')==='1'){queueMicrotask(()=>{setTab('journal');setOpen('expense')});params.delete('quick');window.history.replaceState(window.history.state,'',window.location.pathname+(params.size?'?'+params:''))}},[]);
 const changeTab=(value:string)=>{setTab(value);setSearch('');const params=new URLSearchParams(window.location.search);if(value==='scenario')params.set('tab','scenario');else if(params.get('tab')==='scenario')params.set('tab',value);window.history.replaceState(window.history.state,'',window.location.pathname+(params.size?'?'+params:''))};
 const reports=(data?.imports??[]).filter(r=>textMatches(search,r.source,r.channel,r.account));
 return <><EntityHeader title="Расходы" description="Общие расходы бизнеса и удержания площадок" period={<><PeriodPicker/><FinanceMonthPicker/></>} primary={write?<Button onClick={()=>{setTab('journal');setOpen('expense')}}><Plus size={16} aria-hidden="true"/> Добавить расход</Button>:undefined} menu={write?<><Button variant="ghost" onClick={()=>{setTab('journal');setOpen('recurring')}}>Повторяющийся платёж</Button><Button variant="ghost" onClick={()=>{setTab('journal');setOpen('paste')}}>Вставить из Excel</Button></>:undefined}/>
 <div className={s.workspace}>
  <div className={s.toolbar}><div className={s.tabs} role="group" aria-label="Разделы расходов">{[['journal','Журнал'],['matrix','По статьям'],['cashflow','Движение денег'],['review','На проверке'],['imports','Выписка'],['payouts','Сверка'],['scenario','Текущие / плановые'],['overview','Удержания площадок'],['sources','Источники'],['rules','Правила разнесения']].map(([key,label])=><button key={key} type="button" aria-pressed={tab===key} onClick={()=>changeTab(key)}>{label}</button>)}</div>{data&&<span className={s.muted}>{date(data.since)} — {date(data.until)}</span>}</div>
  {tab==='scenario'?<ExpenseStructure embedded/>:cashTabs.includes(tab)?<CashWorkspace mode={tab as CashMode} createOpen={open} onCreateClose={()=>setOpen(false)} tools={false}/>:q.isPending?<Skeleton/>:q.error?<ErrorState error={q.error} retry={()=>{void q.refetch()}}/>:data&&<>
   {tab==='overview'&&<>
    <MetricTiles items={[
     {label:'Списания',help:{id:'finance-expenses.e087cc81'} as const,value:money(data.summary?.debits??data.articles.reduce((sum,a)=>sum+Math.max(0,-Number(a.amount)),0)),icon:ArrowUpRight,tone:'blue',note:'Все отрицательные операции без выручки'},
     {label:'Компенсации и сторно',help:{id:'finance-expenses.05fe8bbf'} as const,value:money(data.summary?.credits??data.articles.reduce((sum,a)=>sum+Math.max(0,Number(a.amount)),0)),icon:ArrowDownLeft,tone:'mint',note:'Положительные движения без выручки'},
     {label:'Расходы после корректировок',help:{id:'finance-expenses.9e8ca89e'} as const,value:money(data.summary?.net_expense??-Number(data.total)),icon:ChartNoAxesCombined,tone:'violet',note:'Списания минус компенсации и сторно'},
     {label:'Требуют разнесения',help:{id:'finance-expenses.ee49a678'} as const,value:data.summary?.unmatched??'—',icon:CircleHelp,tone:data.summary?.unmatched?'amber':'slate',note:'Операции с неизвестной статьёй за период'},
    ]} help={{id:'finance-expenses.block',context:responseHelpContext(data)}}/>
    {data.summary?.unmatched? <div className={s.notice} data-tone="warning"><CircleHelp size={16} aria-hidden="true"/><span>Есть операции с неизвестной статьёй. Проверьте источники и правила; сохранение правила само по себе не меняет уже загруженный реестр. <Button variant="ghost" size="small" onClick={()=>changeTab('rules')}>Открыть правила</Button></span></div>:null}
    {data.articles.length?<div className={s.grid}><FinancialChart title="Расходы по статьям" description="Итог по каждой статье за выбранный период" precision={2} rows={[...data.articles].sort((a,b)=>Math.abs(Number(b.amount))-Math.abs(Number(a.amount))).map(a=>({name:a.label,amount:Number(a.amount),color:Number(a.amount)>0?'var(--ds-success)':'var(--ds-info)'}))} note="Отрицательные суммы — списания, положительные — компенсации и сторно. Внутри статьи движения свёрнуты." help={{id:'finance-expenses.d9a2c4ce',context:responseHelpContext(data)}}/>
     <section className={s.panel} data-ui="panel" data-help-anchor><HelpHeading as="h2" help={{id:'finance-expenses.0241734b'}} data-ui="section-title">Состав расходов</HelpHeading><ul className={s.breakdown}>{data.articles.map(a=><li key={a.key}><span>{a.label}{a.unknown&&<small>Неизвестная статья · требуется правило</small>}</span><b>{money(a.amount)}</b></li>)}</ul><p className={s.muted}>Итог со знаком реестра: {money(data.total)}{data.summary&&` · операций: ${data.summary.operations}`}</p></section></div>
     :<EmptyState title="За период расходов нет" description="Выберите период, в котором уже загружены удержания площадок."/>}
   </>}
   {tab==='sources'&&<section className={s.panel} data-ui="panel"><div className={s.toolbar}><div><HelpHeading as="h2" help={{id:'finance-expenses.bf757825'}} data-ui="section-title">Источники операций</HelpHeading><p className={s.muted}>Последние 50 загрузок за всё время. Период выше применяется к обзору, а не к этому списку.</p></div><SearchInput className={s.search} label="Поиск источника расходов" placeholder="Документ, канал, счёт" value={search} onValueChange={setSearch}/></div>
    <ListCount shown={reports.length} total={data.imports.length}/>
    {reports.length?<DataTable data={reports} columns={importColumns} label="Источники расходов" rowId={r=>r.id}/>:<EmptyState title={search?'Источники не найдены':'Загрузок пока нет'} description={search?'Измените запрос или очистите поиск.':'После загрузки операций здесь появится документ источника и версия загрузки.'} action={search?<Button variant="secondary" onClick={()=>setSearch('')}>Сбросить поиск</Button>:undefined}/>}</section>}
   {tab==='rules'&&<><div className={s.notice}><Info size={16} aria-hidden="true"/><span>Правила переводят названия статей источника в статьи приложения. Здесь можно проверить выбранные данные и сохранить отдельный результат разнесения; финансовый реестр автоматически не перезаписывается.</span></div><Link className="fat-button fat-button-secondary" href="/tools/finance-mapping">Открыть правила разнесения</Link></>}
   <details className={s.panel}><summary>Как работать с расходами</summary><ol><li>Выберите период и проверьте списания, компенсации и итог.</li><li>Общие расходы бизнеса вносите на вкладке «Журнал» — они учитываются отдельно от удержаний площадок.</li><li>В «Источниках» найдите документ и проверьте загрузку; неизвестные статьи разберите в «Правилах разнесения».</li></ol><p className={s.muted}>Эта вкладка использует финансовый реестр. Черновики себестоимости партий и распределения общих счетов сюда автоматически не попадают. Расходы без SKU не распределяются на товары. Это расходы по датам операций, а не календарь денежных платежей.</p></details>
  </>}
 </div></>;
}
