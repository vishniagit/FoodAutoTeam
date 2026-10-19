'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import styles from '../../ui/OverviewTiles.module.css';
import {api} from '../../lib/api';
import {timestamp} from '../../lib/format';
import {EntityHeader,Badge,ErrorState,Skeleton,InlineDisclosure,ExpandableList} from '../../ui';
import {LegacyModule} from './LegacyModule';
type Stream={id:string;provider:string;account?:string;kind:string;status:string;enabled:boolean;last_success_at:string|null};
const names:Record<string,string>={catalog:'Ассортимент',sales:'Продажи',stocks:'Остатки',finance:'Финансы',reviews:'Отзывы',prices:'Цены',questions:'Вопросы',ads:'Реклама',funnel:'Воронка продаж',promos:'Акции'};
export function streamState(stream:Stream){return !stream.enabled?{tone:'neutral' as const,label:'Выключен'}:stream.status==='error'?{tone:'error' as const,label:'Нужна проверка'}:stream.status==='ready'&&stream.last_success_at?{tone:'success' as const,label:'Есть успешная загрузка'}:{tone:'warning' as const,label:'Ожидает загрузки'};}
export function Integrations(){const query=useQuery({queryKey:['integration-status'],queryFn:()=>api<{items:Stream[]}>('/v2/integrations/status')});
 return <div className={styles.workspace}><EntityHeader title="Интеграции" description="Источники данных, время успешной загрузки и способы обмена"/>
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {query.isPending?<Skeleton/>:query.data&&<div className="fat-grid">{['wb','ozon'].map(provider=><section className="fat-panel" key={provider}><h2>{provider==='wb'?'Wildberries':'Ozon'}</h2><ExpandableList limit={4}>{query.data.items.filter(s=>s.provider===provider).map(s=>{const state=streamState(s);return <li key={s.id}><div className="fat-record-line"><div><strong>{names[s.kind]??s.kind}</strong>{s.account&&<small className="fat-row-note">{s.account}</small>}<small className="fat-row-note">Успешная загрузка: {timestamp(s.last_success_at)}</small></div><Badge tone={state.tone}>{state.label}</Badge></div></li>})}</ExpandableList>{!query.data.items.some(s=>s.provider===provider)&&<p className="fat-muted">Потоки не настроены. Откройте управление загрузками ниже.</p>}</section>)}</div>}
  <p className="fat-notice">Успешная загрузка показывает известный факт и его дату. Она не подтверждает полноту любого выбранного периода. Выключенный поток сохраняет ранее загруженные данные и не считается обновляющимся.</p>
  <details className="fat-panel fat-disclosure"><summary>Управление загрузками WB и Ozon</summary><LegacyModule module="sources"/></details>
  <div className="fat-grid"><section className="fat-panel fat-stack-card"><h2>Остатки 1С</h2><p>Загрузка файла со склада или приём полного снимка по отдельному ключу. Настройка ключа сама не подключает 1С.</p><div className="fat-row"><Link className="fat-button fat-button-secondary" href="/supply/warehouse">Загрузить файл</Link><Link className="fat-button fat-button-secondary" href="/settings/onec">Настроить обмен</Link></div></section>
   <section className="fat-panel fat-stack-card"><h2>Внешние действия</h2><p>Расчёт цены и подготовка ответа выполняются на сайте. Изменение цены и отправка ответа покупателю выполняются менеджером в кабинете площадки.</p><Link className="fat-button fat-button-secondary" href="/sales/prices/preview">Расчёт цены</Link></section>
   {[{name:'Битрикс24',description:'Подключение сотрудников и уведомлений требует отдельной настройки. Задачи ведутся в приложении.',needs:'Нужны адрес портала, согласованный способ доступа и схема синхронизации задач.'},{name:'Корпоративный вход',description:'Вход сотрудников может быть настроен через провайдера организации. Наличие сотрудников в справочнике само по себе не создаёт вход.',needs:'Нужны провайдер входа, разрешённые адреса возврата и сопоставление ролей.'}].map(item=><section className="fat-panel fat-stack-card" key={item.name}><h2>{item.name}</h2><Badge>Отдельная настройка</Badge><p>{item.description}</p><InlineDisclosure title="Что нужно для подключения" storageKey={'foodautoteam:inner:integration:'+item.name}><p>{item.needs}</p></InlineDisclosure></section>)}</div>
  <div className="fat-row"><Link className="fat-button fat-button-secondary" href="/settings/automation">Правила автоматизации</Link><Link className="fat-button fat-button-secondary" href="/settings/system">Состояние системы</Link></div>
 </div>;
}
