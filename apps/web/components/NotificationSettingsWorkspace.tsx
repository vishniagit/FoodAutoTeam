'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {date,roleNames,User} from '../lib/types';
import {Select} from '../ui';
import {HelpHeading} from '../ui/ContextHelp';

type Settings={version:number;enabled:boolean;kinds:string[];timezone:'Europe/Moscow'|'UTC';quiet_start:number|null;quiet_end:number|null};
type Counts={unresolved:number;unread:number};
type Digest={as_of:string;days:number;recent_count:number;quiet_now:boolean;settings:Settings;summary:Counts&{highlighted_unread:number};by_kind:(Counts&{kind:string})[];by_role:(Counts&{role:string})[];rows:{id:string;kind:string;role:string;title:string;event_count:number;created_at:string;read_at:string|null;mandatory:boolean;highlighted:boolean}[];truncated:boolean};
const names:Record<string,string>={'approval.waiting':'Ожидание согласования','approval.result':'Результаты согласований','task.halfway':'Половина срока задачи','task.overdue':'Просрочки задач','task.escalation':'Эскалации руководителю','event':'События команды'};
const time=(minute:number|null)=>minute===null?'':`${String(Math.floor(minute/60)).padStart(2,'0')}:${String(minute%60).padStart(2,'0')}`;
const minute=(value:string)=>value?Number(value.slice(0,2))*60+Number(value.slice(3)):null;

export function NotificationSettingsWorkspace(props:{user:User;onRead?:()=>void;navigate?:(page:string)=>void}){const [days,setDays]=useState(30);return <NotificationSettingsWorkspaceSession key={JSON.stringify(props.user)+'|'+days} {...props} days={days} setDays={setDays}/>;}
function NotificationSettingsWorkspaceSession({onRead,navigate,days,setDays}:{user:User;onRead?:()=>void;navigate?:(page:string)=>void;days:number;setDays:(value:number)=>void}){
 const requestRef=useRef(0);
  const [report,setReport]=useState<Digest|null>(null),[draft,setDraft]=useState<Settings|null>(null),[error,setError]=useState(''),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
  const load=useCallback(async(reset=false)=>{const request=++requestRef.current;const data=await api<Digest>(`/notification-settings/digest?days=${days}`);if(request!==requestRef.current)return;setReport(data);if(reset)setDraft(data.settings);},[days]);
  useEffect(()=>{let active=true;const requests=requestRef;const request=++requests.current;api<Digest>(`/notification-settings/digest?days=${days}`).then(data=>{if(active&&request===requestRef.current){setReport(data);setDraft(data.settings);}}).catch(e=>{if(active&&request===requestRef.current)setError(e.message);});return()=>{active=false;requests.current++;};},[days]);
  async function save(){if(!draft)return;setBusy(true);setError('');setMessage('');try{const saved=await api<Settings>('/notification-settings','PUT',draft);setDraft(saved);await load();setMessage('Личные настройки сохранены');}catch(e){setError(e instanceof Error?e.message:'Ошибка');}finally{setBusy(false);}}
  async function read(id:string){setBusy(true);setError('');try{await api(`/notifications/${id}/read`,'POST');await load();onRead?.();}catch(e){setError(e instanceof Error?e.message:'Ошибка');}finally{setBusy(false);}}
  return <div className="notification-settings-workspace">{error&&<div className="error" role="alert">{error}</div>}{message&&<p role="status">{message}</p>}
    <div className="section-toolbar"><p>Личная сводка внутренних уведомлений</p><button className="fat-button fat-button-secondary secondary" disabled={busy} onClick={()=>{setError('');load(true).catch(e=>setError(e.message));}}>Обновить</button></div>
    {!report||!draft?<section className="panel"><p>Загрузка сводки…</p></section>:<>
      <div className="notification-summary-grid">
        <section className="panel"><small>Нерешённые</small><strong>{report.summary.unresolved}</strong></section>
        <section className="panel"><small>Не прочитаны ролью</small><strong>{report.summary.unread}</strong></section>
        <section className="panel"><small>Выделены в сводке</small><strong>{report.summary.highlighted_unread}</strong></section>
      </div>
      <div className="notification-preference-grid"><section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'notification-settings-workspace.b3b20a8a'}}>Мои настройки</HelpHeading><span className="tag gray">Версия {draft.version}</span></div>
        <form className="notification-preference-form" onSubmit={e=>{e.preventDefault();save();}}>
          <label className="notification-checkbox"><input type="checkbox" checked={draft.enabled} onChange={e=>setDraft({...draft,enabled:e.target.checked})}/>Выделять обычные уведомления</label>
          <fieldset><legend>Категории для выделения</legend>{Object.entries(names).map(([kind,label])=><label className="notification-checkbox" key={kind}><input type="checkbox" checked={draft.kinds.includes(kind)} onChange={e=>setDraft({...draft,kinds:e.target.checked?[...draft.kinds,kind]:draft.kinds.filter(k=>k!==kind)})}/>{label}</label>)}</fieldset>
          <Select label="Часовой пояс" value={draft.timezone} onChange={e=>setDraft({...draft,timezone:e.target.value as Settings['timezone']})}><option value="Europe/Moscow">Москва · UTC+3</option><option value="UTC">UTC</option></Select>
          <div className="notification-time-pair"><label>Тихое время с<input type="time" value={time(draft.quiet_start)} onInput={e=>setDraft({...draft,quiet_start:minute(e.currentTarget.value)})}/></label><label>До<input type="time" value={time(draft.quiet_end)} onInput={e=>setDraft({...draft,quiet_end:minute(e.currentTarget.value)})}/></label></div>
          <button type="button" className="fat-button fat-button-secondary secondary" onClick={()=>setDraft({...draft,quiet_start:null,quiet_end:null})}>Убрать тихое время</button>
          <p className="panel-note">Укажите обе границы. Интервал может переходить через полночь; конец не входит в него.</p>
          <button className="fat-button fat-button-primary primary" disabled={busy}>{busy?'Сохранение…':'Сохранить настройки'}</button>
        </form></section>
        <section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'notification-settings-workspace.3bb1885b'}}>Категории и роли</HelpHeading><span className={'tag '+(report.quiet_now?'gray':'green')}>{report.quiet_now?'Тихое время':'Обычное выделение'}</span></div>
          <div className="notification-counts">{report.by_kind.map(group=><div key={group.kind}><span>{names[group.kind]||group.kind}</span><strong>{group.unread} / {group.unresolved}</strong></div>)}</div>
          <p className="panel-note">Не прочитаны / нерешённые</p>
          <div className="notification-counts">{report.by_role.map(group=><div key={group.role}><span>{roleNames[group.role]||group.role}</span><strong>{group.unread} / {group.unresolved}</strong></div>)}</div>
          <Select label="Недавние события за" value={days} onChange={e=>setDays(Number(e.target.value))}><option value={7}>7 дней</option><option value={30}>30 дней</option><option value={90}>90 дней</option></Select>
          <p>{report.recent_count} уведомлений за выбранный период</p><small>Старые нерешённые уведомления остаются в сводке независимо от периода.</small>
        </section></div>
      <section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'notification-settings-workspace.d5481815'}}>Нерешённые уведомления</HelpHeading><small>Сводка на {date(report.as_of)}</small></div>
        <div className="notification-digest-list">{report.rows.map(row=><article key={row.id} className={row.highlighted?'highlighted':''}><div><strong>{row.title}</strong>{row.event_count>1&&<span className="tag gray">×{row.event_count}</span>}<small>{roleNames[row.role]||row.role} · {names[row.kind]||row.kind} · {date(row.created_at)}</small><span className={'tag '+(row.mandatory?'orange':'gray')}>{row.mandatory?'Обязательное':row.highlighted?'Выделено':'Без выделения'}</span>{row.read_at&&<span className="tag gray">Прочитано ролью</span>}</div><div className="notification-actions">{navigate&&<button className="fat-button fat-button-secondary" onClick={()=>navigate(row.kind.startsWith('approval.')?'approvals':'tasks')}>Открыть</button>}{!row.read_at&&<button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>read(row.id)}>Прочитано</button>}</div></article>)}{!report.rows.length&&<div className="empty">Нет нерешённых уведомлений</div>}</div>
        {report.truncated&&<p className="panel-note">Показаны последние 100 нерешённых уведомлений. Счётчики учитывают все доступные записи.</p>}
      </section>
      <p className="panel-note">Настройки изменяют выделение только в этой сводке. Все записи остаются доступными. Согласования, эскалации и новые категории безопасности всегда выделяются, пока не прочитаны. Отметка «Прочитано» общая для команды роли. Тихое время не откладывает доставку; push и внешние каналы пока не подключены.</p>
    </>}
  </div>;
}
