export const TASK_TIMEZONE='Europe/Moscow';
export function taskInstant(value:string|Date){return typeof value==='string'?new Date(/(?:[Zz]|[+-]\d\d:\d\d)$/.test(value)?value:value+'Z'):value;}
/** Task deadlines and rescheduling use Moscow dates in the existing API. */
export function taskDate(value:string|Date,timeZone=TASK_TIMEZONE){
 const date=taskInstant(value);
 const parts=new Intl.DateTimeFormat('en-CA',{timeZone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(date);
 const get=(type:string)=>parts.find(p=>p.type===type)!.value;
 return `${get('year')}-${get('month')}-${get('day')}`;
}
export const dayDate=(key:string)=>new Date(key+'T12:00:00Z');
export function shiftDate(key:string,days:number){const date=dayDate(key);date.setUTCDate(date.getUTCDate()+days);return date.toISOString().slice(0,10);}
export function shiftMonth(key:string,months:number){const date=dayDate(key);date.setUTCDate(1);date.setUTCMonth(date.getUTCMonth()+months);return date.toISOString().slice(0,10);}
export function calendarDays(key:string,mode:'month'|'week'){
 const anchor=dayDate(mode==='month'?key.slice(0,7)+'-01':key);
 const offset=(anchor.getUTCDay()+6)%7;
 const first=shiftDate(anchor.toISOString().slice(0,10),-offset);
 const monthEnd=new Date(Date.UTC(anchor.getUTCFullYear(),anchor.getUTCMonth()+1,0)).getUTCDate();
 const count=mode==='week'?7:Math.ceil((offset+monthEnd)/7)*7;
 return Array.from({length:count},(_,i)=>shiftDate(first,i));
}
