'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import {Badge,Button,EntityHeader,ErrorState,Skeleton} from '../../ui';
import styles from './System.module.css';
import set from './Settings.module.css';
import {DeploymentPreparation} from './DeploymentPreparation';
import {Cleanup,Speed} from './SystemExtras';
import {AutomationHealth,type Stage,type Automation} from './AutomationHealth';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {useNotice} from '../../ui/Toast';
type Settings={version:number;batch_size:number;max_attempts:number;max_requeues:number;retry_seconds:number;retry_cap_seconds:number;heartbeat_stale_seconds:number};
type Cycle={id:string;started_at:string;finished_at:string|null;status:string;error_code:string;summary:Record<string,number>};
type Dead={id:string;event_id:string;event_type:string;attempts:number;total_attempts:number;error_code:string|null;requeues:number;version:number};
type Health={settings:Settings;as_of:string;worker:{status:string;age_seconds:number|null;latest_error_code:string|null;cycles:Cycle[];stages?:Stage[]};automation?:Automation;
 outbox:{pending:number;retry:number;dead:number;oldest_age_seconds:number|null;by_type:Record<string,number>;dead_letters:Dead[];dead_letters_truncated:boolean}};
const ERRORS:Record<string,string>={DOMAIN_VALIDATION:'данные не прошли проверку',INVALID_EVENT:'событие повреждено',DATA_CONFLICT:'конфликт с другими изменениями',DATABASE_ERROR:'ошибка базы данных',HANDLER_ERROR:'ошибка обработки',WORKER_ERROR:'сбой фоновой обработки',TELEGRAM_UNAUTHORIZED:'проверьте ключ бота',TELEGRAM_FORBIDDEN:'боту запрещён доступ',TELEGRAM_CONFLICT:'обновления Telegram получает другой процесс или webhook',TELEGRAM_RATE_LIMIT:'Telegram ограничил частоту запросов',TELEGRAM_HTTP_ERROR:'ошибка API Telegram',NETWORK_TIMEOUT:'истекло время ожидания ответа',NETWORK_ERROR:'соединение не установлено',INVALID_RESPONSE:'неожиданный ответ сервера'};
/** How long ago, in words: seconds under a minute, then minutes, hours, days. */
export function ago(seconds:number|null){if(seconds===null)return 'нет данных';if(seconds<60)return seconds+' с назад';const m=Math.floor(seconds/60);if(m<60)return m+' мин назад';const h=Math.floor(m/60);if(h<48)return h+' ч назад';return Math.floor(h/24)+' дн назад';}
/** Plain-language state of background processing from the worker heartbeat and the queue. */
export function verdict(h:Pick<Health,'worker'|'outbox'|'automation'>):{tone:'success'|'warning'|'error';title:string;text:string}{
 const w=h.worker,o=h.outbox;
 if(w.status==='unknown')return {tone:'warning',title:'Фоновая обработка ещё не запускалась',text:'Задачи по событиям, напоминания и пересчёты не выполняются, пока не запущена фоновая обработка на сервере.'};
 if(w.status==='stale')return {tone:'error',title:'Фоновая обработка остановилась',text:`Последний цикл был ${ago(w.age_seconds)}. Новые события копятся в очереди — нужно перезапустить обработку на сервере.`};
 if(w.status==='failed')return {tone:'error',title:'Последний цикл обработки завершился ошибкой',text:'Ошибка: '+(ERRORS[w.latest_error_code??'']??w.latest_error_code??'неизвестна')+'. Следующий цикл попробует снова.'};
 if(o.dead)return {tone:'error',title:`Не удалось обработать событий: ${o.dead}`,text:'Обработка работает, но эти события остановлены после всех попыток. Ниже можно отправить их на повтор после исправления причины.'};
 if(o.retry)return {tone:'warning',title:`Повторяются события: ${o.retry}`,text:'Обработка работает; часть событий не прошла с первого раза и будет повторена автоматически.'};
 if(h.automation?.onec_stock.status==='overdue')return {tone:'warning',title:'Обработка работает, остатки 1С устарели',text:'Проверьте отправку полного снимка из 1С и дату остатков. Успешный цикл не подтверждает актуальность данных.'};
 if(h.automation?.streams.some(stream=>stream.enabled&&['attention','overdue','never_loaded'].includes(stream.status)))return {tone:'warning',title:'Обработка работает, источники требуют проверки',text:'Ниже указаны потоки, где загрузка не завершилась или нарушен срок. Ограничения площадок учитываются отдельно.'};
 return {tone:'success',title:'Фоновая обработка работает',text:`Последний цикл ${ago(w.age_seconds)}, ${o.pending?`в очереди ${o.pending}`:'очередь пуста'}. Полнота источников и достоверность финансовых отчётов проверяются отдельно.`};}
const STATUS:Record<string,string>={succeeded:'Успешно',failed:'Ошибка',running:'Идёт'};
const time=(x:string)=>new Date(x.endsWith('Z')||x.includes('+')?x:x+'Z').toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'});
/** System state for the head and admin: is background processing alive, what is queued and what failed. */
export function System(){const user=useSession();const client=useQueryClient();const write=user.permissions.includes('automation.write');const [retry,setRetry]=useState<Dead|null>(null);const [notice,inline]=useNotice();
 const query=useQuery({queryKey:['queue-health'],queryFn:()=>api<Health>('/queue-health'),refetchInterval:30000});
 const header=<EntityHeader title="Система" description="Работает ли фоновая обработка: напоминания, задачи по событиям, пересчёты"/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const h=query.data,v=verdict(h),o=h.outbox;
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <section data-ui="notice" className={styles.verdict} data-tone={v.tone} aria-live="polite"><Badge tone={v.tone}>{v.tone==='success'?'В порядке':v.tone==='warning'?'Внимание':'Нужно действие'}</Badge><h2>{v.title}</h2><p>{v.text}</p>
   <small>Проверено {time(h.as_of)} · обновляется каждые 30 секунд · <button className={"fat-link-button "+(styles.link)} onClick={()=>void query.refetch()}>обновить сейчас</button></small></section>
  <dl className={styles.numbers}><div><dt>В очереди<ContextHelp help={{id:'settings-system.307429dd'}}/></dt><dd data-ui="metric-value">{o.pending}</dd></div><div><dt>Самому старому<ContextHelp help={{id:'settings-system.0c700b77'}}/></dt><dd data-ui="metric-value">{o.oldest_age_seconds===null?'—':ago(o.oldest_age_seconds).replace(' назад','')}</dd></div><div><dt>Повторяются<ContextHelp help={{id:'settings-system.f85ac3bf'}}/></dt><dd data-ui="metric-value">{o.retry}</dd></div><div><dt>Не обработаны<ContextHelp help={{id:'settings-system.ca301e7c'}}/></dt><dd data-ui="metric-value">{o.dead}</dd></div></dl>
  {o.dead_letters.length>0&&<section data-ui="panel" className={styles.panel} data-help-anchor><HelpHeading as="h2" help={{id:'settings-system.647ac796'}}>Не обработанные события</HelpHeading><p className="fat-muted">Событие остановлено после {h.settings.max_attempts} попыток. Сначала исправьте причину (данные, настройки), потом отправьте на повтор — иначе оно снова упадёт.</p>
   <ul className={styles.dead}>{o.dead_letters.map(d=><li key={d.id}><div><b>{d.event_type}</b><small>{ERRORS[d.error_code??'']??d.error_code??'причина не записана'} · попыток {d.total_attempts}{d.requeues?` · повторов вручную ${d.requeues}`:''}</small></div>
    {write&&(d.requeues<h.settings.max_requeues?<Button variant="secondary" onClick={()=>setRetry(d)}>Повторить</Button>:<small>Лимит повторов исчерпан</small>)}</li>)}</ul>
   {o.dead_letters_truncated&&<p className="fat-muted">Показаны первые 100.</p>}</section>}
  <section data-ui="panel" className={styles.panel} data-help-anchor><HelpHeading as="h2" help={{id:'settings-system.9024ff42'}}>Последние циклы</HelpHeading>{h.worker.cycles.length?<ul className={styles.cycles}>{h.worker.cycles.map(c=><li key={c.id}><span>{time(c.started_at)}</span><span className={set.state} data-tone={c.status==='failed'?'error':c.status==='running'?'warning':'success'}><i aria-hidden="true"/>{STATUS[c.status]??c.status}</span>
   {c.error_code&&<small>{ERRORS[c.error_code]??c.error_code}</small>}{c.summary?.processed?<small>обработано {c.summary.processed}</small>:null}</li>)}</ul>:<p className="fat-muted">Циклов ещё не было.</p>}
   {Object.keys(o.by_type).length>0&&<details><summary>В очереди по типам</summary><ul className={styles.types}>{Object.entries(o.by_type).map(([k,n])=><li key={k}><code>{k}</code> · {n}</li>)}</ul></details>}</section>
  <AutomationHealth stages={h.worker.stages} automation={h.automation}/>
  {write&&<DeploymentPreparation/>}
  <Speed/>
  <Cleanup write={write}/>
  <p className="fat-muted">Загрузка данных с площадок — в <Link className="fat-link" href="/settings/integrations">Подключениях</Link>.</p>
  {write&&<details data-ui="panel" className={styles.panel}><summary>Настройки обработки</summary><SettingsForm value={h.settings} edit={()=>notice('')} done={async()=>{await client.invalidateQueries({queryKey:['queue-health']});notice('Настройки сохранены');}}/>{inline}</details>}
  <Dialog open={!!retry} onOpenChange={x=>{if(!x)setRetry(null);}} title="Повторить событие">{retry&&<RetryForm dead={retry} done={()=>{setRetry(null);void client.invalidateQueries({queryKey:['queue-health']});}}/>}</Dialog>
 </>;}
function RetryForm({dead,done}:{dead:Dead;done:()=>void}){const [reason,setReason]=useState('');const [key]=useState(()=>'requeue-'+crypto.randomUUID());
 const save=useMutation({mutationFn:()=>api('/queue-health/deliveries/'+dead.id+'/requeue','POST',{version:dead.version,idempotency_key:key,reason:reason.trim()}),onSuccess:done});
 return <GuardedForm draft={reason} busy={save.isPending} error={save.error} reviewHref="/settings/system" onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}><p><b>{dead.event_type}</b> · {ERRORS[dead.error_code??'']??dead.error_code}</p>
  <label>Что исправили<textarea rows={3} value={reason} onChange={e=>setReason(e.target.value)} required minLength={3} maxLength={1000} placeholder="Например: заполнили поставщика у товара"/></label>
  <p className="fat-muted">Событие встанет в очередь заново и будет обработано в ближайшем цикле. Запись о повторе попадёт в журнал.</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||reason.trim().length<3}>Отправить на повтор</Button></GuardedForm>;}
const FIELDS:[keyof Settings,string,number,number][]=[['max_attempts','Попыток до остановки события',1,10],['retry_seconds','Пауза перед первым повтором, с',1,600],['retry_cap_seconds','Наибольшая пауза между повторами, с',1,3600],
 ['max_requeues','Сколько раз можно повторить вручную',0,10],['batch_size','Событий за один цикл',1,100],['heartbeat_stale_seconds','Считать обработку остановленной через, с',30,3600]];
function SettingsForm({value,edit,done}:{value:Settings;edit:()=>void;done:()=>Promise<void>}){const [v,setV]=useState(value);
 const save=useMutation({mutationFn:()=>api<Settings>('/queue-health/settings','PUT',v),onSuccess:row=>{setV(row);void done()}});
 return <GuardedForm draft={v} clean={save.isSuccess} busy={save.isPending} error={save.error} reviewHref="/settings/system" className={styles.settings} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <div className={styles.grid}>{FIELDS.map(([k,label,min,max])=><label key={k}>{label}<input type="number" min={min} max={max} value={v[k]} onChange={e=>{edit();save.reset();setV({...v,[k]:Number(e.target.value)});}} required/></label>)}</div>
  <p className="fat-muted">Менять стоит, только если события часто останавливаются из-за временных сбоев. Обычно подходят значения по умолчанию: 5 попыток, паузы от 30 до 300 секунд.</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Сохранить настройки</Button></GuardedForm>;}
