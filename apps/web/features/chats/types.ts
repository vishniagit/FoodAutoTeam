export type Person={id:string;name:string;roles:string[];active:boolean};
export type Chat={id:string;title:string;owner_id:string;archived:boolean;version:number;last_event_seq:number;joined:boolean;muted:boolean;unread_count:number;last_read_seq:number;last_message:{text:string;author:string;at:string}|null;can_manage:boolean;can_send:boolean;can_join:boolean;members:Person[]};
export type ChatFile={id:string;file_name:string;mime_type:string;size:number;href:string};
export type ChatMessage={id:string;chat_id:string;chat_title?:string;seq:number;event_seq:number;version:number;deleted:boolean;mine:boolean;text:string;author:string;created_at:string;edited:boolean;request_key:string|null;reply:{id:string;author:string;text:string}|null;files:ChatFile[];tasks:{id:string;title:string;status:string;href:string|null}[]};
export type History={items:ChatMessage[];before_seq:number|null;has_more:boolean;cursor:number;at_latest:boolean};
export type Updates={items:ChatMessage[];cursor:number;settings_changed:boolean;has_more:boolean;task_states:{id:string;message_id:string;status:string}[]};
export type SendBody={text:string;reply_to_id:string|null;file_ids:string[];request_key:string};
export type Draft={text:string;reply:{id:string;author:string;text:string}|null;files:ChatFile[];attempt:SendBody|null};
export const emptyDraft=():Draft=>({text:'',reply:null,files:[],attempt:null});
export const statusLabel:Record<string,string>={open:'К выполнению',in_progress:'В работе',waiting:'Ожидает решения',done:'Готово',cancelled:'Отменена'};
export const fileAccept='.png,.jpg,.jpeg,.pdf,.txt,.csv,.xlsx,.docx';
export const shortTime=(v:string)=>new Date(v).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit',timeZone:'Europe/Moscow'});
export const fullDate=(v:string)=>new Date(v).toLocaleString('ru-RU',{timeZone:'Europe/Moscow'});
export const draftKey=(scope:string,id:string)=>'foodautoteam:chat-draft:'+scope+':'+id;
export function mergeMessages(current:ChatMessage[],incoming:ChatMessage[],append=true){const map=new Map(current.map(m=>[m.id,m]));for(const m of incoming){const old=map.get(m.id);if((append||old)&&(!old||m.event_seq>=old.event_seq))map.set(m.id,m)}return [...map.values()].sort((a,b)=>a.seq-b.seq)}
