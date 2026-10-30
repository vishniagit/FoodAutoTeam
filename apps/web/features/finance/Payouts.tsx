'use client';
import Link from 'next/link';
import {ListCount} from '../../ui/ListToolbar';
import {MobileListMore,useMobileRows} from '../../ui/MobileList';
import {Wallet,CalendarDays,CircleHelp} from 'lucide-react';
import {MetricTiles,type Metric} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {usePathname,useSearchParams} from 'next/navigation';
import {marketplaceProvider} from '../../lib/marketplaceContext';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {FinancialChart} from './FinancialChart';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Period={provider:string;name:string;since:string;until:string;amount:string;operations:number;closed:boolean;complete:boolean;without:string[]};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** Table columns; the period sorts by its start date. */
const payoutColumns:ColumnDef<Period>[]=[
 {id:'period',header:'Период',accessorKey:'since',meta:{help:{id:'finance-payouts.b2822e2b'}},cell:({row:{original:p}})=><>{short(p.since)} — {short(p.until)}</>},
 {id:'provider',header:'Площадка',accessorKey:'name',meta:{help:{id:'finance-payouts.bf4f87eb'}},cell:({row:{original:p}})=><Badge tone={p.provider}>{p.name}</Badge>},
 {id:'amount',header:'К выплате',accessorFn:p=>Number(p.amount),meta:{numeric:true,help:{id:'finance-payouts.ba594dc9'}},cell:({row:{original:p}})=><><strong>{money(p.amount)}</strong>{p.without.length>0&&<small>без: {p.without.join(', ')}</small>}</>},
 {id:'operations',header:'Операций',accessorKey:'operations',meta:{numeric:true,help:{id:'finance-payouts.9cf0de93'}},cell:({row:{original:p}})=>number(p.operations)},
 {id:'status',header:'Статус',accessorFn:p=>p.closed?1:0,meta:{help:{id:'finance-payouts.f7f293b5'}},cell:({row:{original:p}})=><>{p.closed?'Закрыт':'Идёт'}{!p.complete&&<small>загружен не полностью</small>}</>},
];
/** Payout periods; the platform comes from the marketplace filter in the page header. */
export function Payouts(){const user=useSession(),path=usePathname(),providerFilter=marketplaceProvider(useSearchParams());
 const query=useQuery({queryKey:['finance-payouts'],queryFn:()=>api<{items:Period[];since:string}>('/v2/finance/payouts')});
 const tabs=routes.filter(i=>(i.href==='/finance'||i.href.startsWith('/finance/'))&&allowed(i,user.permissions)).map(i=>i.href==='/finance'?{...i,label:'Прибыль'}:i);
 const items=query.data?.items??[];
 const filtered=items.filter(p=>providerFilter==='all'||p.provider===providerFilter);
 const mobileRows=useMobileRows(filtered,providerFilter);
 const header=<EntityHeader title="Выплаты площадок" description="Сколько площадки должны перечислить за каждый расчётный период"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const open=items.filter(p=>!p.closed);const providers=[...new Set(items.map(p=>p.provider))].sort().reverse();
 const metrics:Metric[]=[{label:'Начислено в текущих периодах',help:{id:'finance-payouts.f0b750b3'} as const,value:money(open.reduce((sum,p)=>sum+Number(p.amount),0)),icon:Wallet,featured:true,note:open.map(p=>`${p.name} ${short(p.since)}–${short(p.until)}`).join(' · ')||'Нет открытых периодов'}];
 for(const provider of providers){const periods=items.filter(p=>p.provider===provider&&p.closed).sort((a,b)=>b.since.localeCompare(a.since)).slice(0,4);metrics.push({label:`${items.find(p=>p.provider===provider)?.name??provider} · ${periods.length} закрытых`,value:money(periods.reduce((sum,p)=>sum+Number(p.amount),0)),icon:CalendarDays,tone:provider==='wb'?'violet':'blue',note:provider==='wb'?'Без логистики и хранения WB':'По начислениям Ozon'});}
 const chart=[...filtered].sort((a,b)=>b.since.localeCompare(a.since)).slice(0,12).reverse();
 const incomplete=items.filter(p=>!p.complete||p.without.length>0).length;
 metrics.push({label:'Неполные периоды',help:{id:'finance-payouts.f48fea83',context:{value:incomplete,unit:'number'}} as const,value:number(incomplete),icon:CircleHelp,tone:incomplete?'amber':'mint',note:incomplete?'Не все дни или удержания загружены':'Все периоды загружены'});

 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <MetricTiles label="Сводка выплат" items={metrics} help={{id:'finance-payouts.block'}}/>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'finance-payouts.c2973998'}}>По расчётным периодам</HelpHeading><Link className="fat-link" href="/finance/payouts/register">Сверить с поступлениями →</Link></div>
  <ListCount shown={mobileRows.shown} total={items.length}/>
  {filtered.length?<DataTable data={mobileRows.rows} columns={payoutColumns} label="Выплаты по периодам" stickyColumn="period" cards="sales"/>
  :<EmptyState title="Начислений нет" description="Загрузите финансовые операции Ozon и продажи WB." href="/settings/integrations" label="Подключения"/>}
 <MobileListMore remaining={mobileRows.remaining} onMore={mobileRows.more}/>
 </section>
 <FinancialChart title="Начислено по периодам" description="Последние 12 периодов · от ранних к поздним" rows={chart.map(p=>({name:`${p.name} · ${short(p.since)}–${short(p.until)}`,amount:Number(p.amount),color:Number(p.amount)<0?'var(--chart-5)':p.provider==='wb'?'var(--chart-1)':'var(--chart-4)'}))} empty="Нет начислений по выбранной площадке." help={{id:'finance-payouts.a61927de'}}/>
 <details className="fat-muted fat-footnote"><summary>Как считаются выплаты</summary><p>Ozon рассчитывается дважды в месяц (1–15 и 16–конец месяца), сумма — начисления за период. WB — еженедельно (пн–вс): «Итого к оплате» по финансовому отчёту WB — к перечислению за продажи и возвраты минус логистика, хранение, приёмка, штрафы и удержания. Пока отчёт за неделю не загружен, сумма считается по продажам без этих удержаний — такие недели помечены. Длительность периодов WB и Ozon отличается; открытый период ещё продолжается. Суммы начислений не подтверждают фактическое поступление денег — его регистрируют и сверяют на странице <Link className="fat-link" href="/finance/payouts/register">сверки</Link>.</p></details>
 </div>;}
