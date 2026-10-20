'use client';
import {useSyncExternalStore} from 'react';
const KEY='foodautoteam:catalog-view',EVENT='foodautoteam:catalog-view-change';
const read=()=>{try{const value=localStorage.getItem(KEY);return value==='tiles'||value==='table'?value:null}catch{return null}};
const subscribe=(notify:()=>void)=>{window.addEventListener('storage',notify);window.addEventListener(EVENT,notify);return()=>{window.removeEventListener('storage',notify);window.removeEventListener(EVENT,notify)}};
const media=()=>typeof window.matchMedia==='function'?window.matchMedia('(max-width:800px)'):undefined;
const subscribeWidth=(notify:()=>void)=>{const query=media();query?.addEventListener('change',notify);return()=>query?.removeEventListener('change',notify)};
export function useCatalogView(explicit:string|null){
 const narrow=useSyncExternalStore(subscribeWidth,()=>media()?.matches??false,()=>false),saved=useSyncExternalStore(subscribe,read,()=>null);
 return {view:explicit==='table'||explicit==='tiles'?explicit:narrow?'tiles':saved??'table',remember:(value:string)=>{if(narrow)return;try{localStorage.setItem(KEY,value);window.dispatchEvent(new Event(EVENT))}catch{/* A disabled preference store must not prevent switching the current view. */}}};
}
