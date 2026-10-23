'use client';
import {Dialog} from './Dialog';
import {AdaptiveTable} from './AdaptiveTable';
import {useEffect,useState} from 'react';
import {api} from '../lib/api';
import type {User} from '../lib/types';
import {Select} from '../ui';
import {ContextHelp,HelpHeading} from '../ui/ContextHelp';

type Lot={id:string;sku_id:string;sku_code:string;sku_name:string;lot:string;remaining:number;expires_on:string;expired:boolean;quarantined:boolean;quarantine_reason:string;version:number};
const calendar=(value:string)=>new Date(value+'T12:00:00').toLocaleDateString('ru-RU');

export function QuarantineWorkspace(props:Parameters<typeof QuarantineWorkspaceSession>[0]){
 const [session,setSession]=useState({user:props.user,key:0});
 if(session.user!==props.user)setSession({user:props.user,key:session.key+1});
 return <QuarantineWorkspaceSession key={session.key} {...props}/>;
}
function QuarantineWorkspaceSession({user,onChange,notify}:{user:User;onChange:()=>void;notify:(text:string)=>void}){
 const [lots,setLots]=useState<Lot[]>([]),[filter,setFilter]=useState('quarantine'),[loading,setLoading]=useState(true),[error,setError]=useState(''),[busy,setBusy]=useState(false),[selected,setSelected]=useState<Lot|null>(null),[reason,setReason]=useState('');
 const canWrite=user.permissions.includes('procurement.write');
 const load=async()=>{setLoading(true);try{setLots(await api<Lot[]>('/inventory/quarantine'));setError('');}catch(e){setError(e instanceof Error?e.message:'Не удалось загрузить партии');}finally{setLoading(false);}};
 useEffect(()=>{let active=true;api<Lot[]>('/inventory/quarantine').then(value=>{if(active)setLots(value);}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[]);
 const save=async()=>{if(!selected)return;setBusy(true);setError('');try{await api('/inventory/lots/'+selected.id+'/quarantine','PUT',{version:selected.version,active:!selected.quarantined,reason:reason.trim()});notify(selected.quarantined?'Карантин партии снят':'Партия помещена в карантин');setSelected(null);await load();onChange();}catch(e){setError(e instanceof Error?e.message:'Не удалось изменить карантин');}finally{setBusy(false);}};
 const rows=lots.filter(row=>filter==='all'||row.quarantined);
 return <div className="quarantine-workspace">
  <div className="quarantine-toolbar"><Select label="Партии" value={filter} onChange={e=>setFilter(e.target.value)}><option value="quarantine">В карантине</option><option value="all">Все партии</option></Select><button className="fat-button fat-button-secondary secondary" disabled={loading||busy} onClick={()=>void load()}>Обновить</button></div>
  <p className="quarantine-note">Карантин блокирует распределение и выдачу партии по FEFO. Физический остаток сохраняется. Списание и утилизация требуют отдельного решения. Истёкшую партию вернуть в доступный запас нельзя.</p>
  {error&&<div className="error" role="alert">{error}</div>}
  {loading?<p role="status">Загрузка партий…</p>:<section className="panel"><div className="panel-heading"><HelpHeading as="h2" help={{id:'quarantine-workspace.f6e821c6'}}>Контроль качества партий</HelpHeading><span>{rows.length}</span></div><div className="table-scroll"><AdaptiveTable><thead><tr><th>Товар / партия<ContextHelp help={{id:'quarantine-workspace.001b264b'}}/></th><th>Остаток<ContextHelp help={{id:'quarantine-workspace.c13a87fc'}}/></th><th>Годен до<ContextHelp help={{id:'quarantine-workspace.61da98ba'}}/></th><th>Состояние<ContextHelp help={{id:'quarantine-workspace.81e4bb36'}}/></th><th>Причина последнего решения<ContextHelp help={{id:'quarantine-workspace.5f4d4f67'}}/></th><th>Действия<ContextHelp help={{id:'quarantine-workspace.9978ac34'}}/></th></tr></thead><tbody>{rows.map(row=><tr key={row.id}><td>{row.sku_name}<small>{row.sku_code} · {row.lot}</small></td><td>{row.remaining} ед.</td><td>{calendar(row.expires_on)}</td><td><span className={row.quarantined?'quarantine-alert':'quarantine-clear'}>{row.quarantined?'Карантин':'Без карантина'}</span>{row.expired&&<small className="quarantine-alert">Срок истёк</small>}</td><td className="quarantine-reason">{row.quarantine_reason||'—'}</td><td>{canWrite&&<button className="fat-button fat-button-secondary secondary" disabled={busy||(row.quarantined&&row.expired)} onClick={()=>{setSelected(row);setReason('');setError('');}}>{row.quarantined?'Снять карантин':'В карантин'}</button>}{row.quarantined&&row.expired&&<small>Снятие запрещено</small>}</td></tr>)}</tbody></AdaptiveTable></div>{!rows.length&&<div className="empty">{filter==='quarantine'?'Партий в карантине нет':'Партий пока нет'}</div>}</section>}
  {selected&&<Dialog busy={busy} title={selected.quarantined?'Снять карантин':'Поместить в карантин'} onClose={()=>setSelected(null)}><p>{selected.sku_name} · {selected.lot} · {selected.remaining} ед.</p><form onSubmit={e=>{e.preventDefault();void save();}}><label>Причина решения<textarea value={reason} onChange={e=>setReason(e.target.value)} required minLength={3} maxLength={2000} rows={4}/></label><p className="quarantine-note">{selected.quarantined?'Незавершённая задача проверки будет закрыта. Остаток не меняется.':'Закупщику создаётся задача проверки качества. Остаток не меняется.'}</p>{error&&<div className="error" role="alert">{error}</div>}<div className="modal-actions"><button type="button" className="fat-button fat-button-secondary secondary" disabled={busy} onClick={()=>setSelected(null)}>Отмена</button><button className="fat-button fat-button-primary primary" disabled={busy||reason.trim().length<3}>{busy?'Сохранение…':'Сохранить решение'}</button></div></form></Dialog>}
 </div>;
}
