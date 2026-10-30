'use client';
import Link from 'next/link';
import {NextAttempt} from '../../ui/NextAttempt';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import styles from '../../ui/OverviewTiles.module.css';
import own from './SettingsPages.module.css';
import {api} from '../../lib/api';
import {timestamp} from '../../lib/format';
import {EntityHeader,ErrorState,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {HelpHeading,ContextHelp} from '../../ui/ContextHelp';
import {marketplaceName} from '../../lib/marketplaces';
import {useModuleVisibility} from '../../ui/ModuleVisibilityContext';
import {AiSettings} from './AiSettings';
type Stream={id:string;provider:string;account?:string;kind:string;status:string;enabled:boolean;last_success_at:string|null;next_attempt_at?:string|null;next_step?:string|null;status_detail?:string|null;owner_role?:string;action_href?:string};
const names:Record<string,string>={orders:'Заказы',catalog:'Ассортимент',sales:'Продажи',stocks:'Остатки',finance:'Финансы',reviews:'Отзывы',prices:'Цены',questions:'Вопросы',ads:'Реклама',funnel:'Воронка продаж',promos:'Акции'};
export function streamState(stream:Stream){return !stream.enabled?{tone:'neutral' as const,label:'Выключен'}:stream.status==='waiting'?{tone:'warning' as const,label:'Ожидает следующей попытки'}:stream.status==='denied'?{tone:'error' as const,label:'Нет доступа'}:stream.status==='error'?{tone:'error' as const,label:'Нужна проверка'}:stream.status==='ready'&&stream.last_success_at?{tone:'success' as const,label:'Есть успешная загрузка'}:{tone:'warning' as const,label:'Ожидает загрузки'};}
const columns:ColumnDef<Stream>[]=[
 {id:'kind',header:'Данные',accessorFn:s=>names[s.kind]??s.kind,cell:({row:{original:s}})=><><strong>{names[s.kind]??s.kind}</strong>{s.account&&<small className={own.note}>{s.account}</small>}</>},
 {id:'state',header:'Состояние',accessorFn:s=>streamState(s).label,cell:({row:{original:s}})=>{const state=streamState(s);return <><span className={own.state} data-tone={state.tone}><i aria-hidden="true"/>{state.label}</span>{s.enabled&&s.next_attempt_at&&<small className={own.note}>Следующая попытка: <NextAttempt value={s.next_attempt_at}/><ContextHelp help={{id:'source.next-attempt'}}/></small>}{s.status_detail&&<small className={own.note}>{s.status_detail}</small>}{s.next_step&&<small className={own.note}>{s.next_step} Ответственный: администратор. <Link className="fat-link" href={s.action_href??'/tools/marketplace-sources'}>Управление загрузкой</Link></small>}</>;}},
 {id:'success',header:'Успешная загрузка',accessorFn:s=>s.last_success_at??'',meta:{help:{id:'source.success'}},cell:({row:{original:s}})=>timestamp(s.last_success_at)},
];
const OTHER=[{name:'Битрикс24',description:'Подключение сотрудников и уведомлений требует отдельной настройки. Задачи ведутся в приложении.',needs:'Нужны адрес портала, согласованный способ доступа и схема синхронизации задач.'},{name:'Корпоративный вход',description:'Вход сотрудников может быть настроен через провайдера организации. Наличие сотрудников в справочнике само по себе не создаёт вход.',needs:'Нужны провайдер входа, разрешённые адреса возврата и сопоставление ролей.'}];
export function Integrations(){const {visible}=useModuleVisibility();const query=useQuery({queryKey:['integration-status'],queryFn:()=>api<{items:Stream[]}>('/v2/integrations/status'),refetchInterval:60000});
 return <div className={styles.workspace}><EntityHeader title="Интеграции" description="Источники данных, время успешной загрузки и способы обмена" primary={<Link className="fat-button fat-button-primary" href="/tools/marketplace-sources">Управление загрузками</Link>} menu={<><Link className="fat-link" href="/settings/automation">Правила автоматизации</Link><Link className="fat-link" href="/settings/system">Состояние системы</Link></>}/>
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {query.isPending?<Skeleton/>:query.data&&['wb','ozon','ym'].map(provider=>{const rows=query.data.items.filter(s=>s.provider===provider);return <section className={own.group} key={provider} aria-labelledby={'streams-'+provider}><div className={own.groupHead}><h2 id={'streams-'+provider}>{marketplaceName(provider)}</h2>{visible('/sales?provider='+provider)&&<Link className="fat-link" href={'/sales?provider='+provider}>Открыть продажи</Link>}</div>
   {rows.length?<DataTable data={rows} columns={columns} label={'Загрузки · '+marketplaceName(provider)} rowId={s=>s.id} mobileCards fullHeight stickyHeader={false} frameClassName={own.cards+' '+own.titled}/>:<p className="fat-muted">Потоки не настроены. Откройте управление загрузками.</p>}</section>;})}
  <p className={own.footnote}>Успешная загрузка показывает известный факт и его дату. Она не подтверждает полноту любого выбранного периода. Выключенный поток сохраняет ранее загруженные данные и не считается обновляющимся.</p>
  <AiSettings/>
  <section className="fat-panel" aria-labelledby="exchange-title"><h2 id="exchange-title">Другие способы обмена</h2><ul className={own.items}>
   <li data-help-anchor><div><div className={own.head}><HelpHeading as="h3" help={{id:'workspace-integrations.7f732d27'}}>Остатки 1С</HelpHeading></div><small className={own.note}>Загрузка файла со склада или приём полного снимка по отдельному ключу. Настройка ключа сама не подключает 1С.</small></div><div className={own.actions}><Link className="fat-button fat-button-secondary" href="/supply/warehouse">Загрузить файл</Link><Link className="fat-button fat-button-secondary" href="/settings/onec">Настроить обмен</Link></div></li>
   <li data-help-anchor><div><div className={own.head}><HelpHeading as="h3" help={{id:'workspace-integrations.d3c2ce5c'}}>Внешние действия</HelpHeading></div><small className={own.note}>Расчёт цены и подготовка ответа выполняются на сайте. Изменение цены и отправка ответа покупателю выполняются менеджером в кабинете площадки.</small></div><div className={own.actions}><Link className="fat-button fat-button-secondary" href="/sales/prices/preview">Расчёт цены</Link></div></li>
   {OTHER.map(item=><li key={item.name}><div><div className={own.head}><h3>{item.name}</h3><span className={own.state}><i aria-hidden="true"/>Отдельная настройка</span></div><small className={own.note}>{item.description}</small><details><summary className="fat-link">Что нужно для подключения</summary><p className={own.note}>{item.needs}</p></details></div></li>)}
  </ul></section>
 </div>;
}
