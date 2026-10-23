'use client';
import {Children,useId,useMemo,useState,useSyncExternalStore,type ReactNode} from 'react';
import {ChevronDown,SlidersHorizontal} from 'lucide-react';
import {ContextHelp} from './ContextHelp';
import type {HelpReference} from '../lib/contextHelp';

type Preferences=Record<string,boolean>;
const OPEN={open:true};
const CLOSED={open:false};
const CHANGE_EVENT='foodautoteam:display-change';
const serverSnapshot=()=>null;
function createPreferenceStore(key:string){
  let fallback:string|null=null,unavailable=false;
  return {
   read:()=>{if(unavailable)return fallback;try{return localStorage.getItem(key);}catch{return fallback;}},
   write:(value:string)=>{fallback=value;try{localStorage.setItem(key,value);unavailable=false;}catch{unavailable=true;}window.dispatchEvent(new CustomEvent(CHANGE_EVENT,{detail:key}));},
   subscribe:(notify:()=>void)=>{
    const changed=(event:Event)=>{if((event as CustomEvent<string>).detail===key)notify();};
    const storage=(event:StorageEvent)=>{if(event.key===key||event.key===null){unavailable=false;fallback=null;notify();}};
    window.addEventListener(CHANGE_EVENT,changed);window.addEventListener('storage',storage);
    return()=>{window.removeEventListener(CHANGE_EVENT,changed);window.removeEventListener('storage',storage);};
   },
  };
}
// Preferences describe this browser's presentation only; storage may be unavailable.
export function useDisplayPreferences(key:string,defaults:Preferences){
 const store=useMemo(()=>createPreferenceStore(key),[key]);
 const snapshot=useSyncExternalStore(store.subscribe,store.read,serverSnapshot);
 const values=useMemo(()=>{
  const next={...defaults};
  try{const stored=JSON.parse(snapshot??'null') as unknown;
   if(stored&&typeof stored==='object')for(const name of Object.keys(defaults)){
    const value=(stored as Record<string,unknown>)[name];if(typeof value==='boolean')next[name]=value;
   }
  }catch{}
  return next;
 },[snapshot,defaults]);
 const update=(next:Preferences)=>store.write(JSON.stringify(next));
 return {values,setOption:(name:string,value:boolean)=>update({...values,[name]:value}),reset:()=>update({...defaults})};
}

export function DisplayOptions({options,values,onChange,onReset}:{options:{key:string;label:string}[];values:Preferences;onChange:(key:string,value:boolean)=>void;onReset:()=>void}){
 return <details className="fat-display-options" onKeyDown={event=>{if(event.key==='Escape'){event.currentTarget.open=false;event.currentTarget.querySelector('summary')?.focus();}}}><summary><SlidersHorizontal size={17} aria-hidden="true"/>Вид страницы<ChevronDown size={16} aria-hidden="true"/></summary>
  <div className="fat-display-options-body"><fieldset><legend>Показывать информационные блоки</legend>{options.map(option=><label className="fat-check" key={option.key}><input type="checkbox" checked={values[option.key]} onChange={event=>onChange(option.key,event.target.checked)}/>{option.label}</label>)}</fieldset>
   <div className="fat-display-options-footer"><small>Выбор сохраняется в этом браузере.</small><button type="button" className="fat-button fat-button-secondary" onClick={onReset}>Показать все блоки</button></div>
  </div>
 </details>;
}

export function CollapsiblePanel({title,children,storageKey,count,action,className='',help}:{title:string;children:ReactNode;storageKey:string;count?:number;action?:ReactNode;className?:string;help?:HelpReference}){
 const id=useId(),{values,setOption}=useDisplayPreferences(storageKey,OPEN);
 return <section className={`fat-panel fat-collapsible ${className}`}>
  <div className="fat-collapsible-head"><h2><button className="fat-disclosure-toggle" type="button" aria-expanded={values.open} aria-controls={id} onClick={()=>setOption('open',!values.open)}><ChevronDown size={18} aria-hidden="true"/><span>{title}</span>{' '}{count!==undefined&&<span className="fat-badge fat-neutral">{count}</span>}</button>{help&&<ContextHelp help={help}/>}</h2>{action}</div>
  <div id={id} hidden={!values.open} className="fat-collapsible-body">{children}</div>
 </section>;
}

export function ExpandableList({children,limit=5,className='fat-list'}:{children:ReactNode;limit?:number;className?:string}){
 const [expanded,setExpanded]=useState(false),id=useId(),items=Children.toArray(children);
 return <><ul id={id} className={className}>{expanded?items:items.slice(0,limit)}</ul>{items.length>limit&&<button type="button" className="fat-button fat-button-secondary fat-list-toggle" aria-expanded={expanded} aria-controls={id} onClick={()=>setExpanded(value=>!value)}>{expanded?'Свернуть список':`Показать ещё ${items.length-limit}`}<ChevronDown size={16} aria-hidden="true"/></button>}</>;
}

export function InlineDisclosure({title,children,storageKey,count,defaultOpen=false,help}:{title:string;children:ReactNode;storageKey:string;count?:number;defaultOpen?:boolean;help?:HelpReference}){
 const id=useId(),{values,setOption}=useDisplayPreferences(storageKey,defaultOpen?OPEN:CLOSED);
 return <div className="fat-inner-disclosure"><h3><button className="fat-disclosure-toggle" type="button" aria-expanded={values.open} aria-controls={id} onClick={()=>setOption('open',!values.open)}><ChevronDown size={16} aria-hidden="true"/><span>{title}</span>{' '}{count!==undefined&&<span className="fat-badge fat-neutral">{count}</span>}</button>{help&&<ContextHelp help={help}/>}</h3><div className="fat-inner-body" id={id} hidden={!values.open}>{children}</div></div>;
}
