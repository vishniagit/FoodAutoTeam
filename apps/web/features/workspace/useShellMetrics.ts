'use client';
import {useCallback,useLayoutEffect,useRef,useState} from 'react';

function pixels(node:HTMLElement,name:string,value:number){
 const next=Math.max(0,value)+'px';
 if(node.style.getPropertyValue(name)!==next)node.style.setProperty(name,next);
}

/** Ignore pinch zoom: it magnifies the UI without changing its layout viewport. */
function viewport(){
 const visual=window.visualViewport;
 return visual&&visual.scale===1?{height:visual.height,top:visual.offsetTop}:{height:window.innerHeight,top:0};
}

function observeViewport(update:()=>void){
 const visual=window.visualViewport;
 window.addEventListener('resize',update);
 visual?.addEventListener('resize',update);
 visual?.addEventListener('scroll',update);
 return()=>{window.removeEventListener('resize',update);visual?.removeEventListener('resize',update);visual?.removeEventListener('scroll',update)};
}

/** Shared geometry includes safe-area padding once, in the measured navigation height. */
export function useShellMetrics(){
 const shell=useRef<HTMLDivElement>(null),header=useRef<HTMLElement>(null),navigation=useRef<HTMLElement>(null);
 useLayoutEffect(()=>{
  const node=shell.current;if(!node)return;
  const update=()=>{
   const visible=viewport();
   pixels(node,'--shell-header-height',header.current?.getBoundingClientRect().height??0);
   pixels(node,'--shell-bottom-nav-height',navigation.current?.getBoundingClientRect().height??0);
   pixels(node,'--shell-viewport-height',visible.height);
   pixels(node,'--shell-viewport-offset-top',visible.top);
   pixels(node,'--shell-viewport-bottom',window.innerHeight-visible.height-visible.top);
  };
  const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(update);
  if(header.current)observer?.observe(header.current);
  if(navigation.current)observer?.observe(navigation.current);
  const stop=observeViewport(update);update();
  return()=>{observer?.disconnect();stop()};
 },[]);
 return {shell,header,navigation};
}

/** A panel can mount after data loads; its top also changes when help narrows a heading. */
export function useViewportPanel(){
 const [panel,setPanel]=useState<HTMLDivElement|null>(null);
 useLayoutEffect(()=>{
  if(!panel)return;
  const update=()=>pixels(panel,'--viewport-panel-top',panel.getBoundingClientRect().top-viewport().top);
  const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(update);
  observer?.observe(panel);if(panel.parentElement)observer?.observe(panel.parentElement);
  const stop=observeViewport(update);window.addEventListener('scroll',update,{passive:true});update();
  return()=>{observer?.disconnect();stop();window.removeEventListener('scroll',update)};
 },[panel]);
 return useCallback((node:HTMLDivElement|null)=>setPanel(node),[]);
}
