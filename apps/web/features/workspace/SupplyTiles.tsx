import type {LucideIcon} from 'lucide-react';
import {number} from '../../lib/format';
import styles from './Supply.module.css';

export function SupplySummary({eyebrow,title,description,metrics}:{eyebrow:string;title:string;description:string;metrics:{label:string;value:number;icon:LucideIcon}[]}){
 return <section data-ui="panel" className={styles.summary} aria-label="Сводка закупок и склада"><div className={styles.summaryIntro}><span className={styles.eyebrow}>{eyebrow}</span><strong data-ui="section-title">{title}</strong><span>{description}</span></div>{metrics.map(({label,value,icon:Icon})=><div className={styles.summaryMetric} key={label}><Icon size={18} aria-hidden="true"/><strong data-ui="metric-value">{number(value)}</strong><span>{label}</span></div>)}</section>;
}
export function SupplySkeleton(){return <div className={styles.grid} role="status" aria-label="Загрузка закупок и склада">{Array.from({length:6},(_,i)=><div key={i} className={styles.skeleton}><span/><span/><span/></div>)}</div>;}
