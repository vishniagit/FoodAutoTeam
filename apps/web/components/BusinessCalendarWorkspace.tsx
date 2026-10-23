'use client';
import {useEffect,useState} from 'react';
import {api} from '../lib/api';
import {User,date} from '../lib/types';
import {Select} from '../ui';
import {HelpHeading} from '../ui/ContextHelp';

type Settings={version:number;timezone:'UTC'|'Europe/Moscow';workweek:number[];start_minute:number;end_minute:number;overrides:{date:string;working:boolean;reason:string}[]};
type Result={due_at:string;work_minutes:number;elapsed_minutes:number;skipped_dates:string[];calendar_version:number;timezone:string};
const dayNames=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];
const clock=(value:number)=>`${String(Math.floor(value/60)).padStart(2,'0')}:${String(value%60).padStart(2,'0')}`;
const minutes=(value:string)=>Number(value.slice(0,2))*60+Number(value.slice(3));

type BusinessCalendarWorkspaceProps={user:User};
export function BusinessCalendarWorkspace(props:BusinessCalendarWorkspaceProps){
 const resource='';
 const [session,setSession]=useState({user:props.user,resource,key:0});
 if(session.user!==props.user||session.resource!==resource)setSession({user:props.user,resource,key:session.key+1});
 return <BusinessCalendarWorkspaceSession key={session.key} {...props}/>;
}
function BusinessCalendarWorkspaceSession({user}:BusinessCalendarWorkspaceProps){
  const [draft,setDraft]=useState<Settings|null>(null),[error,setError]=useState(''),[message,setMessage]=useState(''),[busy,setBusy]=useState(false),[result,setResult]=useState<Result|null>(null);
  const [overrideDate,setOverrideDate]=useState(''),[overrideWorking,setOverrideWorking]=useState(false),[reason,setReason]=useState('');
  const [startAt,setStartAt]=useState(()=>new Date().toISOString().slice(0,16)),[duration,setDuration]=useState(480);
  const editable=user.roles.some(role=>role==='head'||role==='admin');
  useEffect(()=>{let active=true;api<Settings>('/business-calendar').then(value=>{if(active)setDraft(value);}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[]);
  async function load(){setDraft(await api<Settings>('/business-calendar'));setResult(null);}
  async function save(){if(!draft)return;setBusy(true);setError('');setMessage('');try{setDraft(await api<Settings>('/business-calendar','PUT',draft));setResult(null);setMessage('Календарь сохранён. Существующие сроки задач не изменены.');}catch(e){setError(e instanceof Error?e.message:'Ошибка');}finally{setBusy(false);}}
  async function preview(){setBusy(true);setError('');setResult(null);try{setResult(await api<Result>('/business-calendar/preview','POST',{start_at:`${startAt}:00Z`,work_minutes:duration}));}catch(e){setError(e instanceof Error?e.message:'Ошибка');}finally{setBusy(false);}}
  function addOverride(){if(!draft||!overrideDate||!reason.trim())return;setDraft({...draft,overrides:[...draft.overrides.filter(day=>day.date!==overrideDate),{date:overrideDate,working:overrideWorking,reason:reason.trim()}].sort((a,b)=>a.date.localeCompare(b.date))});setReason('');}
  return <div className="business-calendar-workspace">{error&&<div className="error" role="alert">{error}</div>}{message&&<p role="status">{message}</p>}
    <div className="section-toolbar"><p>Рабочее время команды</p><button className="fat-button fat-button-secondary secondary" disabled={busy} onClick={()=>{setError('');load().catch(e=>setError(e.message));}}>Обновить календарь</button></div>
    {!draft?<section className="panel">Загрузка календаря…</section>:<>
      <p className="panel-note">Внутренний календарь заполняется вручную: праздничные даты и переносы добавляет команда. Автоматическая загрузка производственного календаря будет реализована на этапе интеграций.</p>
      <div className="calendar-grid"><section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'business-calendar-workspace.f04bd0a0'}}>Расписание</HelpHeading><span className="tag gray">{draft.version?`Версия ${draft.version}`:'По умолчанию'}</span></div>
        <form className="calendar-form" onSubmit={e=>{e.preventDefault();save();}}>
          <fieldset disabled={!editable||busy}><legend>Рабочая неделя</legend><div className="calendar-week">{dayNames.map((label,day)=><label key={day}><input type="checkbox" checked={draft.workweek.includes(day)} onChange={e=>setDraft({...draft,workweek:e.target.checked?[...draft.workweek,day]:draft.workweek.filter(value=>value!==day)})}/>{label}</label>)}</div></fieldset>
          <Select label="Часовой пояс календаря" disabled={!editable||busy} value={draft.timezone} onChange={e=>setDraft({...draft,timezone:e.target.value as Settings['timezone']})}><option value="Europe/Moscow">Москва · UTC+3</option><option value="UTC">UTC</option></Select>
          <div className="calendar-pair"><label>Начало рабочего дня<input type="time" disabled={!editable||busy} value={clock(draft.start_minute)} onInput={e=>setDraft({...draft,start_minute:minutes(e.currentTarget.value)})}/></label><label>Конец рабочего дня<input type="time" disabled={!editable||busy||draft.end_minute===1440} value={draft.end_minute===1440?'23:59':clock(draft.end_minute)} onInput={e=>setDraft({...draft,end_minute:minutes(e.currentTarget.value)})}/></label></div>
          <label className="calendar-check"><input type="checkbox" disabled={!editable||busy} checked={draft.end_minute===1440} onChange={e=>setDraft({...draft,end_minute:e.target.checked?1440:1080})}/>Работать до полуночи (24:00)</label>
          <small>Один интервал в сутки, без ночных смен и перерывов. Время окончания не входит в следующий интервал.</small>
          {editable?<button className="fat-button fat-button-primary primary" disabled={busy}>Сохранить календарь</button>:<p>Изменение доступно руководителю и администратору.</p>}
        </form></section>
        <section className="panel" data-help-anchor><HelpHeading as="h2" help={{id:'business-calendar-workspace.3fbf92c4'}}>Предпросмотр срока SLA</HelpHeading><form className="calendar-form" onSubmit={e=>{e.preventDefault();preview();}}>
          <label>Начало расчёта · UTC<input type="datetime-local" required value={startAt} onInput={e=>setStartAt(e.currentTarget.value)}/></label>
          <label>Рабочих минут<input type="number" required min={1} max={100000} step={1} value={duration} onChange={e=>setDuration(Number(e.target.value))}/></label>
          <button className="fat-button fat-button-primary primary" disabled={busy}>Рассчитать срок</button>
          <small>Используется сохранённый календарь. Несохранённые изменения слева не учитываются. Горизонт расчёта — 366 дней.</small>
        </form>{result&&<div className="calendar-result" role="status"><strong>Срок: {date(result.due_at)}</strong><code>{result.due_at}</code><p>{result.work_minutes} рабочих минут · {Math.round(result.elapsed_minutes)} календарных минут</p><p>Календарь: {result.calendar_version?`версия ${result.calendar_version}`:'по умолчанию'} · {result.timezone}</p><p>Пропущено нерабочих дней: {result.skipped_dates.length}</p>{result.skipped_dates.length>0&&<details><summary>Нерабочие даты</summary><p>{result.skipped_dates.join(', ')}</p></details>}</div>}</section></div>
      <section className="panel" data-help-anchor><HelpHeading as="h2" help={{id:'business-calendar-workspace.018e1d96'}}>Исключения по датам</HelpHeading>{editable&&<div className="calendar-override-form"><label>Дата исключения<input type="date" value={overrideDate} onInput={e=>setOverrideDate(e.currentTarget.value)}/></label><Select label="Режим дня" value={overrideWorking?'working':'off'} onChange={e=>setOverrideWorking(e.target.value==='working')}><option value="off">Нерабочий</option><option value="working">Рабочий</option></Select><label>Причина исключения<input maxLength={500} value={reason} onChange={e=>setReason(e.target.value)} placeholder="Например, перенос рабочего дня"/></label><button className="fat-button fat-button-secondary secondary" disabled={busy||!overrideDate||!reason.trim()||draft.overrides.length>=366} onClick={addOverride}>Добавить в черновик</button></div>}
        <div className="calendar-overrides">{draft.overrides.map(day=><article key={day.date}><div><strong>{day.date}</strong><span className={'tag '+(day.working?'green':'gray')}>{day.working?'Рабочий':'Нерабочий'}</span><p>{day.reason}</p></div>{editable&&<button className="fat-button fat-button-secondary secondary" disabled={busy} onClick={()=>setDraft({...draft,overrides:draft.overrides.filter(item=>item.date!==day.date)})}>Вернуть расписание недели</button>}</article>)}{!draft.overrides.length&&<div className="empty">Исключений нет: действует рабочая неделя</div>}</div>
        <small>Добавление и возврат расписания вступают в силу после «Сохранить календарь». В истории аудита остаются предыдущие настройки.</small>
      </section>
      <p className="panel-note">Предпросмотр не создаёт задач и не меняет существующие due_at. Напоминания по действующим задачам продолжают использовать их сохранённые сроки. Автоматический пересчёт старых задач, ежегодный официальный календарь и уведомление при половине SLA — отдельные пункты плана.</p>
    </>}
  </div>;
}
