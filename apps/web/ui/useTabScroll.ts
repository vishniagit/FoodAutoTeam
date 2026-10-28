'use client';
import {useEffect,useRef,useState} from 'react';

// Shared by every tab row: keeps the current tab in view and tells whether arrows are needed.
export function useTabScroll(signature:string){
 const ref=useRef<HTMLElement>(null),[edges,setEdges]=useState({overflow:false,left:false,right:false});
 useEffect(()=>{
  const nav=ref.current;if(!nav)return;
  const update=()=>setEdges({overflow:nav.scrollWidth>nav.clientWidth+1,left:nav.scrollLeft>1,right:nav.scrollLeft+nav.clientWidth<nav.scrollWidth-1});
  // Rectangles, not offsetLeft: the tab's offset parent is the page, not the row.
  const reveal=()=>{const current=nav.querySelector<HTMLElement>('[aria-current]');if(current){const row=nav.getBoundingClientRect(),tab=current.getBoundingClientRect();if(tab.left<row.left)nav.scrollLeft-=row.left-tab.left;else if(tab.right>row.right)nav.scrollLeft+=tab.right-row.right;}update();};
  reveal();nav.addEventListener('scroll',update);window.addEventListener('resize',reveal);
  const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(reveal);observer?.observe(nav);
  return()=>{nav.removeEventListener('scroll',update);window.removeEventListener('resize',reveal);observer?.disconnect();};
 },[signature]);
 const scroll=(direction:number)=>{const nav=ref.current;if(nav)nav.scrollBy({left:direction*Math.max(160,nav.clientWidth*.7),behavior:typeof window.matchMedia==='function'&&window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});};
 return {ref,edges,scroll};
}
