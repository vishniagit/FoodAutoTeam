'use client';
import {useState} from 'react';
import {Clock3} from 'lucide-react';
import {api} from '../lib/api';
import {Rule,date} from '../lib/types';
import {Select} from '../ui';

export function Schedule({rule,refresh,notify}:{rule:Rule;refresh:()=>Promise<void>;notify:(text:string)=>void}){
  const [minutes,setMinutes]=useState(rule.schedule_minutes),[busy,setBusy]=useState(false),[error,setError]=useState('');
  return <div className="schedule-section"><div className="schedule-heading"><Clock3 size={18}/><div><strong>Запуск по расписанию</strong><p>Планировщик работает отдельно от открытой вкладки</p></div></div><form onSubmit={async e=>{e.preventDefault();setBusy(true);setError('');try{await api('/automation/'+rule.id,'PUT',{enabled:rule.enabled,threshold:rule.threshold,schedule_minutes:minutes});await refresh();notify(minutes?'Расписание включено. Первый запуск будет выполнен планировщиком.':'Расписание выключено');}catch(err){setError(err instanceof Error?err.message:'Ошибка');}finally{setBusy(false);}}}><Select label="Интервал" aria-label="Интервал автоматизации" value={minutes} onChange={e=>setMinutes(Number(e.target.value))}>{[[0,'Только вручную'],[1,'Каждую минуту'],[5,'Каждые 5 минут'],[15,'Каждые 15 минут'],[60,'Каждый час'],[360,'Каждые 6 часов'],[1440,'Каждые 24 часа'],[10080,'Каждые 7 дней']].map(([v,name])=><option key={v} value={v}>{name}</option>)}</Select><button className="fat-button fat-button-secondary secondary" disabled={busy}>Сохранить расписание</button></form><div className="schedule-details"><span>Последний запуск<strong>{rule.last_run_at?date(rule.last_run_at):'Ещё не запускалось'}</strong></span><span>Следующая проверка<strong>{rule.enabled&&rule.next_run_at?date(rule.next_run_at):'Расписание не активно'}</strong></span><span>Результат<strong>{rule.last_result?`Создано ${rule.last_result.created} · закрыто ${rule.last_result.closed}`:'Нет данных'}</strong></span></div>{error&&<div className="error" role="alert">{error}</div>}</div>;
}
