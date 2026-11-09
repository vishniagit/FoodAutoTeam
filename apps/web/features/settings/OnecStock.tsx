'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {Badge,Button,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import own from './Calendar.module.css';
import styles from './OnecStock.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {useConfirm} from '../../ui/Confirm';
import {GuardedForm} from '../../ui/FormGuard';
type FreshnessSettings={version:number;warning_hours:number;task_hours:number};
type Freshness={status:string;settings:FreshnessSettings;last_request_at:string|null;last_received_at:string|null;receipt_recorded:boolean;snapshot_as_of:string|null;detail:string};
type Data={freshness?:Freshness;path:string;key:{prefix:string;created_by:string;created_at:string;last_used_at:string|null}|null;last_load:{as_of:string;loaded_at:string;rows:number}|null};
const EXAMPLE=`{
  "as_of": "2026-10-16",
  "dry_run": true,
  "rows": [
    {"warehouse": "Слим Тим Новый", "code": "1201003129", "name": "Сгущенка без сахара 300г", "quantity": 7150},
    {"warehouse": "ОТВЕТСТВЕННОЕ ХРАНЕНИЕ", "code": "1201003133", "name": "Лимонад ежевика 0,33мл", "quantity": 11459}
  ]
}`;
/** Key and instructions for 1C sending own warehouse stock straight to the API. */
export function OnecStock(){
 const confirm=useConfirm();const user=useSession(),client=useQueryClient();const write=user.permissions.includes('integrations.write');
 const [fresh,setFresh]=useState<string|null>(null);
 const query=useQuery({queryKey:['settings-onec-stock'],queryFn:()=>api<Data>('/settings/onec-stock')});
 const refresh=()=>void client.invalidateQueries({queryKey:['settings-onec-stock']});
 const issue=useMutation({mutationFn:()=>api<{key:string}>('/settings/onec-stock/key','POST',{}),onSuccess:r=>{setFresh(r.key);refresh();}});
 const revoke=useMutation({mutationFn:()=>api('/settings/onec-stock/key','DELETE'),onSuccess:()=>{setFresh(null);refresh();}});
 const header=<EntityHeader title="1С: остатки склада" description="Ключ и инструкция, чтобы 1С сама отправляла остатки своих складов"/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,url=(typeof window==='undefined'?'':window.location.origin)+d.path;
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <section data-ui="panel" className={own.panel} aria-label="Ключ интеграции" data-help-anchor><HelpHeading as="h2" help={{id:'settings-onec-stock.3be6f5d1'}}>Ключ интеграции</HelpHeading>
   {d.key?<p><Badge tone="success">Действует</Badge> Ключ <code>{d.key.prefix}…</code> выпущен {timestamp(d.key.created_at)}. {d.key.last_used_at?`Последний запрос из 1С: ${timestamp(d.key.last_used_at)}.`:'1С им ещё не пользовалась.'}</p>
    :<p><Badge>Не выпущен</Badge> Пока ключа нет, адрес для 1С выключен.</p>}
   {d.last_load&&<p className="fat-muted">Последняя загрузка из 1С: остатки на {new Date(d.last_load.as_of+'T00:00:00').toLocaleDateString('ru-RU')}, {number(d.last_load.rows)} строк, {timestamp(d.last_load.loaded_at)}. <Link className="fat-link" href="/supply/warehouse">Свой склад (1С)</Link></p>}
   {fresh&&<div className={own.warn} role="status">Скопируйте ключ сейчас — больше он показан не будет:<br/><code style={{userSelect:'all',wordBreak:'break-all'}}>{fresh}</code> <Button size="small" variant="secondary" onClick={()=>void navigator.clipboard?.writeText(fresh)}>Копировать</Button></div>}
   {write?<div className={own.row}><Button disabled={issue.isPending||revoke.isPending} onClick={async()=>{if(!d.key||await confirm({title:'Выпустить новый ключ?',description:'Старый сразу перестанет работать, его нужно будет заменить в 1С.',confirmLabel:'Выпустить',danger:true}))issue.mutate();}}>{d.key?'Выпустить новый ключ':'Выпустить ключ'}</Button>
    {d.key&&<Button variant="secondary" disabled={issue.isPending||revoke.isPending} onClick={async()=>{if(await confirm({title:'Отозвать ключ?',description:'1С больше не сможет загружать остатки.',confirmLabel:'Отозвать',danger:true}))revoke.mutate();}}>Отозвать</Button>}</div>
    :<p className="fat-muted">Выпускать ключ может тот, кто управляет подключениями.</p>}
   {(issue.error||revoke.error)&&<ErrorState error={(issue.error??revoke.error) as Error}/>}
  </section>
  {d.freshness&&<section data-ui="panel" className={own.panel} aria-label="Актуальность остатков"><h2>Актуальность остатков</h2><p><Badge tone={['overdue','warning'].includes(d.freshness.status)?'warning':d.freshness.status==='current'?'success':'neutral'}>{{current:'Данные получены',overdue:'Остатки просрочены',warning:'Пора обновить остатки',waiting:'Ждём первый снимок',unconfigured:'Отправка не настроена'}[d.freshness.status]??'Нужна проверка'}</Badge></p><dl className={styles.health}><div><dt>Последний запрос с ключом</dt><dd>{d.freshness.last_request_at?timestamp(d.freshness.last_request_at):'нет запросов'}</dd></div><div><dt>Успешное получение полного снимка</dt><dd>{d.freshness.last_received_at?timestamp(d.freshness.last_received_at):'не получен'}</dd></div><div><dt>Дата самих остатков</dt><dd>{d.freshness.snapshot_as_of?new Date(d.freshness.snapshot_as_of+'T00:00:00').toLocaleDateString('ru-RU'):'нет данных'}</dd></div></dl><p className="fat-muted">{d.freshness.detail} Повтор того же снимка обновляет время получения, но не дату остатков.</p>{!d.freshness.receipt_recorded&&d.freshness.last_received_at&&<p className="fat-muted">Для старой загрузки время получения взято из истории снимков. Отдельное подтверждение получения появится со следующим успешным запросом.</p>}{write&&<FreshnessForm value={d.freshness.settings} done={refresh}/>}</section>}
  <section data-ui="panel" className={`${own.panel} ${styles.instructions}`} aria-label="Как отправлять остатки" data-help-anchor><HelpHeading as="h2" help={{id:'settings-onec-stock.828848a6'}}>Как отправлять остатки из 1С</HelpHeading>
   <ol style={{margin:0,paddingLeft:20,listStyle:'decimal',display:'grid',gap:4}}>
    <li>Адрес: <code>POST {url}</code>, тело в JSON (UTF-8).</li>
    <li>Заголовки: <code>Content-Type: application/json</code> и <code>X-Integration-Key: &lt;ключ&gt;</code>.</li>
    <li>В одном запросе — все склады и все артикулы с остатком на дату <code>as_of</code>, до 20 000 строк. Поля строки: <code>warehouse</code> — склад, <code>code</code> — артикул (обязательно), <code>name</code> — наименование, <code>quantity</code> — конечный остаток, шт. (обязательно).</li>
    <li>Сначала отправьте с <code>&quot;dry_run&quot;: true</code> — система вернёт отчёт и ничего не запишет. Затем тот же запрос без <code>dry_run</code>.</li>
   </ol>
   <pre tabIndex={0} className={`fat-code-block ${styles.sample}`} role="region" aria-label="Пример запроса остатков из 1С">{EXAMPLE}</pre>
   <p>Ответ 200 — отчёт: <code>matched</code> (найдено товаров), <code>unmatched</code> (артикулов нет в справочнике), <code>changes</code> (у каких товаров меняется остаток: было → стало), <code>zeroed</code>, <code>warnings</code>, <code>unchanged</code>.</p>
   <ul style={{margin:0,paddingLeft:20,listStyle:'disc',display:'grid',gap:4}}>
    <li>Каждый запрос — полный снимок: товар, которого нет в новом снимке, получает остаток 0. Остаток товара — сумма по всем складам.</li>
    <li>Сопоставление — по артикулу и коду товара. Неизвестные артикулы сохраняются и сопоставятся, когда товар появится.</li>
    <li>Повтор того же снимка безопасен (<code>unchanged: true</code>). Снимок на дату раньше уже загруженного отклоняется (409).</li>
    <li>Ошибки: 401 — неверный ключ, 404 — ключ не выпущен или отозван, 409 — уже есть более поздний снимок, 422 — ошибка в данных (текст в поле <code>detail</code>). При ошибке ничего не записывается.</li>
   </ul>
   <p className="fat-muted">Без 1С остатки можно загрузить файлом «Ведомость по товарам на складах» на странице <Link className="fat-link" href="/supply/warehouse">Свой склад (1С)</Link>.</p>
  </section>
 </>;}

function FreshnessForm({value,done}:{value:FreshnessSettings;done:()=>void}){
 const [draft,setDraft]=useState(value);
 const save=useMutation({mutationFn:()=>api<FreshnessSettings>('/settings/onec-stock/freshness','PUT',draft),onSuccess:result=>{setDraft(result);done();}});
 return <GuardedForm draft={draft} clean={save.isSuccess} busy={save.isPending} error={save.error} reviewHref="/settings/onec" onSubmit={event=>{event.preventDefault();return save.mutateAsync();}}><p>По умолчанию ожидается полный снимок каждый день: предупреждение через 24 часа, задача ответственному через 48 часов. Проверяются и успешное получение, и дата остатков.</p><div className={styles.fields}><label>Предупреждать через, ч<input type="number" required min={1} max={720} value={draft.warning_hours} onChange={event=>{save.reset();setDraft({...draft,warning_hours:Number(event.target.value)});}}/></label><label>Создавать задачу через, ч<input type="number" required min={draft.warning_hours+1} max={1440} value={draft.task_hours} onChange={event=>{save.reset();setDraft({...draft,task_hours:Number(event.target.value)});}}/></label></div>{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||draft.task_hours<=draft.warning_hours}>Сохранить сроки</Button>{save.isSuccess&&<p role="status">Сроки сохранены</p>}</GuardedForm>;
}
