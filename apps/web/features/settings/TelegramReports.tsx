'use client';
import {useEffect,useState} from 'react';
import {usePathname} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {dayRange,timestamp} from '../../lib/format';
import {allowed,routes} from '../../lib/nav';
import {Button,EntityHeader,ErrorState,Select,Skeleton,Tabs} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import styles from './TelegramReports.module.css';

type Options={enabled:boolean;targets:string[];providers:('wb'|'ozon'|'ym')[];sections:('total'|'channels'|'leaders'|'volume'|'returns')[];top_count:number;comparison:boolean;show_codes:boolean;send_incomplete:boolean;title:string;period:'month_to_date'|'last_7_days'|'previous_day'|'previous_week'|'previous_month';comparison_mode:'auto'|'previous_period'|'previous_week'|'previous_month'|'previous_year';frequency:'daily'|'weekly'|'monthly';weekday:number;monthday:number;run_time:string;timezone:string};
type Data={version:number;settings:Options;connection:{token_configured:boolean;tenant_bound:boolean;ready:boolean;destinations:{key:string;label:string}[];setup_hint:string};owner_ready:boolean;owner_problem:string|null;next_run_at:string|null;persisted:boolean;legacy_active:boolean};
type Preview={text:string;since:string;until:string;previous_since:string;previous_until:string;comparison_enabled:boolean;next_run_at?:string|null;complete:boolean;external_messages_sent:0};
type History={items:{id:string;until:string;target_label:string;status:string;error_code:string|null;created_at:string;complete:boolean}[]};
type BotStatus={enabled:boolean;linked:boolean;link_ready:boolean;linked_label?:string|null;expires_at?:string|null};
type BotLink={code:string;command:string;expires_at:string;expires_in:number};
const endpoint='/v2/settings/telegram-report';
const weekdays=['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'];
const zones=['Europe/Moscow','UTC','Asia/Yekaterinburg','Asia/Novosibirsk','Asia/Vladivostok','Asia/Almaty'];
const statuses:Record<string,string>={sent:'Отправлено',failed:'Площадка отклонила отправку',unknown:'Результат неизвестен',cancelled:'Отменено до отправки'};
const toggle=<T extends string,>(values:T[],value:T,on:boolean)=>on?[...values.filter(item=>item!==value),value]:values.filter(item=>item!==value);

export function TelegramReports(){
 const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['telegram-report-settings'],queryFn:()=>api<Data>(endpoint),refetchOnWindowFocus:false,refetchOnReconnect:false});
 const history=useQuery({queryKey:['telegram-report-history'],queryFn:()=>api<History>(endpoint+'/history')});
 const tabs=routes.filter(route=>route.href.startsWith('/settings')&&allowed(route,user.permissions));
 return <><EntityHeader title="Отчёт Telegram" description="Привяжите личный чат и настройте отчёты кнопками в Telegram"/><Tabs active={path} items={tabs}/>
  <div className={styles.workspace}>
   <BotManagement/>
   {query.data?<SettingsEditor initial={query.data} refresh={async()=>{const result=await query.refetch();if(result.error)throw result.error;if(!result.data)throw new Error('Не удалось загрузить настройки');return result.data}}/>:query.isPending?<Skeleton/>:<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
   <section className="fat-panel"><h2>Последние отправки</h2>
    {history.isPending?<Skeleton lines={2}/>:history.error?<ErrorState error={history.error} retry={()=>void history.refetch()}/>:!history.data?.items.length?<p className="fat-muted">Отправок по сохранённым настройкам пока нет.</p>:<ul className="fat-list">{history.data.items.map(row=><li key={row.id}><strong>{statuses[row.status]??row.status}</strong> · {row.target_label}<p className="fat-muted">Отчёт по {row.until} · {timestamp(row.created_at)}{!row.complete?' · неполные источники':''}</p>{row.error_code&&<p>{row.status==='unknown'?'Сообщение могло быть принято. Автоматическая повторная отправка остановлена.':'Проверьте доступ бота и серверное подключение адресата.'}</p>}</li>)}</ul>}
   </section>
  </div>
 </>;
}

function BotManagement(){
 const cache=useQueryClient(),[link,setLink]=useState<BotLink|null>(null),[copyState,setCopyState]=useState('');
 const status=useQuery({queryKey:['telegram-report-bot'],queryFn:()=>api<BotStatus>(endpoint+'/bot')});
 const {refetch:refetchStatus}=status;
 const clearCode=()=>{setLink(null);setCopyState('')};
 const create=useMutation({mutationFn:()=>api<BotLink>(endpoint+'/bot/link','POST'),onMutate:clearCode,onSuccess:value=>{setLink(value);void status.refetch()}});
 const revoke=useMutation({mutationFn:()=>api<{linked:false}>(endpoint+'/bot/revoke','POST'),onMutate:clearCode,onSuccess:()=>{void cache.invalidateQueries({queryKey:['telegram-report-bot']})}});
 useEffect(()=>{
  if(!link||status.data?.linked)return;
  const remaining=new Date(link.expires_at).getTime()-Date.now();
  const timer=window.setTimeout(()=>{setLink(null);setCopyState('Срок действия кода истёк. Получите новый код.');void refetchStatus()},Math.max(0,remaining));
  return()=>window.clearTimeout(timer);
 },[link,status.data?.linked,refetchStatus]);
 const copy=async()=>{
  try{if(!navigator.clipboard?.writeText)throw new Error('clipboard unavailable');await navigator.clipboard.writeText(link!.command);setCopyState('Команда скопирована.')}
  catch{setCopyState('Выделите и скопируйте команду вручную из поля выше.')}
 };
 const busy=create.isPending||revoke.isPending;
 return <section className={`fat-panel ${styles.bot}`} aria-label="Управление в Telegram"><div><h2>Управление в Telegram</h2><p>Привяжите свой личный чат для управления. Период, сравнение, состав отчёта и расписание можно менять кнопками в боте.</p></div>
  {status.isPending?<Skeleton lines={2}/>:status.error||!status.data?<ErrorState error={status.error} retry={()=>void status.refetch()}/>:<>
   <p className={styles.botStatus}>{status.data.linked?`Личный чат привязан${status.data.linked_label?' · '+status.data.linked_label:''}.`:'Личный чат ещё не привязан.'}</p>
   {!status.data.enabled&&<p className="fat-notice">Управление в боте ещё не включено на сервере. Обратитесь к администратору.</p>}
   {status.data.enabled&&!status.data.link_ready&&<p className="fat-notice">Подключение бота к этой организации ещё не готово. Обратитесь к администратору для настройки подключения на сервере.</p>}
   {status.data.linked&&<p>Откройте личный чат с ботом и отправьте /reports, чтобы открыть меню настроек. Перед каждым изменением система проверяет ваши текущие права.</p>}
   {status.data.linked&&status.data.expires_at&&<p className="fat-muted">Доступ из Telegram действует до {timestamp(status.data.expires_at)} (московское время). Повторная привязка нужна после истечения или смены прав.</p>}
   <div className={styles.actions}>
    {status.data.enabled&&status.data.link_ready&&!status.data.linked&&<Button type="button" disabled={busy} onClick={()=>create.mutate()}>{link?'Получить новый код':'Получить код привязки'}</Button>}
    <Button type="button" variant="secondary" disabled={busy||status.isFetching} onClick={()=>void status.refetch()}>Проверить привязку</Button>
    <Button type="button" variant={status.data.linked?'danger':'secondary'} disabled={busy} onClick={()=>revoke.mutate()}>{status.data.linked?'Отозвать доступ из Telegram':'Отменить коды привязки'}</Button>
   </div>
   {link&&!status.data.linked&&<div className={styles.linkCode}><h3>Отправьте команду в личный чат с ботом</h3><p>Код одноразовый. Не отправляйте его в группу и не передавайте другим людям.</p><label>Команда для личного чата<input className={styles.command} value={link.command} readOnly onFocus={event=>event.currentTarget.select()}/></label><p className="fat-muted">Действует до {timestamp(link.expires_at)} (московское время). Новый код отменит предыдущий.</p><Button type="button" variant="secondary" onClick={()=>void copy()}>Скопировать команду</Button><p className="fat-muted">После отправки команды нажмите «Проверить привязку».</p></div>}
  </>}
  {copyState&&<p role="status">{copyState}</p>}
  {create.error&&<ErrorState error={create.error}/>}{revoke.error&&<ErrorState error={revoke.error}/>}
 </section>;
}

function SettingsEditor({initial,refresh}:{initial:Data;refresh:()=>Promise<Data>}){
 // A background cache update must not replace an open editor. Only a successful
 // save or an explicit refresh accepts a new baseline and resets its form guard.
 const [editor,setEditor]=useState({data:initial,revision:0});
 const accept=(data:Data)=>setEditor(current=>({data,revision:current.revision+1}));
 return <>{initial.version!==editor.data.version&&<p className="fat-notice" role="status">Настройки изменились в Telegram или другом окне. Ваш черновик сохранён в этом окне. Нажмите «Обновить настройки», чтобы загрузить текущую версию.</p>}<SettingsForm key={editor.revision} initial={editor.data} onSaved={accept} refresh={refresh} onRefreshed={accept}/></>;
}

function SettingsForm({initial,onSaved,refresh,onRefreshed}:{initial:Data;onSaved:(value:Data)=>void;refresh:()=>Promise<Data>;onRefreshed:(value:Data)=>void}){
 const cache=useQueryClient(),[draft,setDraft]=useState<Options>({...initial.settings,comparison_mode:initial.settings.comparison_mode??'auto',monthday:initial.settings.monthday??1}),[key]=useState(()=>crypto.randomUUID()),[preview,setPreview]=useState<Preview|null>(null);
 const save=useMutation({mutationFn:()=>api<Data>(endpoint,'PUT',{...draft,version:initial.version,request_key:key}),onSuccess:value=>{cache.setQueryData(['telegram-report-settings'],value);onSaved(value);void cache.invalidateQueries({queryKey:['telegram-report-history']})}});
 const render=useMutation({mutationFn:()=>api<Preview>(endpoint+'/preview','POST',{settings:draft,version:initial.version}),onSuccess:setPreview});
 const reload=useMutation({mutationFn:refresh,onSuccess:onRefreshed});
 const update=<K extends keyof Options,>(field:K,value:Options[K])=>{setDraft({...draft,[field]:value});setPreview(null);render.reset()};
 const selectedZones=zones.includes(draft.timezone)?zones:[draft.timezone,...zones];
 const busy=save.isPending||render.isPending||reload.isPending;
 const dirty=JSON.stringify(draft)!==JSON.stringify({...initial.settings,comparison_mode:initial.settings.comparison_mode??'auto',monthday:initial.settings.monthday??1});
 return <>
  <section className="fat-panel"><h2>Подключение бота</h2><p>{initial.connection.token_configured?'Токен задан на сервере.':'Токен бота на сервере не настроен.'} {initial.connection.tenant_bound?'Подключение привязано к этой организации.':'Подключение ещё не привязано к этой организации.'}</p>
   <p className="fat-muted">{initial.connection.setup_hint}</p>
   {initial.legacy_active&&<p className="fat-notice">Пока действует прежняя серверная еженедельная рассылка. После сохранения она будет использовать эти настройки; выключенная рассылка отменит прежние автоматические отправки.</p>}
   {initial.owner_problem&&<p className="fat-notice">{initial.owner_problem}. Чтобы включить автоматическую рассылку, сохраните настройки от действующего сотрудника с доступом к отчётам.</p>}
   <div className={styles.actions}><Button type="button" variant="secondary" disabled={busy} onClick={()=>{if(!dirty||window.confirm('Загрузить текущие настройки? Несохранённые изменения этого черновика будут потеряны.'))reload.mutate()}}>Обновить настройки</Button></div>{reload.error&&<ErrorState error={reload.error}/>}
  </section>
  <GuardedForm className="fat-panel" draft={draft} busy={busy} error={save.error} unsafeCreate clean={save.isSuccess} reviewHref="/settings/notifications/telegram" onSubmit={()=>save.mutateAsync()}>
   <h2>Настройки отчёта в портале</h2><p className="fat-muted">Дополнительный способ настройки того же отчёта. Изменения применяются только после сохранения. Включить или выключить автоматическую отправку можно отдельно.</p>
   <label className={styles.check}><input type="checkbox" checked={draft.enabled} onChange={e=>update('enabled',e.target.checked)}/>Включить автоматическую отправку</label>
   <div className={styles.columns}>
    <section><h3>Состав сообщения</h3><label>Заголовок отчёта<input value={draft.title} required maxLength={80} onChange={e=>update('title',e.target.value)}/></label>
     <fieldset className={styles.choices}><legend>Площадки</legend>{([['wb','WB'],['ozon','Ozon'],['ym','Яндекс Маркет']] as const).map(([value,label])=><label className={styles.check} key={value}><input type="checkbox" checked={draft.providers.includes(value)} onChange={e=>update('providers',toggle(draft.providers,value,e.target.checked))}/>{label}</label>)}</fieldset>
     <fieldset className={styles.choices}><legend>Разделы отчёта</legend>{([['total','Общий итог'],['channels','Результаты по площадкам'],['leaders','Топ SKU по площадкам'],['volume','Количество продаж'],['returns','Возвраты']] as const).map(([value,label])=><label className={styles.check} key={value}><input type="checkbox" checked={draft.sections.includes(value)} onChange={e=>update('sections',toggle(draft.sections,value,e.target.checked))}/>{label}</label>)}<p className="fat-muted">Количество продаж — в единицах площадок до возвратов. В блоке возвратов — сумма и количество.</p></fieldset>
     {draft.sections.includes('leaders')&&<label>SKU в топе каждой площадки<input type="number" min={1} max={10} step={1} value={draft.top_count} onChange={e=>update('top_count',Number(e.target.value))}/></label>}
     <label className={styles.check}><input type="checkbox" checked={draft.comparison} onChange={e=>update('comparison',e.target.checked)}/>Показывать сравнение с прошлым периодом</label>
     {draft.comparison&&<Select label="С чем сравнивать" value={draft.comparison_mode} onChange={e=>update('comparison_mode',e.target.value as Options['comparison_mode'])}><option value="auto">Автоматически по отчётному периоду</option><option value="previous_period">Предыдущий такой же период</option><option value="previous_week">Те же дни неделю назад</option><option value="previous_month">Те же даты прошлого месяца</option><option value="previous_year">Те же даты прошлого года</option></Select>}
     <label className={styles.check}><input type="checkbox" checked={draft.show_codes} onChange={e=>update('show_codes',e.target.checked)}/>Показывать артикулы в топе SKU</label>
     <label className={styles.check}><input type="checkbox" checked={draft.send_incomplete} onChange={e=>update('send_incomplete',e.target.checked)}/>Отправлять доступную часть с пометками о неполных данных</label>
     <Select label="Отчётный период" value={draft.period} onChange={e=>update('period',e.target.value as Options['period'])}><option value="month_to_date">С начала месяца</option><option value="last_7_days">Последние 7 завершённых дней</option><option value="previous_day">Последний завершённый день</option><option value="previous_week">Прошлая полная неделя (пн — вс)</option><option value="previous_month">Прошлый календарный месяц</option></Select>
    </section>
    <section><h3>Расписание и получатели</h3><Select label="Регулярность отчёта" value={draft.frequency} onChange={e=>update('frequency',e.target.value as Options['frequency'])}><option value="weekly">Еженедельно</option><option value="daily">Ежедневно</option><option value="monthly">Ежемесячно</option></Select>
     {draft.frequency==='weekly'&&<Select label="День отправки" value={draft.weekday} onChange={e=>update('weekday',Number(e.target.value))}>{weekdays.map((label,index)=><option key={label} value={index}>{label}</option>)}</Select>}
     {draft.frequency==='monthly'&&<><label>Число месяца<input type="number" required min={1} max={31} step={1} value={draft.monthday} onChange={e=>update('monthday',Number(e.target.value))}/></label><p className="fat-muted">Если такого числа в месяце нет, отчёт придёт в последний день месяца.</p></>}
     <label>Время отправки<input type="time" required value={draft.run_time} onChange={e=>update('run_time',e.target.value)}/></label>
     <Select label="Часовой пояс отчёта" value={draft.timezone} onChange={e=>update('timezone',e.target.value)}>{selectedZones.map(zone=><option key={zone} value={zone}>{zone}</option>)}</Select>
     <fieldset className={styles.choices}><legend>Адресаты отчёта</legend>{initial.connection.destinations.length?initial.connection.destinations.map(target=><label className={styles.check} key={target.key}><input type="checkbox" checked={draft.targets.includes(target.key)} onChange={e=>update('targets',toggle(draft.targets,target.key,e.target.checked))}/>{target.label}</label>):<p className="fat-muted">На сервере ещё нет подключённых адресатов. Добавьте бота в чат и настройте ID чата или темы.</p>}</fieldset>
     <p className="fat-muted">Токен и полные ID чатов не передаются браузеру. Получатели выбираются из серверного списка.</p>
     {initial.next_run_at&&<p>Следующий запуск по сохранённым настройкам: {timestamp(initial.next_run_at)} (московское время).</p>}
    </section>
   </div>
   <p className="fat-muted">Сохранение применит изменения со следующего будущего запуска. Каждый отчёт отправляется один раз; после перезапуска пропущенные прошлые окна не рассылаются. Период включает только завершённые дни в выбранном часовом поясе. Перед отправкой проверяются действующий сотрудник и его текущие права.</p>
   {save.error&&<ErrorState error={save.error}/>}<div className={styles.actions}><Button type="submit" disabled={save.isPending||render.isPending}>Сохранить настройки Telegram</Button><Button type="button" variant="secondary" disabled={save.isPending||render.isPending} onClick={()=>render.mutate()}>Предпросмотр сообщения</Button></div>
   {render.error&&<ErrorState error={render.error}/>}
   {preview&&<section className={styles.preview} aria-label="Предпросмотр отчёта Telegram"><h3>Сообщение за {dayRange(preview.since,preview.until)}</h3>{preview.comparison_enabled&&<p>Сравнение: {dayRange(preview.previous_since,preview.previous_until)}.</p>}{preview.next_run_at&&<p>Следующий запуск по черновику: {timestamp(preview.next_run_at)} (московское время). Расписание применится после сохранения.</p>}{!draft.enabled&&<p className="fat-muted">Автоматическая отправка в этом черновике выключена.</p>}{!preview.complete&&<p className="fat-notice">Не все источники загружены полностью. Недоступные суммы не считаются нулём.</p>}<div className={styles.message}>{preview.text}</div><p className="fat-muted">Это локальный предпросмотр. Сообщений в Telegram не отправлено.</p></section>}
  </GuardedForm>
 </>;
}
