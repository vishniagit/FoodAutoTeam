'use client';
import Link from 'next/link';
import {ListCount} from '../../ui/ListToolbar';
import {MobileListMore,useMobileRows} from '../../ui/MobileList';
import {useState,type CSSProperties} from 'react';
import {Wallet,CalendarDays,LayoutGrid,Table2,ArrowUpRight,CircleHelp} from 'lucide-react';
import {MetricTiles,type Metric} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {FinancialChart} from './FinancialChart';
type Period={provider:string;name:string;since:string;until:string;amount:string;operations:number;closed:boolean;complete:boolean;without:string[]};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function Payouts(){const user=useSession(),path=usePathname();const [layout,setLayout]=useState<'tiles'|'table'>('tiles'),[providerFilter,setProviderFilter]=useState('all');
 const query=useQuery({queryKey:['finance-payouts'],queryFn:()=>api<{items:Period[];since:string}>('/v2/finance/payouts')});
 const tabs=routes.filter(i=>(i.href==='/finance'||i.href.startsWith('/finance/'))&&allowed(i,user.permissions)).map(i=>i.href==='/finance'?{...i,label:'Прибыль'}:i);
 const items=query.data?.items??[];
 const filtered=items.filter(p=>providerFilter==='all'||p.provider===providerFilter);
 const mobileRows=useMobileRows(filtered,providerFilter);
 const header=<EntityHeader title="Выплаты площадок" description="Сколько площадки должны перечислить за каждый расчётный период"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const open=items.filter(p=>!p.closed);const providers=[...new Set(items.map(p=>p.provider))].sort().reverse();
 const metrics:Metric[]=[{label:'Текущие периоды, начислено',value:money(open.reduce((sum,p)=>sum+Number(p.amount),0)),icon:Wallet,featured:true,note:open.map(p=>`${p.name} ${short(p.since)}–${short(p.until)}`).join(' · ')||'Нет открытых периодов'}];
 for(const provider of providers){const periods=items.filter(p=>p.provider===provider&&p.closed).sort((a,b)=>b.since.localeCompare(a.since)).slice(0,4);metrics.push({label:`${items.find(p=>p.provider===provider)?.name??provider}: последние ${periods.length} закрытых периода`,value:money(periods.reduce((sum,p)=>sum+Number(p.amount),0)),icon:CalendarDays,tone:provider==='wb'?'violet':'blue',note:provider==='wb'?'Без логистики и хранения WB':'По начислениям Ozon'});}
 const chart=[...filtered].sort((a,b)=>b.since.localeCompare(a.since)).slice(0,12).reverse();
 const incomplete=items.filter(p=>!p.complete||p.without.length>0).length;
 metrics.push({label:'Периоды с неполными данными',value:number(incomplete),icon:CircleHelp,tone:incomplete?'amber':'mint',note:incomplete?'Есть незагруженные дни или статьи удержаний':'Все представленные периоды загружены'});

 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <MetricTiles label="Сводка выплат" items={metrics}/>
 <div className={styles.toolbar}><h2>Начисления по периодам</h2><div className="fat-segmented" role="group" aria-label="Площадка выплат">{[['all','Все'],...providers.map(p=>[p,items.find(i=>i.provider===p)?.name??p])].map(([key,label])=><button className="fat-control" key={key} aria-pressed={providerFilter===key} onClick={()=>setProviderFilter(key)}>{label}</button>)}</div></div>
 <FinancialChart title="Сколько начислено к выплате" description="Последние 12 расчётных периодов по выбранной площадке · от ранних к поздним" rows={chart.map(p=>({name:`${p.name} · ${short(p.since)}–${short(p.until)}`,amount:Number(p.amount),color:Number(p.amount)<0?'#bd5267':p.provider==='wb'?'#a23bd6':'#1f6bff'}))} empty="Нет начислений по выбранной площадке." note="Длительность периодов WB и Ozon отличается; открытый период ещё продолжается. Суммы начислений не подтверждают фактическое поступление денег. Неполные данные отмечены в карточках ниже."/>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>По расчётным периодам</h2><Link className="fat-button fat-button-secondary" href="/finance/payouts/register">Сверить с поступлениями →</Link></div>
  <div className={styles.toolbar} style={{padding:'0 20px'}}><span className={styles.meta}>Начисления по периодам площадок</span><div className={styles.view} role="group" aria-label="Вид выплат"><button className="fat-control" type="button" aria-pressed={layout==='tiles'} onClick={()=>setLayout('tiles')}><LayoutGrid size={16} aria-hidden="true"/>Карточки</button><button className="fat-control" type="button" aria-pressed={layout==='table'} onClick={()=>setLayout('table')}><Table2 size={16} aria-hidden="true"/>Таблица</button></div></div>
  <ListCount shown={mobileRows.shown} total={items.length}/>
  {filtered.length?(layout==='table'?<div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Выплаты по периодам"><table className="fat-table fat-sales"><thead><tr><th>Период</th><th>Площадка</th><th className="fat-num">К выплате</th><th className="fat-num">Операций</th><th>Статус</th></tr></thead>
  <tbody>{mobileRows.rows.map(p=><tr key={p.provider+p.since}><td>{short(p.since)} — {short(p.until)}</td><td data-label="Площадка"><Badge tone={p.provider}>{p.name}</Badge></td><td className="fat-num" data-label="К выплате"><strong>{money(p.amount)}</strong>{p.without.length>0&&<small>без: {p.without.join(', ')}</small>}</td><td className="fat-num" data-label="Операций">{number(p.operations)}</td><td data-label="Статус">{p.closed?<Badge tone="success">Период закрыт</Badge>:<Badge tone="warning">Идёт</Badge>}{!p.complete&&<small>загружен не полностью</small>}</td></tr>)}</tbody></table></div>:<div className={`${styles.statusGrid} ${styles.compactGrid}`}>{mobileRows.rows.map((p,index)=><article data-ui="record-card" className={`${styles.card} ${styles.numericCard}`} key={p.provider+p.since} data-tone={!p.complete?'amber':p.provider==='wb'?'violet':'blue'} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}><div className={styles.cardHead}><span className={styles.icon}><CalendarDays size={22} aria-hidden="true"/></span><Badge tone={p.provider}>{p.name}</Badge></div><h3>{short(p.since)} — {short(p.until)}</h3><div className={styles.meta}><Badge tone={p.closed?'success':'warning'}>{p.closed?'Период закрыт':'Идёт'}</Badge>{!p.complete&&<Badge tone="warning">Загружен не полностью</Badge>}</div><dl className={styles.cardNumbers}><div><dt>К выплате</dt><dd>{money(p.amount)}</dd></div><div><dt>Операций</dt><dd>{number(p.operations)}</dd></div></dl>{p.without.length>0&&<p>Без: {p.without.join(', ')}</p>}<div className={styles.cardFooter}><Link className="fat-button fat-button-secondary" href="/finance/payouts/register">Сверить поступления <ArrowUpRight size={16} aria-hidden="true"/></Link></div></article>)}</div>)
  :<EmptyState title="Начислений нет" description="Загрузите финансовые операции Ozon и продажи WB." href="/settings/integrations" label="Подключения"/>}
 <MobileListMore remaining={mobileRows.remaining} onMore={mobileRows.more}/>
 </section>
 <p className="fat-muted fat-footnote">Ozon рассчитывается дважды в месяц (1–15 и 16–конец месяца), сумма — начисления за период. WB — еженедельно (пн–вс): «Итого к оплате» по финансовому отчёту WB — к перечислению за продажи и возвраты минус логистика, хранение, приёмка, штрафы и удержания. Пока отчёт за неделю не загружен, сумма считается по продажам без этих удержаний — такие недели помечены. Фактические поступления регистрируются и сверяются на странице <Link className="fat-link" href="/finance/payouts/register">сверки</Link>.</p>
 </div>;}
