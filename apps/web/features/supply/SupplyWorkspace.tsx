'use client';
export {GuardedDialog as SupplyDialog,useFormGuard as useSupplyGuard} from '../../ui/FormGuard';
import {textMatches} from '../../lib/textSearch';
import {useSession} from '../workspace/AppShell';
import {productWorkspaceScope} from '../products/productWorkspace';
import styles from './SupplyOperations.module.css';

export function useSupplyScope(){return productWorkspaceScope(useSession());}
export const supplyMatches=textMatches;
export function SupplySummary({items}:{items:{label:string;value:number|string;tone?:'warning'|'error'|'success'}[]}){return <div className={styles.summary} data-ui="metrics">{items.map(item=><article key={item.label} data-tone={item.tone}><span>{item.label}</span><strong data-ui="metric-value">{typeof item.value==='number'?item.value.toLocaleString('ru-RU'):item.value}</strong></article>)}</div>;}
export {ListToolbar as SupplyToolbar} from '../../ui/ListToolbar';
