'use client';
import {useId,useState,type ReactNode} from 'react';
import Link from 'next/link';
import type {LucideIcon} from 'lucide-react';
import styles from './KpiRow.module.css';
import {ContextHelp} from './ContextHelp';
import type {HelpReference} from '../lib/contextHelp';
import {useModuleVisibility} from './ModuleVisibilityContext';
export type KpiItem={label:string;value:ReactNode;href?:string;note?:ReactNode;icon?:LucideIcon;tone?:'violet'|'blue'|'mint'|'amber'|'rose'|'slate';delta?:ReactNode;deltaTone?:'success'|'danger'|'neutral';trend?:(number|null)[];hint?:string;help?:HelpReference};
export function Sparkline({values,label}:{values:(number|null)[];label:string}){
 const known=values.filter((value):value is number=>value!==null);
 if(known.length<2||known.some(value=>!Number.isFinite(value)))return null;
 const low=Math.min(...known),range=Math.max(...known)-low;
 const segments:string[][]=[];let segment:string[]=[];
 values.forEach((value,index)=>{if(value===null){if(segment.length)segments.push(segment);segment=[];return}segment.push(`${index/(values.length-1)*120},${range?30-(value-low)/range*26:17}`)});
 if(segment.length)segments.push(segment);
 return <svg className={styles.sparkline} viewBox="0 0 120 34" role="img" aria-label={label}>{segments.map((points,index)=>points.length>1?<polyline key={index} points={points.join(' ')} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>:<circle key={index} cx={points[0].split(',')[0]} cy={points[0].split(',')[1]} r="2" fill="currentColor"/>)}</svg>;
}
export function KpiTile({label,value,href,note,icon:Icon,tone,delta,deltaTone='neutral',trend,hint,help}:KpiItem){
 const {visible}=useModuleVisibility();
 if(href&&!visible(href))href=undefined;
 const contextualHelp=help?{...help,context:{...help.context,...(typeof value==='number'&&!('value' in (help.context??{}))?{value}:{}),warnings:[...help.context?.warnings??[],...(hint?[hint]:[]),...(typeof note==='string'?[note]:[])]}}:undefined;
 const body=<><span className="fat-kpi-head" title={help?undefined:hint}><span>{href&&help?<Link className={styles.cardLink} href={href}>{label}</Link>:label}</span>{Icon&&<span className="fat-kpi-icon" aria-hidden="true"><Icon size={18} strokeWidth={1.8}/></span>}</span><strong data-ui="metric-value" data-text={typeof value==='string'&&!/\d/.test(value)}>{value}</strong>{delta!==undefined&&<span className={styles.delta} data-tone={deltaTone}>{delta}</span>}{trend&&<Sparkline values={trend} label={'Динамика: '+label}/>} {note&&<small>{note}</small>}{hint&&<span className="fat-sr">{hint}</span>}</>;
 if(!help)return href?<Link className={'fat-kpi '+styles.tile} data-tone={tone} href={href}>{body}</Link>:<article className={'fat-kpi '+styles.tile} data-tone={tone}>{body}</article>;
 return <article className={'fat-kpi '+styles.tile+' '+styles.withHelp} data-tone={tone} data-help-anchor>
  {body}
  <span className={styles.help}><ContextHelp help={contextualHelp}/></span>
 </article>;
}
export function KpiRow({items,label='Ключевые показатели',visible=4,help}:{items:KpiItem[];label?:string;visible?:3|4;help?:HelpReference}){
 const [expanded,setExpanded]=useState(false),id=useId();
 if(!items.length)return null;
 return <section className={styles.section} aria-label={label} data-ui="kpi-row"><div id={id} className={'fat-kpis '+styles.row}>{(expanded?items:items.slice(0,visible)).map(item=><KpiTile key={item.label} {...item} help={item.help?{...item.help,context:{...help?.context,...item.help.context}}:help}/>)}</div>{items.length>visible&&<button type="button" className={'fat-link-button '+styles.more} aria-controls={id} aria-expanded={expanded} onClick={()=>setExpanded(value=>!value)}>{expanded?'Свернуть показатели':`Все показатели · ${items.length}`}</button>}</section>;
}
