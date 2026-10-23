import type {LucideIcon} from 'lucide-react';
import {number} from '../../lib/format';
import styles from './Supply.module.css';
import {ContextHelp} from '../../ui/ContextHelp';
import type {HelpReference} from '../../lib/contextHelp';

export function SupplySummary({eyebrow,title,description,metrics}:{eyebrow:string;title:string;description:string;metrics:{label:string;value:number;icon:LucideIcon;help?:HelpReference}[]}){
 return <section data-ui="panel" className={styles.summary} aria-label="Сводка закупок и склада"><div className={styles.summaryIntro}><span className={styles.eyebrow}>{eyebrow}</span><strong data-ui="section-title">{title}</strong><span>{description}</span></div>{metrics.map(({label,value,icon:Icon,help})=><div className={styles.summaryMetric} key={label} data-help-anchor><Icon size={18} aria-hidden="true"/><strong data-ui="metric-value">{number(value)}</strong><span>{label}{help&&<ContextHelp help={help}/>}</span></div>)}</section>;
}
export function SupplySkeleton(){return <div className={styles.grid} role="status" aria-label="Загрузка закупок и склада">{Array.from({length:6},(_,i)=><div key={i} className={styles.skeleton}><span/><span/><span/></div>)}</div>;}
