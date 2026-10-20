'use client';
import {useId,useState,type ReactNode} from 'react';
import Link from 'next/link';
import type {LucideIcon} from 'lucide-react';
import styles from './KpiRow.module.css';
export type KpiItem={label:string;value:ReactNode;href?:string;note?:ReactNode;icon?:LucideIcon;tone?:'violet'|'blue'|'mint'|'amber'|'rose'|'slate';delta?:ReactNode;deltaTone?:'success'|'danger'|'neutral';trend?:(number|null)[];hint?:string};
export function Sparkline({values,label}:{values:(number|null)[];label:string}){
 const known=values.filter((value):value is number=>value!==null);
 if(known.length<2||known.some(value=>!Number.isFinite(value)))return null;
 const low=Math.min(...known),range=Math.max(...known)-low;
 const segments:string[][]=[];let segment:string[]=[];
 values.forEach((value,index)=>{if(value===null){if(segment.length)segments.push(segment);segment=[];return}segment.push(`${index/(values.length-1)*120},${range?30-(value-low)/range*26:17}`)});
 if(segment.length)segments.push(segment);
 return <svg className={styles.sparkline} viewBox="0 0 120 34" role="img" aria-label={label}>{segments.map((points,index)=>points.length>1?<polyline key={index} points={points.join(' ')} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>:<circle key={index} cx={points[0].split(',')[0]} cy={points[0].split(',')[1]} r="2" fill="currentColor"/>)}</svg>;
}
export function KpiTile({label,value,href,note,icon:Icon,tone,delta,deltaTone='neutral',trend,hint}:KpiItem){
 const body=<><span className="fat-kpi-head" title={hint}><span>{label}</span>{Icon&&<span className="fat-kpi-icon" aria-hidden="true"><Icon size={18} strokeWidth={1.8}/></span>}</span><strong data-ui="metric-value" data-text={typeof value==='string'&&!/\d/.test(value)}>{value}</strong>{delta!==undefined&&<span className={styles.delta} data-tone={deltaTone}>{delta}</span>}{trend&&<Sparkline values={trend} label={'Динамика: '+label}/>} {note&&<small>{note}</small>}{hint&&<span className="fat-sr">{hint}</span>}</>;
 return href?<Link className={'fat-kpi '+styles.tile} data-tone={tone} href={href}>{body}</Link>:<article className={'fat-kpi '+styles.tile} data-tone={tone}>{body}</article>;
}
export function KpiRow({items,label='Ключевые показатели',visible=4}:{items:KpiItem[];label?:string;visible?:3|4}){
 const [expanded,setExpanded]=useState(false),id=useId();
 if(!items.length)return null;
 return <section className={styles.section} aria-label={label} data-ui="kpi-row"><div id={id} className={'fat-kpis '+styles.row}>{(expanded?items:items.slice(0,visible)).map(item=><KpiTile key={item.label} {...item}/>)}</div>{items.length>visible&&<button type="button" className={'fat-link-button '+styles.more} aria-controls={id} aria-expanded={expanded} onClick={()=>setExpanded(value=>!value)}>{expanded?'Свернуть показатели':`Все показатели · ${items.length}`}</button>}</section>;
}
