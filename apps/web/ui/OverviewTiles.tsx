import type {CSSProperties,ReactNode} from 'react';
import Link from 'next/link';
import {ArrowUpRight,type LucideIcon} from 'lucide-react';
import styles from './OverviewTiles.module.css';
export type TileTone='violet'|'blue'|'mint'|'amber'|'rose'|'slate';
export type Metric={label:string;value:ReactNode;note?:ReactNode;icon:LucideIcon;tone?:TileTone;featured?:boolean;href?:string};
export function MetricTiles({items,label='Ключевые показатели'}:{items:Metric[];label?:string}){
 return <section className={styles.metrics} aria-label={label} data-ui="metrics">{items.map(({label,value,note,icon:Icon,tone='violet',featured,href},index)=>{
 const body=<><div className={styles.metricHead}><span>{label}</span><span className={styles.icon}><Icon size={19} strokeWidth={1.8} aria-hidden="true"/></span></div><strong data-ui="metric-value" data-text={typeof value==='string'&&!/\d/.test(value)}>{value}</strong>{note&&<div className={styles.metricNote}>{note}</div>}</>;
 const props={className:styles.metric,'data-tone':tone,'data-featured':featured||undefined,style:{'--tile-delay':`${index*45}ms`} as CSSProperties};
 return href?<Link key={label} href={href} {...props}>{body}</Link>:<article key={label} {...props}>{body}</article>;
 })}</section>;
}
export function ActionTiles({items,label='Инструменты раздела'}:{items:{href:string;label:string;note:string;icon:LucideIcon;tone?:TileTone}[];label?:string}){
 if(!items.length)return null;
 return <nav className={styles.actions} aria-label={label} data-ui="actions">{items.map(({href,label,note,icon:Icon,tone='violet'},index)=><Link href={href} key={href} className={styles.action} data-tone={tone} style={{'--tile-delay':`${index*45}ms`} as CSSProperties}><span className={styles.icon}><Icon size={21} aria-hidden="true"/></span><div><strong>{label}</strong><span>{note}</span></div><ArrowUpRight size={17} aria-hidden="true"/></Link>)}</nav>;
}
