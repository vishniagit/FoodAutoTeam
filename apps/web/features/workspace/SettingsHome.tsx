'use client';
import Link from 'next/link';
import {NextAttempt} from '../../ui/NextAttempt';
import {Database,Activity,Zap,TriangleAlert,Plug,ArrowUpRight,type LucideIcon} from 'lucide-react';
import {MetricTiles,ActionTiles,type Metric} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {timestamp,number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,Skeleton,EmptyState,CollapsiblePanel,DisplayOptions,useDisplayPreferences} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import {HelpSettings} from '../../ui/HelpPreferences';
type State='ok'|'warning'|'stale'|'error'|'off'|'unsupported';
type Stream={provider:string;provider_name:string;kind:string;name:string;state:State;last_success_at:string|null;error:string|null;interval_minutes:number;next_attempt_at?:string|null;waiting?:boolean};
type Overview={streams:Stream[];rules:{code:string;name:string;mode:string;last_run_at:string|null;signals:number|null}[]|null;worker:{status:string;age_seconds:number|null;pending:number;dead:number}|null;owner:{key:string;title:string;note:string;href:string}[]};
const STATE:Record<State,[string,string]>={ok:['Работает','success'],warning:['Повторная загрузка после сбоя','warning'],stale:['Давно не обновлялось','warning'],error:['Ошибка','error'],off:['Выключено','neutral'],unsupported:['Недоступно','neutral']};
const MODE:Record<string,[string,string]>={active:['Создаёт задачи','success'],observe:['Только наблюдает','warning'],disabled:['Выключено','neutral']};
const every=(m:number)=>m>=1440?'раз в сутки':m>=60?`раз в ${Math.round(m/60)} ч`:`раз в ${m} мин`;
const UNSUPPORTED:Record<string,string>={'ozon:reviews':'нужна подписка Ozon Premium Plus','ozon:questions':'нужна подписка Ozon Premium Plus','ozon:ads':'нужен ключ Ozon Performance','ozon:funnel':'есть только у WB'};
const defaults={kpis:true,rules:true,notes:true};
const displayOptions=[{key:'kpis',label:'Показатели системы'},{key:'rules',label:'Список автоматизаций'},{key:'notes',label:'Пояснения к сводке'}];
export function SettingsHome(){const user=useSession(),path=usePathname();
 const display=useDisplayPreferences('foodautoteam:display:settings',defaults);
 const query=useQuery({queryKey:['settings-overview'],queryFn:()=>api<Overview>('/v2/settings/overview'),refetchInterval:60000});
 const tabs=routes.filter(i=>(i.href==='/settings'||i.href.startsWith('/settings/'))&&allowed(i,user.permissions)).map(i=>i.href==='/settings'?{...i,label:'Состояние'}:i);
 const header=<EntityHeader title="Состояние системы" description="Откуда приходят данные, работает ли автоматизация и что ждёт решения" action={<div className="fat-row">{user.permissions.includes('team.write')&&<Link className="fat-button fat-button-secondary" href="/settings/modules">Модули</Link>}<DisplayOptions options={displayOptions} values={display.values} onChange={display.setOption} onReset={display.reset}/></div>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><HelpSettings/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><HelpSettings/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;const problems=d.streams.filter(s=>s.state==='error'||s.state==='stale').length;
 const metrics:Metric[]=[{label:'Загрузки с ошибкой или устарели',help:{id:'workspace-settings-home.5a675151'} as const,value:d.streams.length?problems:'Нет источников',icon:Database,tone:problems?'rose':'mint',note:d.streams.length?`из ${d.streams.filter(s=>s.state!=='unsupported').length} загрузок данных`:'Сначала настройте подключения'}];
 if(d.worker)metrics.push({label:'Обработка данных',help:{id:'workspace-settings-home.1e60897b'} as const,value:({succeeded:'Работает',running:'Работает',stale:'Остановилась',unknown:'Нет данных',failed:'Сбой'} as Record<string,string>)[d.worker.status]??'Сбой',icon:Activity,tone:!['succeeded','running'].includes(d.worker.status)||d.worker.dead?'amber':'blue',note:`Ожидают обработки: ${d.worker.pending}${d.worker.dead?` · не обработано после повторов: ${d.worker.dead}`:''}`});
 if(d.rules)metrics.push({label:'Правила автоматизации',help:{id:'workspace-settings-home.a1cfd894'} as const,value:`${d.rules.filter(r=>r.mode==='active').length} из ${d.rules.length}`,icon:Zap,tone:'violet',note:'Создают задачи'});
 metrics.push({label:'Ждёт решения владельца',help:{id:'workspace-settings-home.d91fd59b'} as const,value:d.owner.length,icon:TriangleAlert,tone:d.owner.length?'amber':'mint',note:d.owner.length?'См. список ниже':'Всё готово'});

 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <HelpSettings/>
 {display.values.kpis&&<MetricTiles label="Показатели системы" items={metrics} help={{id:'workspace-settings-home.block',context:responseHelpContext(d)}}/>}
 {d.owner.length>0&&<><HelpHeading as="h2" help={{id:'workspace-settings-home.652693c4'}} className="fat-section-title">Что нужно от владельца</HelpHeading><ActionTiles label="Решения владельца" items={d.owner.map(o=>({href:o.href,label:o.title,note:o.note,icon:TriangleAlert as LucideIcon,tone:'amber' as const}))}/></>}
 <CollapsiblePanel help={{id:'workspace-settings-home.block'}} title="Загрузка данных с площадок" count={d.streams.length} storageKey="foodautoteam:panel:settings-streams" className="fat-flush" action={<Link className="fat-button fat-button-secondary" href="/settings/integrations">Подключения →</Link>}>
  {d.streams.length?<div className={styles.statusGrid}>{[...d.streams].sort((a,b)=>Number(['error','stale'].includes(b.state))-Number(['error','stale'].includes(a.state))).map(s=><article data-ui="record-card" className={styles.card} data-tone={s.state==='error'?'rose':s.state==='stale'||s.state==='warning'||s.waiting?'amber':s.state==='ok'?'mint':'slate'} key={s.provider+s.kind}><div className={styles.cardHead}><span className={styles.icon}><Plug size={20} aria-hidden="true"/></span><Badge tone={s.provider}>{s.provider_name}</Badge></div><h3>{s.name}</h3><div><Badge tone={s.waiting?'warning':STATE[s.state][1]}>{s.waiting?'Ожидает следующей попытки':STATE[s.state][0]}</Badge></div>{s.error&&<p>{s.error}</p>}{s.waiting&&s.next_attempt_at&&<p>Следующая попытка: <NextAttempt value={s.next_attempt_at}/></p>}{s.state==='unsupported'&&<p>{UNSUPPORTED[s.provider+':'+s.kind]??'метод площадки не подключён'}</p>}<dl className={styles.cardNumbers}><div><dt>Обновлено<ContextHelp help={{id:'workspace-settings-home.484f3ba9'}}/></dt><dd>{s.last_success_at?timestamp(s.last_success_at):'ни разу'}</dd></div><div><dt>Как часто<ContextHelp help={{id:'workspace-settings-home.db500150'}}/></dt><dd>{s.state==='unsupported'?'—':every(s.interval_minutes)}</dd></div></dl><div className={styles.cardFooter}><Link className="fat-button fat-button-secondary" href="/settings/integrations">Подключения <ArrowUpRight size={15} aria-hidden="true"/></Link></div></article>)}</div>:<div className="fat-panel-content"><EmptyState title="Подключения ещё не настроены" description="Добавьте кабинет WB или Ozon и загрузите первые данные. Здесь появятся состояние загрузок и время обновления." href="/settings/integrations" label="Настроить подключения"/></div>}</CollapsiblePanel>
 {display.values.rules&&d.rules&&<CollapsiblePanel help={{id:'workspace-settings-home.block'}} title="Автоматизация" count={d.rules.length} storageKey="foodautoteam:panel:settings-rules" className="fat-flush" action={<Link className="fat-button fat-button-secondary" href="/settings/automation">Настроить →</Link>}>
  <div className={styles.statusGrid}>{d.rules.map(r=><article data-ui="record-card" className={styles.card} data-tone={r.mode==='active'?'violet':r.mode==='observe'?'amber':'slate'} key={r.code}><div className={styles.cardHead}><span className={styles.icon}><Zap size={20} aria-hidden="true"/></span><Badge>{r.code}</Badge></div><h3>{r.name}</h3><div><Badge tone={(MODE[r.mode]??['',''])[1]}>{(MODE[r.mode]??[r.mode])[0]}</Badge></div><dl className={styles.cardNumbers}><div><dt>Последний запуск<ContextHelp help={{id:'workspace-settings-home.5e8630a3'}}/></dt><dd>{r.last_run_at?timestamp(r.last_run_at):'не запускалось'}</dd></div><div><dt>Сигналов<ContextHelp help={{id:'workspace-settings-home.21da57f4'}}/></dt><dd>{number(r.signals)}</dd></div></dl>{user.permissions.includes('automation.write')&&<div className={styles.cardFooter}><Link className="fat-button fat-button-secondary" href="/settings/automation">Настроить правило <ArrowUpRight size={15} aria-hidden="true"/></Link></div>}</article>)}</div></CollapsiblePanel>}
 {display.values.notes&&<p className="fat-muted fat-footnote">Сводка обновляется раз в минуту. Загрузка считается устаревшей, если пропущено три плановых обновления подряд. Технические подробности фоновой обработки — <Link className="fat-link" href="/settings/system">Система</Link>.</p>}
 </div>;}
