'use client';
import {createContext,useCallback,useContext,useEffect,useRef,useState,type ReactNode} from 'react';
import Link from 'next/link';
import {X} from 'lucide-react';
import styles from './Toast.module.css';

type Toast={id:number;text:string;tone:'success'|'error'|'info';action?:{href:string;label:string}};
type Show=(toast:Omit<Toast,'id'|'tone'>&{tone?:Toast['tone']})=>void;
const ToastContext=createContext<Show|null>(null);
const LIFETIME=5000;

/** Short confirmations in one place, above dialogs (a manual popover lives in the top layer). */
export function ToastProvider({children}:{children:ReactNode}){
 const [items,setItems]=useState<Toast[]>([]);
 const region=useRef<HTMLDivElement>(null),next=useRef(0);
 const remove=useCallback((id:number)=>setItems(list=>list.filter(item=>item.id!==id)),[]);
 const show=useCallback<Show>(toast=>{const id=++next.current;setItems(list=>[...list.slice(-2),{tone:'success',...toast,id}]);},[]);
 useEffect(()=>{const element=region.current;if(!element||typeof element.showPopover!=='function')return;
  try{if(items.length&&!element.matches(':popover-open'))element.showPopover();if(!items.length&&element.matches(':popover-open'))element.hidePopover();}catch{}},[items.length]);
 return <ToastContext.Provider value={show}>{children}
  <div ref={region} popover="manual" className={styles.region} role="status" aria-live="polite">{items.map(item=><ToastItem key={item.id} toast={item} onClose={()=>remove(item.id)}/>)}</div>
 </ToastContext.Provider>;
}

function ToastItem({toast,onClose}:{toast:Toast;onClose:()=>void}){
 const [paused,setPaused]=useState(false);
 useEffect(()=>{if(paused)return;const timer=setTimeout(onClose,LIFETIME);return()=>clearTimeout(timer);},[paused,onClose]);
 return <div className={styles.toast} data-tone={toast.tone} onPointerEnter={()=>setPaused(true)} onPointerLeave={()=>setPaused(false)} onFocus={()=>setPaused(true)} onBlur={()=>setPaused(false)}>
  <span>{toast.text}</span>{toast.action&&<Link href={toast.action.href} onClick={onClose}>{toast.action.label}</Link>}
  <button type="button" aria-label="Скрыть сообщение" onClick={onClose}><X size={16} aria-hidden="true"/></button>
 </div>;
}

/** Outside a provider (isolated tests, legacy shells) messages are dropped rather than failing. */
export function useToast():Show{return useContext(ToastContext)??(()=>{});}
/** The shared region, or null when the caller must show the message itself. */
export function useToastRegion():Show|null{return useContext(ToastContext);}
/** A confirmation of the person's own action (saved, created, sent): the shared toast inside the app,
 * inline text where there is no region (isolated tests, legacy shells). An empty text clears the inline one. */
export function useNotice(){
 const region=useContext(ToastContext),[text,setText]=useState('');
 const notice=useCallback((value:string,action?:Toast['action'])=>{if(region&&value)region({text:value,action});else setText(value);},[region]);
 return [notice,text?<p role="status" className={styles.inline}>{text}</p>:null] as const;
}
