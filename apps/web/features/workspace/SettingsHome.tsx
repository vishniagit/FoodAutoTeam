'use client';
import Link from 'next/link';
import {NextAttempt} from '../../ui/NextAttempt';
import {Database,Activity,Zap,TriangleAlert,type LucideIcon} from 'lucide-react';
import {MetricTiles,ActionTiles,type Metric} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import own from './SettingsPages.module.css';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {timestamp,number} from '../../lib/format';
import {EntityHeader,Tabs,ErrorState,Skeleton,EmptyState,CollapsiblePanel,DisplayOptions,useDisplayPreferences} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
type State='ok'|'warning'|'stale'|'error'|'off'|'unsupported';
type Stream={provider:string;provider_name:string;kind:string;name:string;state:State;last_success_at:string|null;error:string|null;interval_minutes:number;next_attempt_at?:string|null;waiting?:boolean};
type Rule={code:string;name:string;mode:string;last_run_at:string|null;signals:number|null};
type Overview={streams:Stream[];rules:Rule[]|null;worker:{status:string;age_seconds:number|null;pending:number;dead:number}|null;owner:{key:string;title:string;note:string;href:string}[]};
const STATE:Record<State,[string,string]>={ok:['Работает','success'],warning:['Повторная загрузка после сбоя','warning'],stale:['Давно не обновлялось','warning'],error:['Ошибка','error'],off:['Выключено','neutral'],unsupported:['Недоступно','neutral']};
const MODE:Record<string,[string,string]>={active:['Создаёт задачи','success'],observe:['Только наблюдает','warning'],disabled:['Выключено','neutral']};
const every=(m:number)=>m>=1440?'раз в сутки':m>=60?`раз в ${Math.round(m/60)} ч`:`раз в ${m} мин`;
const UNSUPPORTED:Record<string,string>={'ozon:reviews':'нужна подписка Ozon Premium Plus','ozon:questions':'нужна подписка Ozon Premium Plus','ozon:ads':'нужен ключ Ozon Performance','ozon:funnel':'есть только у WB'};
const defaults={kpis:true,rules:true,notes:true};
const displayOptions=[{key:'kpis',label:'Показатели системы'},{key:'rules',label:'Список автоматизаций'},{key:'notes',label:'Пояснения к сводке'}];
const dash=<span className={own.muted}>—</span>;
const streamLabel=(s:Stream)=>s.waiting?'Ожидает следующей попытки':STATE[s.state][0];
const streamColumns:ColumnDef<Stream>[]=[
 {id:'provider',header:'Площадка',accessorKey:'provider_name'},
 {id:'name',header:'Данные',accessorKey:'name',cell:({row:{original:s}})=><strong>{s.name}</strong>},
 {id:'state',header:'Состояние',accessorFn:streamLabel,cell:({row:{original:s}})=><><span className={own.state} data-tone={s.waiting?'warning':STATE[s.state][1]}><i aria-hidden="true"/>{streamLabel(s)}</span>{s.error&&<small className={own.note}>{s.error}</small>}{s.waiting&&s.next_attempt_at&&<small className={own.note}>Следующая попытка: <NextAttempt value={s.next_attempt_at}/></small>}{s.state==='unsupported'&&<small className={own.note}>{UNSUPPORTED[s.provider+':'+s.kind]??'метод площадки не подключён'}</small>}</>},
 {id:'updated',header:'Обновлено',accessorFn:s=>s.last_success_at??'',meta:{help:{id:'workspace-settings-home.484f3ba9'}},cell:({row:{original:s}})=>s.last_success_at?timestamp(s.last_success_at):<span className={own.muted}>ни разу</span>},
 {id:'every',header:'Как часто',accessorKey:'interval_minutes',meta:{help:{id:'workspace-settings-home.db500150'}},cell:({row:{original:s}})=>s.state==='unsupported'?dash:every(s.interval_minutes)},
];
const ruleColumns:ColumnDef<Rule>[]=[
 {id:'code',header:'Код',accessorKey:'code',cell:({row:{original:r}})=><span className={own.muted}>{r.code}</span>},
 {id:'name',header:'Правило',accessorKey:'name',cell:({row:{original:r}})=><strong>{r.name}</strong>},
 {id:'mode',header:'Режим',accessorFn:r=>(MODE[r.mode]??[r.mode])[0],cell:({row:{original:r}})=><span className={own.state} data-tone={(MODE[r.mode]??['',''])[1]}><i aria-hidden="true"/>{(MODE[r.mode]??[r.mode])[0]}</span>},
 {id:'last',header:'Последний запуск',accessorFn:r=>r.last_run_at??'',meta:{help:{id:'workspace-settings-home.5e8630a3'}},cell:({row:{original:r}})=>r.last_run_at?timestamp(r.last_run_at):<span className={own.muted}>не запускалось</span>},
 {id:'signals',header:'Сигналов',accessorFn:r=>r.signals??-1,meta:{numeric:true,help:{id:'workspace-settings-home.21da57f4'}},cell:({row:{original:r}})=>r.signals===null?dash:number(r.signals)},
];
export function SettingsHome(){const user=useSession(),path=usePathname();
 const display=useDisplayPreferences('foodautoteam:display:settings',defaults);
 const query=useQuery({queryKey:['settings-overview'],queryFn:()=>api<Overview>('/v2/settings/overview'),refetchInterval:60000});
 const tabs=routes.filter(i=>(i.href==='/settings'||i.href.startsWith('/settings/'))&&allowed(i,user.permissions)).map(i=>i.href==='/settings'?{...i,label:'Состояние'}:i);
 const header=<EntityHeader title="Состояние системы" description="Откуда приходят данные, работает ли автоматизация и что ждёт решения" action={<DisplayOptions options={displayOptions} values={display.values} onChange={display.setOption} onReset={display.reset}/>} menu={user.permissions.includes('team.write')?<Link className="fat-link" href="/settings/modules">Модули</Link>:undefined}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;const problems=d.streams.filter(s=>s.state==='error'||s.state==='stale').length;
 const metrics:Metric[]=[{label:'Загрузки с ошибкой или устарели',help:{id:'workspace-settings-home.5a675151'} as const,value:d.streams.length?problems:'Нет источников',icon:Database,tone:problems?'rose':'mint',note:d.streams.length?`из ${d.streams.filter(s=>s.state!=='unsupported').length} загрузок данных`:'Сначала настройте подключения'}];
 if(d.worker)metrics.push({label:'Обработка данных',help:{id:'workspace-settings-home.1e60897b'} as const,value:({succeeded:'Работает',running:'Работает',stale:'Остановилась',unknown:'Нет данных',failed:'Сбой'} as Record<string,string>)[d.worker.status]??'Сбой',icon:Activity,tone:!['succeeded','running'].includes(d.worker.status)||d.worker.dead?'amber':'blue',note:`Ожидают обработки: ${d.worker.pending}${d.worker.dead?` · не обработано после повторов: ${d.worker.dead}`:''}`});
 if(d.rules)metrics.push({label:'Правила автоматизации',help:{id:'workspace-settings-home.a1cfd894'} as const,value:`${d.rules.filter(r=>r.mode==='active').length} из ${d.rules.length}`,icon:Zap,tone:'violet',note:'Создают задачи'});
 metrics.push({label:'Ждёт решения владельца',help:{id:'workspace-settings-home.d91fd59b'} as const,value:d.owner.length,icon:TriangleAlert,tone:d.owner.length?'amber':'mint',note:d.owner.length?'См. список ниже':'Всё готово'});
 const streams=[...d.streams].sort((a,b)=>Number(['error','stale'].includes(b.state))-Number(['error','stale'].includes(a.state)));
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 {display.values.kpis&&<MetricTiles label="Показатели системы" items={metrics} help={{id:'workspace-settings-home.block',context:responseHelpContext(d)}}/>}
 {d.owner.length>0&&<><HelpHeading as="h2" help={{id:'workspace-settings-home.652693c4'}} className="fat-section-title">Что нужно от владельца</HelpHeading><ActionTiles label="Решения владельца" items={d.owner.map(o=>({href:o.href,label:o.title,note:o.note,icon:TriangleAlert as LucideIcon,tone:'amber' as const}))}/></>}
 <CollapsiblePanel help={{id:'workspace-settings-home.block'}} title="Загрузка данных с площадок" count={d.streams.length} storageKey="foodautoteam:panel:settings-streams" className="fat-flush" action={<Link className="fat-button fat-button-secondary" href="/settings/integrations">Подключения →</Link>}>
  {d.streams.length?<DataTable data={streams} columns={streamColumns} label="Загрузка данных с площадок" rowId={s=>s.provider+s.kind} mobileCards fullHeight stickyHeader={false} frameClassName={"fat-borderless "+own.cards}/>:<div className="fat-panel-content"><EmptyState title="Подключения ещё не настроены" description="Добавьте кабинет WB или Ozon и загрузите первые данные. Здесь появятся состояние загрузок и время обновления." href="/settings/integrations" label="Настроить подключения"/></div>}</CollapsiblePanel>
 {display.values.rules&&d.rules&&<CollapsiblePanel help={{id:'workspace-settings-home.block'}} title="Автоматизация" count={d.rules.length} storageKey="foodautoteam:panel:settings-rules" className="fat-flush" action={<Link className="fat-button fat-button-secondary" href="/settings/automation">Настроить →</Link>}>
  <DataTable data={d.rules} columns={ruleColumns} label="Правила автоматизации" rowId={r=>r.code} mobileCards fullHeight stickyHeader={false} frameClassName={"fat-borderless "+own.cards+" "+own.rules}/></CollapsiblePanel>}
 {display.values.notes&&<p className="fat-muted fat-footnote">Сводка обновляется раз в минуту. Загрузка считается устаревшей, если пропущено три плановых обновления подряд. Технические подробности фоновой обработки — <Link className="fat-link" href="/settings/system">Система</Link>.</p>}
 </div>;}
