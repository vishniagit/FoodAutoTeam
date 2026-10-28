// Recently opened pages for the search dialog. A per-browser convenience: losing it
// (private window, cleared storage) only empties the list.
import {useSyncExternalStore} from 'react';

export type RecentPage={href:string;label:string};
const KEY='fat-recent-pages',LIMIT=6,EVENT='fat-recent-pages';
let cache:{raw:string|null;list:RecentPage[]}={raw:null,list:[]};

function read():RecentPage[]{
 let raw:string|null=null;
 try{raw=localStorage.getItem(KEY);}catch{return cache.list;}
 if(raw===cache.raw)return cache.list;
 let list:RecentPage[]=[];
 try{const parsed=JSON.parse(raw??'[]');if(Array.isArray(parsed))list=parsed.filter(p=>typeof p?.href==='string'&&typeof p?.label==='string').slice(0,LIMIT);}catch{}
 cache={raw,list};return list;
}

export function rememberPage(page:RecentPage){
 const list=[page,...read().filter(p=>p.href!==page.href)].slice(0,LIMIT);
 try{localStorage.setItem(KEY,JSON.stringify(list));}catch{return;}
 window.dispatchEvent(new Event(EVENT));
}

function subscribe(change:()=>void){
 window.addEventListener(EVENT,change);window.addEventListener('storage',change);
 return()=>{window.removeEventListener(EVENT,change);window.removeEventListener('storage',change);};
}
const none:RecentPage[]=[];
export function useRecentPages(){return useSyncExternalStore(subscribe,read,()=>none);}
