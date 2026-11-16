import type {Editable} from './TaskEdit';
import type {Checkable} from './TaskChecklist';
import {timestamp} from '../../lib/format';
import {compareDeadlines,taskDeadline,undatedLast} from '../../lib/taskDeadline';
export type Bucket='overdue'|'today'|'week'|'later';
export type Item={id:string;title:string;status:string;status_name:string;priority:string;role:string;role_name:string;source:string;source_name:string;automatic:boolean;
 due_at:string|null;created_at:string;bucket:Bucket|null;overdue_days:number;product:{id:string;name:string;code:string}|null;href:string|null;link_label:string|null;
 assignee_name:string|null;version:number;can_update:boolean;next:string|null;closed_at?:string;closed_how?:string|null;progress?:{total:number;done:number;next:string|null}};
export type Count={key:string;name:string;count:number};
export type Queue={total?:number;items:Item[];closed:boolean;more:boolean;closed_days:number;buckets:Record<Bucket,number>;roles:Count[];sources:Count[]};
export type Context={facts:{label:string;value:string}[];quote:string|null;title:string|null;lines:string[]};
export type Related={id:string;title:string;source_name:string;role_name:string;bucket:Bucket|null;overdue_days:number;due_at:string|null;status_name:string};
export type SignalGroup={title:string;week?:string;items:{ref:string;label:string;href:string;observed?:boolean}[]};
export type ChatOrigin={chat_title:string;author:string;message_text:string;message_version:number;sent_at:string;href:string|null;files:{id:string;file_name:string;href:string}[]};
export type Detail=Item&Editable&Checkable&{chat_origin?:ChatOrigin;signal_group?:SignalGroup|null;grouped_into?:string|null;related:Related[];object_ref:string|null;history:{at:string;from:string|null;to:string;how:string}[];context:Context|null};
export const VIEWS:{key:string;label:string}[]=[{key:'overdue',label:'Просрочено'},{key:'today',label:'Сегодня'},{key:'week',label:'На неделе'},{key:'later',label:'Позже'},{key:'open',label:'Все открытые'},{key:'closed',label:'Завершённые'}];
export const PAGE=50;
export const STATUS:Record<string,string>={open:'Открыта',in_progress:'В работе',waiting:'На согласовании',done:'Завершена',cancelled:'Отменена'};
export const URGENCY=[{key:'overdue',note:'Нужны в первую очередь'},{key:'today',note:'Запланировано на сегодня'},{key:'week',note:'Ближайшие дни'},{key:'later',note:'Можно спланировать заранее'}];
export const ACTION:Record<string,string>={in_progress:'Взять в работу',waiting:'На согласование',done:'Завершить',cancelled:'Отменить'};
export const tone=(t:Item)=>t.status==='done'?'success':t.status==='cancelled'?'neutral':t.status==='waiting'?'warning':t.due_at!==null&&t.bucket==='overdue'?'error':'neutral';
export function due(t:Item){if(t.due_at!==null&&t.bucket==='overdue')return t.overdue_days?`просрочена на ${t.overdue_days} дн.`:'просрочена сегодня';if(t.closed_at)return (t.status==='done'?'закрыта ':'отменена ')+timestamp(t.closed_at)+(t.closed_how?' · '+t.closed_how:'');return t.due_at===null?'Без срока':'срок '+taskDeadline(t.due_at);}
export function compareTasks(a:Item,b:Item,sort='due'){
 return undatedLast(a,b)||(sort==='priority'?Number(b.priority==='high')-Number(a.priority==='high')||compareDeadlines(a.due_at,b.due_at):sort==='newest'?Date.parse(b.created_at)-Date.parse(a.created_at):compareDeadlines(a.due_at,b.due_at));
}

export const taskSourceName=(value:string)=>value.replace(/\s*\(прежняя версия\)/gi,'');
export const taskTitle=(value:string)=>value.replace(/\bOZON\b/g,'Ozon');
