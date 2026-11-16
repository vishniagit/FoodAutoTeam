import {timestamp} from './format';

export const taskDeadline=(value:string|null,format:(value:string)=>string=timestamp)=>value===null?'Без срока':format(value);
export const isTaskOverdue=(value:string|null,now=Date.now())=>value!==null&&Date.parse(value)<now;

/** Keep the existing order of dated tasks when a list has its own ordering. */
export const undatedLast=(a:{due_at:string|null},b:{due_at:string|null})=>Number(a.due_at===null)-Number(b.due_at===null);
export function compareDeadlines(a:string|null,b:string|null){
 if(a===null)return b===null?0:1;
 if(b===null)return -1;
 return Date.parse(a)-Date.parse(b);
}
