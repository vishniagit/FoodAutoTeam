'use client';
import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Button,ErrorState,Skeleton} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {monthName} from './pnl';
import s from './PnlSheet.module.css';
type Change={month:string;code:string;label:string;before:unknown;after:unknown;before_amount:string|null;after_amount:string|null};
type Item={id:string;request_key:string;actor:string;created_at:string;reason:string;mode:'actual'|'budget'|'forecast';months:{month:string;mode:string;version:number;changed_cells:number}[];changed_cells:number;changes:Change[]};
type History={items:Item[];count?:number;offset?:number;has_more?:boolean};
const mode=(value:unknown)=>{if(!value||typeof value!=='object')return '';const row=value as Record<string,unknown>;return row.mode==='auto'?'Из системы':row.mode==='add'?'Поправка к источнику':row.mode==='replace'?'Ручной итог':''};
const details=(value:unknown)=>{if(!value||typeof value!=='object')return 'Без ручного основания';const row=value as Record<string,unknown>,parts:string[]=[];if(typeof row.source_note==='string'&&row.source_note.trim())parts.push('Основание: '+row.source_note);if(typeof row.verified==='boolean')parts.push(row.verified?'Проверено':'Не подтверждено');if(row.effect==='detail')parts.push('В том числе — уже учтено');if(row.effect==='additional')parts.push('Дополнительная сумма');if(row.allocation&&typeof row.allocation==='object')parts.push('По площадкам: '+Object.entries(row.allocation as Record<string,string>).map(([key,amount])=>key+' — '+helpMoney(amount)).join(', '));return parts.join(' · ')||'Без ручного основания'};
export function PnlSheetHistory({since,until,revision}:{since:string;until:string;revision:string}){
 const [open,setOpen]=useState(false),[seenRevision,setSeenRevision]=useState(revision),[offset,setOffset]=useState(0),[previous,setPrevious]=useState<number[]>([]),query=useQuery({queryKey:['pnl-sheet-history',since,until,revision,offset],enabled:open,refetchOnWindowFocus:false,queryFn:()=>api<History>('/pnl-sheet/history?since='+since+'&until='+until+'&offset='+offset)});
 if(seenRevision!==revision){setSeenRevision(revision);setOffset(0);setPrevious([])}
 return <><Button type="button" variant="secondary" onClick={()=>setOpen(true)}>История изменений таблицы</Button><GuardedDialog open={open} title="История изменений таблицы" side onOpenChange={setOpen}><div className={s.inspector}>
  <p className={s.muted}>Кто изменил суммы, когда, по какой причине и какие значения были до сохранения.</p>
  {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:!query.data?.items.length?<p>Сохранённых изменений за выбранные месяцы пока нет.</p>:query.data.items.map(item=><article key={item.id} className={s.category}><h3>{item.actor}</h3><p>{new Intl.DateTimeFormat('ru-RU',{dateStyle:'short',timeStyle:'short',timeZone:'Europe/Moscow'}).format(new Date(item.created_at))} · {item.mode==='actual'?'Факт':item.mode==='budget'?'План':'Прогноз'} · {item.changed_cells} ячеек</p><p>{item.reason}</p><ul>{(item.changes??[]).map((change,index)=><li key={change.month+change.code+index}><strong>{change.label} · {monthName(change.month)}</strong><p>Было: {change.before_amount==null?'Не заполнено':helpMoney(change.before_amount)} {mode(change.before)}</p><p>Стало: {change.after_amount==null?'Не заполнено':helpMoney(change.after_amount)} {mode(change.after)}</p>{item.mode==='actual'&&<details><summary>Основания и распределение</summary><p>Было: {details(change.before)}</p><p>Стало: {details(change.after)}</p></details>}</li>)}</ul><small>Версии месяцев: {item.months.map(month=>month.month+' · '+month.version).join(', ')}</small></article>)}
  <div className={s.actions}>{offset>0&&<Button type="button" variant="secondary" onClick={()=>{setOffset(previous.at(-1)??0);setPrevious(current=>current.slice(0,-1))}}>Предыдущие изменения</Button>}{query.data?.has_more&&<Button type="button" variant="secondary" onClick={()=>{setPrevious(current=>[...current,offset]);setOffset(offset+(query.data?.items.length??100))}}>Следующие изменения</Button>}</div>
 </div></GuardedDialog></>;
}
