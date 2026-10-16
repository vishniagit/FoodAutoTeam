'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useEffect, useState} from 'react';
import {api} from '../lib/api';
import {User} from '../lib/types';

type Factor={weight:string;minimum:string;maximum:string};
type Config={version:number;source:string;factors:Record<string,Factor>};
type Part=Factor&{key:string;raw:string|null;normalized:string|null;contribution:string|null;clamped:boolean};
type Row={id:string;title:string;status:string;idea_version:number;score:string|null;known_contribution:string;complete:boolean;missing:string[];breakdown:Part[];rank:number|null};
type Report={config:Config;rows:Row[];source:string;formula:string;missing_policy:string};
const names:Record<string,string>={demand_growth:'Рост спроса',competition:'Привлекательность конкуренции',margin:'Маржинальность',fit:'Соответствие бренду',social:'Социальный интерес',season_risk:'Сезонный риск'};
const statuses:Record<string,string>={draft:'Черновик',committee:'На комитете',approved:'Одобрена',rejected:'Отклонена'};
const value=(s:string|null)=>s===null?'Нет оценки':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:6}).format(Number(s));

export function RadarWorkspace(props:Parameters<typeof RadarWorkspaceSession>[0]){
 const [session,setSession]=useState({user:props.user,key:0});
 if(session.user!==props.user)setSession({user:props.user,key:session.key+1});
 return <RadarWorkspaceSession key={session.key} {...props}/>;
}
function RadarWorkspaceSession({user,notify}:{user:User;notify?:(message:string)=>void}){
 const [revision,setRevision]=useState(0);
 return <RadarView key={revision} user={user} notify={notify} onRefresh={()=>setRevision(value=>value+1)}/>;
}
function RadarView({user,notify,onRefresh}:{user:User;notify?:(message:string)=>void;onRefresh:()=>void}){
 const [report,setReport]=useState<Report|null>(null),[draft,setDraft]=useState<Config|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[selected,setSelected]=useState<string|null>(null),[configure,setConfigure]=useState(false);
 const canConfigure=user.roles.some(role=>['head','admin','product_manager'].includes(role));
 useEffect(()=>{let current=true;api<Report>('/ideas/radar').then(r=>{if(current){setReport(r);setDraft(structuredClone(r.config));}}).catch(e=>{if(current)setError(e.message);});return()=>{current=false;};},[]);
 const selectedRow=report?.rows.find(row=>row.id===selected);
 async function save(){if(!draft)return;setBusy(true);setError('');try{await api('/ideas/radar/config','PUT',{version:draft.version,factors:draft.factors});setConfigure(false);onRefresh();notify?.('Настройка радара сохранена');}catch(e){setError(e instanceof Error?e.message:'Не удалось сохранить');}finally{setBusy(false);}}
 function change(key:string,field:keyof Factor,next:string){setDraft(old=>old?{...old,factors:{...old.factors,[key]:{...old.factors[key],[field]:next}}}:old);}
 return <div className="radar-workspace">
  <div className="radar-toolbar"><button className="fat-button fat-button-secondary secondary" onClick={onRefresh} disabled={busy}>Обновить радар</button>{canConfigure&&<button className="fat-button fat-button-secondary secondary" disabled={!report||busy} onClick={()=>{setConfigure(v=>!v);setDraft(report?structuredClone(report.config):null);}}>Настроить веса</button>}</div>
  {error&&<div className="error" role="alert">{error}</div>}
  {!report&&!error&&<p role="status">Загрузка радара…</p>}
  {report&&<>
   <p className="radar-note">{report.source}. Политика: {report.config.source==='default'?'базовая':'версия '+report.config.version}. Изменение весов пересчитывает только этот радар. Раздел «Идеи» показывает базовый балл; решения комитета и исходные оценки сохраняются.</p>
   {configure&&draft&&<section className="panel radar-config"><h2>Политика ранжирования</h2><p>Исходные оценки от 0 до 1. «Привлекательность конкуренции»: выше — лучше. Сезонный риск вычитает баллы. Границы задают масштаб, значения за ними ограничиваются до 0 или 1.</p><form onSubmit={e=>{e.preventDefault();void save();}}><div className="table-scroll"><AdaptiveTable><thead><tr><th>Фактор</th><th>Вес</th><th>Нижняя граница</th><th>Верхняя граница</th></tr></thead><tbody>{Object.entries(draft.factors).map(([key,factor])=><tr key={key}><td>{names[key]}</td>{(['weight','minimum','maximum'] as const).map(field=><td key={field}><input aria-label={names[key]+' · '+({weight:'Вес',minimum:'Нижняя граница',maximum:'Верхняя граница'}[field])} type="number" step="0.000001" min={field==='weight'?(key==='season_risk'?-100:0):0} max={field==='weight'?(key==='season_risk'?0:100):1} required value={factor[field]} disabled={busy} onChange={e=>change(key,field,e.target.value)}/></td>)}</tr>)}</tbody></AdaptiveTable></div><div className="radar-toolbar"><button className="fat-button fat-button-primary primary" disabled={busy}>Сохранить политику</button><button type="button" className="fat-button fat-button-secondary secondary" disabled={busy} onClick={()=>setConfigure(false)}>Отмена</button></div></form></section>}
   <section className="panel"><div className="panel-heading"><h2>Рейтинг идей</h2><span>{report.rows.length}</span></div><div className="table-scroll"><AdaptiveTable><thead><tr><th>Место</th><th>Идея</th><th>Статус</th><th>Балл</th><th>Данные</th><th>Расчёт</th></tr></thead><tbody>{report.rows.map(row=><tr key={row.id}><td>{row.rank??'—'}</td><td>{row.title}</td><td>{statuses[row.status]||row.status}</td><td>{row.score===null?'Не рассчитан':value(row.score)}</td><td>{row.complete?'6 / 6 оценок':(6-row.missing.length)+' / 6 · нужно заполнить'}</td><td><button className="fat-button fat-button-secondary secondary" onClick={()=>setSelected(row.id)}>Разобрать балл</button></td></tr>)}</tbody></AdaptiveTable></div>{!report.rows.length&&<div className="empty">Добавьте идею и ручные оценки в разделе «Идеи». Радар покажет вклад каждого фактора.</div>}</section>
   <p className="radar-note">{report.missing_policy}. При равных баллах идеи делят место. Формула: {report.formula}.</p>
   {selectedRow&&<section className="panel radar-breakdown"><div className="panel-heading"><h2>{selectedRow.title}: объяснение балла</h2><button className="fat-button fat-button-secondary secondary" onClick={()=>setSelected(null)}>Закрыть расчёт</button></div><p>{selectedRow.complete?'Итог: '+value(selectedRow.score):'Частичная сумма известных вкладов: '+value(selectedRow.known_contribution)+'; это не итоговый рейтинг.'}</p><div className="table-scroll"><AdaptiveTable><thead><tr><th>Фактор</th><th>Ручная оценка</th><th>Границы</th><th>Нормализовано</th><th>Вес</th><th>Вклад</th></tr></thead><tbody>{selectedRow.breakdown.map(part=><tr key={part.key}><td>{names[part.key]}</td><td>{value(part.raw)}</td><td>{value(part.minimum)} … {value(part.maximum)}</td><td>{value(part.normalized)}{part.clamped&&' · ограничено'}</td><td>{value(part.weight)}</td><td>{part.contribution===null?'Неизвестен':value(part.contribution)}</td></tr>)}</tbody></AdaptiveTable></div></section>}
  </>}
 </div>;
}

