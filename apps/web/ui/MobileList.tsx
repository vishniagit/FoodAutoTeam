'use client';
import {useState,useSyncExternalStore,type ReactNode} from 'react';
import styles from './MobileList.module.css';
import {ContextHelp} from './ContextHelp';
import type {HelpReference} from '../lib/contextHelp';

const query='(max-width: 700px)';
const subscribe=(notify:()=>void)=>{const media=window.matchMedia?.(query);media?.addEventListener('change',notify);return()=>media?.removeEventListener('change',notify)};
const snapshot=()=>typeof window.matchMedia==='function'&&window.matchMedia(query).matches;
const serverSnapshot=()=>false;

/** Filter the complete collection before this hook. Desktop keeps every row. */
export function useMobileRows<T>(items:readonly T[],scope:string){
 const mobile=useSyncExternalStore(subscribe,snapshot,serverSnapshot);
 const [page,setPage]=useState({scope,limit:15});
 if(page.scope!==scope)setPage({scope,limit:15});
 const limit=page.scope===scope?page.limit:15;
 const rows=mobile?items.slice(0,limit):items;
 return {mobile,rows,shown:rows.length,remaining:mobile?Math.max(0,items.length-limit):0,
  more:()=>setPage({scope,limit:limit+15})};
}
export function MobileListMore({remaining,onMore}:{remaining:number;onMore:()=>void}){
 return remaining>0?<div className={styles.more}><button type="button" className="fat-button fat-button-secondary" onClick={onMore}>Показать ещё {Math.min(15,remaining)}</button><small>Ещё {remaining}</small></div>:null;
}
export function MobileRecordCard({title,identity,metrics,children}:{title:ReactNode;identity:ReactNode;metrics:readonly {label:string;value:ReactNode;help?:HelpReference}[];children?:ReactNode}){
 return <li data-ui="record-card" className={styles.card}><div className={styles.title}>{title}</div><div className={styles.identity}>{identity}</div><dl className={styles.metrics}>{metrics.map(({label,value,help})=><div key={label}><dt>{label}{help&&<ContextHelp help={help}/>}</dt><dd data-text={typeof value==='string'&&!/\d/.test(value)}>{value}</dd></div>)}</dl>{children&&<details className={styles.details}><summary>Подробнее</summary><div>{children}</div></details>}</li>;
}
export function MobileRecordList({children}:{children:ReactNode}){return <ul className={styles.list}>{children}</ul>}
