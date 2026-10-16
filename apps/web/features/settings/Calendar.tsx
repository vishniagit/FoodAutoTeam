'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import own from './Calendar.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Override={date:string;working:boolean;reason:string};
type Settings={version:number;timezone:'UTC'|'Europe/Moscow';workweek:number[];start_minute:number;end_minute:number;overrides:Override[]};
type Preview={due_at:string;skipped_dates:string[]};
const DAYS=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];
/** Russian public holidays that fall on fixed dates; the yearly weekend transfers come by decree and are added by hand. */
export function holidays(year:number):Override[]{const d=(m:number,day:number)=>`${year}-${String(m).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
 return [...[1,2,3,4,5,6,8].map(n=>({date:d(1,n),working:false,reason:'Новогодние каникулы'})),{date:d(1,7),working:false,reason:'Рождество Христово'},{date:d(2,23),working:false,reason:'День защитника Отечества'},
  {date:d(3,8),working:false,reason:'Международный женский день'},{date:d(5,1),working:false,reason:'Праздник Весны и Труда'},{date:d(5,9),working:false,reason:'День Победы'},{date:d(6,12),working:false,reason:'День России'},{date:d(11,4),working:false,reason:'День народного единства'}];}
/** Adds days that are not there yet, keeping the existing ones, sorted by date. */
export function merge(current:Override[],added:Override[]){const have=new Set(current.map(o=>o.date));return [...current,...added.filter(o=>!have.has(o.date))].sort((a,b)=>a.date.localeCompare(b.date));}
/** Whether a day is worked: an exception wins over the week pattern (Monday is 0). */
export function working(day:string,s:{workweek:number[];overrides:Override[]}){const o=s.overrides.find(x=>x.date===day);if(o)return o.working;return s.workweek.includes((new Date(day+'T12:00:00').getDay()+6)%7);}
const hhmm=(m:number)=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
const minutes=(t:string)=>{const [h,m]=t.split(':').map(Number);return h*60+m;};
const iso=(d:Date)=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
/** Working days and hours of the team: task deadlines count only working time. */
export function BusinessCalendar(){const user=useSession(),client=useQueryClient();const [ok,setOk]=useState(false);
 const query=useQuery({queryKey:['business-calendar'],queryFn:()=>api<Settings>('/business-calendar')});
 const header=<EntityHeader title="Рабочий календарь" description="Рабочие дни и часы команды: сроки автоматических задач считаются только по рабочему времени"/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 return <>{header}<SectionTabs/><Editor key={query.data.version} saved={query.data} write={user.permissions.includes('team.write')} ok={ok} touched={()=>setOk(false)} done={async()=>{await client.invalidateQueries({queryKey:['business-calendar']});setOk(true);}}/></>;}
function Editor({saved,write,ok,touched,done}:{saved:Settings;write:boolean;ok:boolean;touched:()=>void;done:()=>Promise<void>}){
 const [v,setV]=useState<Settings>(saved);const [add,setAdd]=useState({date:'',working:false,reason:''});
 const changed=JSON.stringify(v)!==JSON.stringify(saved);
 const save=useMutation({mutationFn:()=>api<Settings>('/business-calendar','PUT',v),onSuccess:()=>done()});
 const preview=useQuery({queryKey:['calendar-preview',saved.version],enabled:saved.version>0,queryFn:()=>api<Preview>('/business-calendar/preview','POST',{start_at:new Date().toISOString(),work_minutes:480})});
 const year=new Date().getFullYear();const today=new Date();
 const months=[0,1].map(k=>{const first=new Date(today.getFullYear(),today.getMonth()+k,1);const days:string[]=[];for(let d=new Date(first);d.getMonth()===first.getMonth();d.setDate(d.getDate()+1))days.push(iso(d));return {title:first.toLocaleDateString('ru-RU',{month:'long',year:'numeric'}),offset:(first.getDay()+6)%7,days};});
 const set=(p:Partial<Settings>)=>{touched();setV({...v,...p});};
 return <>
  {saved.version===0?<p className={own.warn}>Календарь ещё не настроен: автоматические задачи получают срок «через сутки» без учёта выходных. Проверьте настройки ниже и сохраните.</p>
   :preview.data&&<p className={own.info}>Задача на один рабочий день (8 часов), поставленная сейчас, получит срок <b>{new Date(preview.data.due_at).toLocaleString('ru-RU',{weekday:'long',day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'})}</b>{preview.data.skipped_dates.length>0&&<> — пропустим нерабочие дни: {preview.data.skipped_dates.map(x=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'})).join(', ')}</>}.</p>}
  <section className={own.panel}><h2>Неделя и часы</h2>
   <div className={own.days} role="group" aria-label="Рабочие дни">{DAYS.map((d,i)=><label key={d} className={own.day}><input type="checkbox" disabled={!write} checked={v.workweek.includes(i)} onChange={e=>set({workweek:e.target.checked?[...v.workweek,i].sort():v.workweek.filter(x=>x!==i)})}/>{d}</label>)}</div>
   <div className={own.row}><label>Начало<input type="time" disabled={!write} value={hhmm(v.start_minute)} onChange={e=>set({start_minute:minutes(e.target.value)})}/></label>
    <label>Конец<input type="time" disabled={!write} value={hhmm(v.end_minute===1440?1439:v.end_minute)} onChange={e=>set({end_minute:minutes(e.target.value)})}/></label>
    <label>Часовой пояс<select disabled={!write} value={v.timezone} onChange={e=>set({timezone:e.target.value as Settings['timezone']})}><option value="Europe/Moscow">Москва</option><option value="UTC">UTC</option></select></label></div>
   {v.end_minute<=v.start_minute&&<p className={own.warn}>Конец рабочего дня должен быть позже начала.</p>}</section>
  <section className={own.panel}><h2>Праздники и перенесённые дни · {v.overrides.length}</h2>
   {write&&<div className={own.row}><Button variant="secondary" onClick={()=>set({overrides:merge(v.overrides,holidays(year))})}>Праздники России {year}</Button><Button variant="secondary" onClick={()=>set({overrides:merge(v.overrides,holidays(year+1))})}>Праздники России {year+1}</Button></div>}
   <p className="fat-muted">Переносы выходных каждый год свои — добавьте их по постановлению правительства: рабочую субботу как рабочий день, перенесённый выходной как нерабочий.</p>
   {v.overrides.length>0&&<ul className={own.list}>{v.overrides.map(o=><li key={o.date}><span>{new Date(o.date+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric',weekday:'short'})}</span><Badge tone={o.working?'warning':'neutral'}>{o.working?'Рабочий':'Выходной'}</Badge><span className={own.reason}>{o.reason}</span>
    {write&&<button type="button" className={"fat-icon-button fat-icon-button-danger "+(own.remove)} aria-label={'Убрать '+o.date} onClick={()=>set({overrides:v.overrides.filter(x=>x.date!==o.date)})}>×</button>}</li>)}</ul>}
   {write&&<form className={own.row} onSubmit={e=>{e.preventDefault();if(add.date&&add.reason.trim()){set({overrides:merge(v.overrides.filter(x=>x.date!==add.date),[{...add,reason:add.reason.trim()}])});setAdd({date:'',working:false,reason:''});}}}>
    <label>Дата<input type="date" value={add.date} onChange={e=>setAdd({...add,date:e.target.value})} required/></label>
    <label>День<select value={add.working?'1':'0'} onChange={e=>setAdd({...add,working:e.target.value==='1'})}><option value="0">Выходной</option><option value="1">Рабочий</option></select></label>
    <label>Почему<input value={add.reason} onChange={e=>setAdd({...add,reason:e.target.value})} required maxLength={500} placeholder="Например: перенос с 3 ноября"/></label><Button type="submit" variant="secondary">Добавить</Button></form>}</section>
  <section className={own.panel}><h2>Ближайшие месяцы</h2><div className={own.months}>{months.map(m=><div key={m.title}><h3>{m.title}</h3><ol className={own.grid}>{DAYS.map(d=><li key={d} className={own.head}>{d}</li>)}{Array.from({length:m.offset},(_,i)=><li key={'e'+i}/>)}
   {m.days.map(d=>{const w=working(d,v);const o=v.overrides.find(x=>x.date===d);return <li key={d} data-off={!w} data-today={d===iso(today)} title={o?.reason}>{Number(d.slice(8))}</li>;})}</ol></div>)}</div>
   <p className="fat-muted">Серым — нерабочие дни. Наведите на день, чтобы увидеть причину исключения.</p></section>
  {write&&<div className={own.row}>{save.error&&<ErrorState error={save.error}/>}<Button disabled={!changed||save.isPending||v.end_minute<=v.start_minute||!v.workweek.length} onClick={()=>save.mutate()}>Сохранить календарь</Button>{changed&&<Button variant="secondary" onClick={()=>setV(saved)}>Отменить изменения</Button>}{ok&&!changed&&<span className={own.ok} role="status">Календарь сохранён</span>}</div>}
 </>;}
