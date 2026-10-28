'use client';
import {useEffect,useState} from 'react';
/** Direct legacy URLs and same-page KPI links open the same disclosure. */
export function useProductSection(section:string,enabled=true){
 const [open,setOpen]=useState(false);
 useEffect(()=>{
  // The section renders after the tab data, so the browser's own jump to the hash has already
  // happened at the top. Keep it in view while the panels above finish loading, for two
  // seconds at most and only until the person scrolls themselves.
  const reveal=()=>{if(!enabled||window.location.hash!=='#'+section)return;setOpen(true);requestAnimationFrame(()=>pin(section));};
  const click=(event:MouseEvent)=>{
   if(!enabled||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
   const anchor=event.target instanceof Element?event.target.closest<HTMLAnchorElement>('a[href]'):null;
   if(!anchor)return;
   const href=new URL(anchor.href,window.location.href);
   if(href.origin===window.location.origin&&href.pathname===window.location.pathname&&href.hash==='#'+section)setOpen(true);
  };
  reveal();window.addEventListener('hashchange',reveal);document.addEventListener('click',click,true);
  return()=>{window.removeEventListener('hashchange',reveal);document.removeEventListener('click',click,true)};
 },[section,enabled]);
 return [enabled&&open,setOpen] as const;
}

function pin(id:string){
 const element=document.getElementById(id);if(!element?.scrollIntoView)return;
 const place=()=>element.scrollIntoView({block:'start'});place();
 if(typeof ResizeObserver==='undefined')return;
 const observer=new ResizeObserver(place),events=['wheel','touchstart','keydown','pointerdown'] as const;
 const stop=()=>{observer.disconnect();clearTimeout(timer);for(const name of events)window.removeEventListener(name,stop);};
 const timer=setTimeout(stop,2000);observer.observe(document.body);
 for(const name of events)window.addEventListener(name,stop,{passive:true});
}
