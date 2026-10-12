'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
type State='ok'|'warning'|'stale'|'error'|'off'|'unsupported';
type Stream={provider:string;provider_name:string;kind:string;name:string;state:State;last_success_at:string|null;error:string|null;interval_minutes:number};
type Overview={streams:Stream[];rules:{code:string;name:string;mode:string;last_run_at:string|null;signals:number|null}[]|null;worker:{status:string;age_seconds:number|null;pending:number;dead:number}|null;owner:{key:string;title:string;note:string;href:string}[]};
const STATE:Record<State,[string,string]>={ok:['Работает','success'],warning:['Был сбой, повторит','warning'],stale:['Давно не обновлялось','warning'],error:['Ошибка','error'],off:['Выключено','neutral'],unsupported:['Недоступно','neutral']};
const MODE:Record<string,[string,string]>={active:['Создаёт задачи','success'],observe:['Только наблюдает','warning'],disabled:['Выключено','neutral']};
const every=(m:number)=>m>=1440?'раз в сутки':m>=60?`раз в ${Math.round(m/60)} ч`:`раз в ${m} мин`;
export function SettingsHome(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['settings-overview'],queryFn:()=>api<Overview>('/v2/settings/overview'),refetchInterval:60000});
 const tabs=routes.filter(i=>(i.href==='/settings'||i.href.startsWith('/settings/'))&&allowed(i,user.permissions)).map(i=>i.href==='/settings'?{...i,label:'Состояние'}:i);
 const header=<EntityHeader title="Состояние системы" description="Откуда приходят данные, работает ли автоматизация и что ждёт решения"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;const problems=d.streams.filter(s=>s.state==='error'||s.state==='stale').length;
 return <>{header}<Tabs active={path} items={tabs}/>
 <div className="fat-kpis">
  <article className={'fat-kpi'+(problems?' fat-kpi-alert':'')}><span>Загрузки с ошибкой или устарели</span><strong>{problems}</strong><small>из {d.streams.filter(s=>s.state!=='unsupported').length} загрузок данных</small></article>
  {d.worker&&<article className={'fat-kpi'+(!['succeeded','running'].includes(d.worker.status)||d.worker.dead?' fat-kpi-alert':'')}><span>Фоновая обработка</span><strong>{({succeeded:'Работает',running:'Работает',stale:'Остановилась',unknown:'Нет данных',failed:'Сбой'} as Record<string,string>)[d.worker.status]??'Сбой'}</strong><small>в очереди {d.worker.pending}{d.worker.dead?` · не обработано после повторов: ${d.worker.dead}`:''}</small></article>}
  {d.rules&&<article className="fat-kpi"><span>Правила автоматизации</span><strong>{d.rules.filter(r=>r.mode==='active').length} из {d.rules.length}</strong><small>создают задачи</small></article>}
  <article className={'fat-kpi'+(d.owner.length?' fat-kpi-alert':'')}><span>Ждёт решения владельца</span><strong>{d.owner.length}</strong><small>{d.owner.length?'см. список ниже':'всё готово'}</small></article>
 </div>
 {d.owner.length>0&&<section className="fat-panel"><h2>Что нужно от владельца</h2><ul className="fat-checklist">{d.owner.map(o=><li key={o.key}><Link href={o.href}>{o.title} →</Link><small>{o.note}</small></li>)}</ul></section>}
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Загрузка данных с площадок</h2><Link href="/settings/integrations">Подключения →</Link></div>
  <div className="fat-table-wrap fat-borderless"><table className="fat-table"><thead><tr><th>Площадка</th><th>Данные</th><th>Состояние</th><th>Обновлено</th><th>Как часто</th></tr></thead>
  <tbody>{d.streams.map(s=><tr key={s.provider+s.kind}><td data-label="Площадка"><Badge tone={s.provider}>{s.provider_name}</Badge></td><td data-label="Данные">{s.name}</td><td data-label="Состояние"><Badge tone={STATE[s.state][1]}>{STATE[s.state][0]}</Badge>{s.error&&<small>{s.error}</small>}{s.state==='unsupported'&&<small>{s.provider==='ozon'&&s.kind==='reviews'?'нужна подписка Ozon Premium Plus':'метод площадки не подключён'}</small>}</td><td data-label="Обновлено">{s.last_success_at?timestamp(s.last_success_at):<span className="fat-muted">ни разу</span>}</td><td data-label="Как часто">{s.state==='unsupported'?'—':every(s.interval_minutes)}</td></tr>)}</tbody></table></div></section>
 {d.rules&&<section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Автоматизация</h2><Link href="/settings/automation">Настроить →</Link></div>
  <div className="fat-table-wrap fat-borderless"><table className="fat-table"><thead><tr><th>Правило</th><th>Режим</th><th>Последний запуск</th><th className="fat-num">Сигналов</th></tr></thead>
  <tbody>{d.rules.map(r=><tr key={r.code}><td data-label="Правило">{r.code} · {r.name}</td><td data-label="Режим"><Badge tone={(MODE[r.mode]??['',''])[1]}>{(MODE[r.mode]??[r.mode])[0]}</Badge></td><td data-label="Последний запуск">{r.last_run_at?timestamp(r.last_run_at):<span className="fat-muted">не запускалось</span>}</td><td className="fat-num" data-label="Сигналов">{r.signals??'—'}</td></tr>)}</tbody></table></div></section>}
 <p className="fat-muted fat-footnote">Сводка обновляется раз в минуту. Загрузка считается устаревшей, если пропущено три плановых обновления подряд. Технические подробности фоновой обработки — <Link href="/settings/system">Система</Link>.</p>
 </>;}
