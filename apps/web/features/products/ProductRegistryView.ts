'use client';
import {useEffect,useRef,useState,useSyncExternalStore} from 'react';
const KEY='foodautoteam:catalog-view',EVENT='foodautoteam:catalog-view-change';
const read=()=>{try{const value=localStorage.getItem(KEY);return value==='tiles'||value==='table'?value:null}catch{return null}};
const subscribe=(notify:()=>void)=>{window.addEventListener('storage',notify);window.addEventListener(EVENT,notify);return()=>{window.removeEventListener('storage',notify);window.removeEventListener(EVENT,notify)}};
const media=()=>typeof window.matchMedia==='function'?window.matchMedia('(max-width:800px)'):undefined;
const subscribeWidth=(notify:()=>void)=>{const query=media();query?.addEventListener('change',notify);return()=>query?.removeEventListener('change',notify)};
export function useCatalogView(explicit:string|null){
 const container=useRef<HTMLDivElement>(null),[width,setWidth]=useState<number|null>(null);
 const phone=useSyncExternalStore(subscribeWidth,()=>media()?.matches??false,()=>false),saved=useSyncExternalStore(subscribe,read,()=>null);
 useEffect(()=>{const element=container.current;if(!element)return;const measure=()=>{const next=element.getBoundingClientRect().width;if(next>0)setWidth(next)};measure();const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(measure);observer?.observe(element);window.addEventListener('resize',measure);return()=>{observer?.disconnect();window.removeEventListener('resize',measure)}},[]);
 const narrow=width===null?phone:width<760;
 return {container,view:explicit==='table'||explicit==='tiles'?explicit:saved??(narrow?'tiles':'table'),remember:(value:string)=>{try{localStorage.setItem(KEY,value);window.dispatchEvent(new Event(EVENT))}catch{/* A disabled preference store must not prevent switching the current view. */}}};
}
