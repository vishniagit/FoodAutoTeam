'use client';
import {useEffect,useState} from 'react';
/** Direct legacy URLs and same-page KPI links open the same disclosure. */
export function useProductSection(section:string,enabled=true){
 const [open,setOpen]=useState(false);
 useEffect(()=>{
  // The section renders after the tab data, so the browser's own jump to the hash has already
  // happened at the top; bring it into view once open. Scroll anchoring keeps it there while
  // the panels above finish loading.
  const reveal=()=>{if(!enabled||window.location.hash!=='#'+section)return;setOpen(true);requestAnimationFrame(()=>document.getElementById(section)?.scrollIntoView?.({block:'start'}));};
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
