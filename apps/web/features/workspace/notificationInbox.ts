'use client';
import {useEffect,useState} from 'react';
import {useIsMutating,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {useSession} from './SessionBoundary';

export type NotificationCategory='all'|'tasks'|'approvals'|'events';
export type NotificationState='unread'|'all';
export type InboxItem={id:string;kind:string;category:Exclude<NotificationCategory,'all'>;title:string;description:string|null;object_label:string|null;
 role:string;role_label:string;event_count:number;unread:boolean;read_at:string|null;resolved_at:string|null;created_at:string;last_event_at:string;
 href:string|null;action_label:string|null;priority:'normal'|'warning'|'critical';status_label:string|null;due_at:string|null};
export type InboxPage={items:InboxItem[];next_cursor:string|null;has_more:boolean;as_of:string};
export type InboxSummary={unread_count:number};
export const summaryKey=(scope:string)=>['notification-inbox-summary',scope] as const;
export const feedKey=(scope:string)=>['notification-inbox',scope] as const;
export const readKey=(scope:string)=>['notification-inbox-read',scope] as const;

/** Both visibility and focus are required; a background tab never polls. */
export function useDocumentActive(){
 const [active,setActive]=useState(()=>typeof document!=='undefined'&&document.visibilityState==='visible'&&document.hasFocus());
 useEffect(()=>{
  const sync=()=>setActive(document.visibilityState==='visible'&&document.hasFocus());
  const focus=()=>setActive(document.visibilityState==='visible'),blur=()=>setActive(false);
  window.addEventListener('focus',focus);window.addEventListener('blur',blur);document.addEventListener('visibilitychange',sync);
  return()=>{window.removeEventListener('focus',focus);window.removeEventListener('blur',blur);document.removeEventListener('visibilitychange',sync)};
 },[]);
 return active;
}

export function useNotificationSummary(poll=true){
 const user=useSession(),scope=sessionScope(user),active=useDocumentActive();
 const reading=useIsMutating({mutationKey:readKey(scope)})>0;
 return useQuery({queryKey:summaryKey(scope),queryFn:({signal})=>api<InboxSummary>('/notifications/inbox/summary','GET',undefined,{signal}),
  enabled:poll&&user.permissions.includes('notifications.read')&&active&&!reading,staleTime:0,refetchInterval:poll&&active&&!reading?15000:false,
  refetchIntervalInBackground:false,refetchOnWindowFocus:false,refetchOnReconnect:active?'always':false});
}

export function denied(error:Error|null){return [401,403].includes((error as Error&{status?:number}|null)?.status??0)}
