'use client';
import {useSyncExternalStore} from 'react';
import {X} from 'lucide-react';

const KEY='foodautoteam:demo-banner';
const listeners=new Set<()=>void>();
const subscribe=(listener:()=>void)=>{listeners.add(listener);return ()=>{listeners.delete(listener);};};
const hiddenNow=()=>{try{return sessionStorage.getItem(KEY)==='1';}catch{return false;}};

/** The demo notice; hidden for the session once dismissed, so it stops eating the phone header. */
export function DemoBanner(){
 const hidden=useSyncExternalStore(subscribe,hiddenNow,()=>false);
 if(hidden)return null;
 const hide=()=>{try{sessionStorage.setItem(KEY,'1');}catch{}listeners.forEach(listener=>listener());};
 return <div className="fat-banner" role="status"><span>Демо-пространство · подключения требуют настройки</span><button type="button" className="fat-banner-close" aria-label="Скрыть уведомление" onClick={hide}><X size={14} aria-hidden="true"/></button></div>;
}
