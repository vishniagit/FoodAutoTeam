'use client';
import {createContext,useContext,useEffect,useId,useState,type ReactNode} from 'react';
import {usePageActions,usePageTabs,usePageMenu,usePageHelp} from './WorkspaceNavigationContext';
import styles from './PageHeader.module.css';
import type {HelpReference} from '../lib/contextHelp';
import {ContextHelp} from './ContextHelp';
/** Filters a wrapper (marketplace pages) shows in the first page header below it; the owner is the first header rendered. */
export const PageFiltersContext=createContext<{filters:ReactNode;slot:FilterSlot}|null>(null);
export type FilterSlot={claim:(id:string)=>boolean;release:(id:string)=>void;check:()=>void;settle:()=>void;orphan:()=>boolean};
/** The wrapper's side: the first header claims the filters; after a render without any header (`check` in an effect)
 * the wrapper shows them itself (`orphan`) until a header mounts (`settle`). */
export function useFilterSlot(){
 const [,setClaims]=useState(0);
 const [slot]=useState<FilterSlot>(()=>{let owner:string|null=null,alone=false;return {
  claim:id=>{owner??=id;return owner===id},
  release:id=>{if(owner===id){owner=null;setClaims(n=>n+1)}},
  check:()=>{if(owner===null&&!alone){alone=true;setClaims(n=>n+1)}},
  settle:()=>{if(alone&&owner!==null){alone=false;setClaims(n=>n+1)}},
  orphan:()=>alone}});
 useEffect(()=>slot.check());
 return slot;
}
export type PageHeaderProps={title:string;subtitle?:string;period?:ReactNode;primary?:ReactNode;menu?:ReactNode;help?:HelpReference};
/** A consistent heading, period, primary action and page menu for every workspace. */
export function PageHeader({title,subtitle,period,primary,menu,help}:PageHeaderProps){
 const definition=usePageHelp(),id=useId(),shared=useContext(PageFiltersContext);
 const slot=shared?.slot,filters=slot?.claim(id)?shared!.filters:null;
 useEffect(()=>slot?.settle());
 useEffect(()=>()=>slot?.release(id),[slot,id]);
 const options=usePageActions(),tabs=usePageTabs(),renderMenu=usePageMenu(),tools=renderMenu?renderMenu(menu):menu===undefined?options:menu;
 return <><header className={'fat-heading '+styles.header} data-ui="page-header"><div className={styles.title}><h1 aria-label={title}>{title}{(help||definition)&&<ContextHelp help={help} definition={definition}/>}</h1>{subtitle&&<p>{subtitle}</p>}</div>{(period||primary)&&<div className={styles.actions} data-ui="page-actions">{period}{primary}</div>}{tools&&<div className={styles.menu}>{tools}</div>}{filters&&<div className={styles.filters} data-ui="page-filters">{filters}</div>}</header>{tabs}</>;
}
