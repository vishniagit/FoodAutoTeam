import type {ReactNode} from 'react';
import styles from './ProductWorkspace.module.css';
export type Tone='neutral'|'warning'|'success'|'error';
/** A status in words with a coloured dot instead of a filled badge. */
export function StateDot({tone,children}:{tone:Tone;children:ReactNode}){return <span className={styles.state} data-tone={tone}><i aria-hidden="true"/>{children}</span>;}
/** Counts in one quiet line instead of a row of boxes; a tone colours only non-zero values. */
export function Summary({items}:{items:{label:ReactNode;value:number;tone?:Tone;help?:ReactNode}[]}){return <div data-ui="metrics" className={styles.summary}>{items.map((x,i)=><span key={i} data-tone={x.value?x.tone:undefined} data-help-anchor>{x.label}<strong data-ui="metric-value" data-text="true">{x.value}</strong>{x.help}</span>)}</div>;}
/** One muted dash for an empty value. */
export const none=<span className={styles.none}>—</span>;
