'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
type Period={provider:string;name:string;since:string;until:string;amount:string;operations:number;closed:boolean;complete:boolean;without:string[]};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function Payouts(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['finance-payouts'],queryFn:()=>api<{items:Period[];since:string}>('/v2/finance/payouts')});
 const tabs=routes.filter(i=>(i.href==='/finance'||i.href.startsWith('/finance/'))&&allowed(i,user.permissions)).map(i=>i.href==='/finance'?{...i,label:'Прибыль'}:i);
 const header=<EntityHeader title="Выплаты площадок" description="Сколько площадки должны перечислить за каждый расчётный период"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const items=query.data.items;const open=items.filter(p=>!p.closed);const providers=[...new Set(items.map(p=>p.provider))].sort().reverse();
 return <>{header}<Tabs active={path} items={tabs}/>
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-main"><span>Текущие периоды, начислено</span><strong>{money(open.reduce((s,p)=>s+Number(p.amount),0))}</strong><small>{open.map(p=>`${p.name} ${short(p.since)}–${short(p.until)}`).join(' · ')||'нет открытых периодов'}</small></article>
  {providers.map(prov=>{const list=items.filter(p=>p.provider===prov&&p.closed).slice(0,4);return <article className="fat-kpi" key={prov}><span>{list[0]?.name}: последние {list.length} закрытых периода</span><strong>{money(list.reduce((s,p)=>s+Number(p.amount),0))}</strong><small>{prov==='wb'?'без логистики и хранения WB':'по начислениям Ozon'}</small></article>;})}
 </div>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>По расчётным периодам</h2><Link href="/finance/payouts/register">Сверить с поступлениями →</Link></div>
  {items.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales"><thead><tr><th>Период</th><th>Площадка</th><th className="fat-num">К выплате</th><th className="fat-num">Операций</th><th>Статус</th></tr></thead>
  <tbody>{items.map(p=><tr key={p.provider+p.since}><td>{short(p.since)} — {short(p.until)}</td><td data-label="Площадка"><Badge tone={p.provider}>{p.name}</Badge></td><td className="fat-num" data-label="К выплате"><strong>{money(p.amount)}</strong>{p.without.length>0&&<small>без: {p.without.join(', ')}</small>}</td><td className="fat-num" data-label="Операций">{number(p.operations)}</td><td data-label="Статус">{p.closed?<Badge tone="success">Период закрыт</Badge>:<Badge tone="warning">Идёт</Badge>}{!p.complete&&<small>загружен не полностью</small>}</td></tr>)}</tbody></table></div>
  :<EmptyState title="Начислений нет" description="Загрузите финансовые операции Ozon и продажи WB." href="/settings/integrations" label="Подключения"/>}
 </section>
 <p className="fat-muted fat-footnote">Ozon рассчитывается дважды в месяц (1–15 и 16–конец месяца), сумма — начисления за период. WB — еженедельно (пн–вс), сумма «к перечислению» по продажам и возвратам; логистика, хранение и штрафы WB появятся после выдачи прав «Финансы». Фактические поступления регистрируются и сверяются на странице <Link href="/finance/payouts/register">сверки</Link>.</p>
 </>;}
