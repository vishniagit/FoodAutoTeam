'use client';
import type {CSSProperties} from 'react';
import Link from 'next/link';
import {ArrowUpRight,type LucideIcon} from 'lucide-react';
import styles from './OverviewTiles.module.css';
import {KpiRow,type KpiItem} from './KpiRow';
import type {HelpReference} from '../lib/contextHelp';
import {useModuleVisibility} from './ModuleVisibilityContext';
export type TileTone='violet'|'blue'|'mint'|'amber'|'rose'|'slate';
export type Metric=KpiItem&{icon:LucideIcon;featured?:boolean};
export function MetricTiles({items,label='Ключевые показатели',help}:{items:Metric[];label?:string;help?:HelpReference}){
 return <KpiRow items={items} label={label} help={help}/>;
}

export function ActionTiles({items,label='Инструменты раздела'}:{items:{href:string;label:string;note:string;icon:LucideIcon;tone?:TileTone}[];label?:string}){
 const {visible}=useModuleVisibility();
 items=items.filter(item=>visible(item.href));
 if(!items.length)return null;
 return <nav className={styles.actions} aria-label={label} data-ui="actions">{items.map(({href,label,note,icon:Icon,tone='violet'},index)=><Link href={href} key={href} className={styles.action} data-tone={tone} style={{'--tile-delay':`${index*45}ms`} as CSSProperties}><span className={styles.icon}><Icon size={21} aria-hidden="true"/></span><div><strong>{label}</strong><span>{note}</span></div><ArrowUpRight size={17} aria-hidden="true"/></Link>)}</nav>;
}
