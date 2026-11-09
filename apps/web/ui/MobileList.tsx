'use client';
import {useState,useSyncExternalStore,type ReactNode} from 'react';
import styles from './MobileList.module.css';
import {ContextHelp} from './ContextHelp';
import type {HelpReference} from '../lib/contextHelp';

const query='(max-width: 700px)';
const subscribe=(notify:()=>void)=>{const media=window.matchMedia?.(query);media?.addEventListener('change',notify);return()=>media?.removeEventListener('change',notify)};
const snapshot=()=>typeof window.matchMedia==='function'&&window.matchMedia(query).matches;
const serverSnapshot=()=>false;

/** Filter the complete collection before this hook. Phones page by 15; desktop keeps
 * every row unless `desktop` sets a page size for long card grids. */
export function useMobileRows<T>(items:readonly T[],scope:string,desktop?:number){
 const mobile=useSyncExternalStore(subscribe,snapshot,serverSnapshot);
 const step=mobile?15:desktop??Infinity;
 const [page,setPage]=useState({scope,limit:step});
 if(page.scope!==scope)setPage({scope,limit:step});
 const limit=page.scope===scope?Math.max(page.limit,step):step;
 const rows=items.slice(0,limit);
 return {mobile,rows,shown:rows.length,step,remaining:Math.max(0,items.length-limit),
  more:()=>setPage({scope,limit:limit+step})};
}
export function MobileListMore({remaining,onMore,step=15}:{remaining:number;onMore:()=>void;step?:number}){
 return remaining>0?<div className={styles.more}><button type="button" className="fat-button fat-button-secondary" onClick={onMore}>Показать ещё {Math.min(step,remaining)}</button><small>Ещё {remaining}</small></div>:null;
}
export function MobileRecordCard({title,identity,metrics,children,detailsOpen=false}:{title:ReactNode;identity:ReactNode;metrics:readonly {label:string;value:ReactNode;help?:HelpReference}[];children?:ReactNode;detailsOpen?:boolean}){
 return <li data-ui="record-card" className={styles.card}><div className={styles.title}>{title}</div><div className={styles.identity}>{identity}</div><dl className={styles.metrics}>{metrics.map(({label,value,help})=><div key={label}><dt>{label}{help&&<ContextHelp help={help}/>}</dt><dd data-text={typeof value==='string'&&!/\d/.test(value)}>{value}</dd></div>)}</dl>{children&&<details open={detailsOpen} className={styles.details}><summary>Подробнее</summary><div>{children}</div></details>}</li>;
}
export function MobileRecordList({children}:{children:ReactNode}){return <ul className={styles.list}>{children}</ul>}
