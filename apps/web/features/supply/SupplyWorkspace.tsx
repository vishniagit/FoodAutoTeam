'use client';
export {GuardedDialog as SupplyDialog,useFormGuard as useSupplyGuard} from '../../ui/FormGuard';
import {textMatches} from '../../lib/textSearch';
import {useSession} from '../workspace/AppShell';
import {productWorkspaceScope} from '../products/productWorkspace';
import {Select} from '../../ui';
import styles from './SupplyOperations.module.css';

export function useSupplyScope(){return productWorkspaceScope(useSession());}
export const supplyMatches=textMatches;
export function SupplySummary({items}:{items:{label:string;value:number|string;tone?:'warning'|'error'|'success'}[]}){return <div className={styles.summary} data-ui="metrics">{items.map(item=><article key={item.label} data-tone={Number(item.value)===0?undefined:item.tone}><span>{item.label}</span><strong data-ui="metric-value">{typeof item.value==='number'?item.value.toLocaleString('ru-RU'):item.value}</strong></article>)}</div>;}
export {ListToolbar as SupplyToolbar} from '../../ui/ListToolbar';
/** One filter: chips on a wide screen, a select on a phone. */
export function SupplyChips<T extends string>({label,value,options,onChange}:{label:string;value:T;options:readonly (readonly [T,string])[];onChange:(value:T)=>void}){return <><div className={'fat-chips '+styles.wide} role="group" aria-label={label}>{options.map(([key,name])=><button key={key} type="button" className="fat-control" aria-pressed={value===key} onClick={()=>onChange(key)}>{name}</button>)}</div><div className={styles.narrow}><Select label={label} value={value} onChange={event=>onChange(event.target.value as T)}>{options.map(([key,name])=><option key={key} value={key}>{name}</option>)}</Select></div></>;}
