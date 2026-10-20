'use client';
import {useState} from 'react';
import Link from 'next/link';
import type {User} from '../../lib/types';
import {serviceTools,retainedAllowed} from '../../lib/retainedTools';
import {textMatches} from '../../lib/textSearch';
import styles from './ToolDirectory.module.css';
/** The command search and settings share the same permission-filtered tool catalog. */
export function ToolDirectory({user,query='',onNavigate}:{user:User;query?:string;onNavigate?:()=>void}){
 const [expanded,setExpanded]=useState(false);
 const available=serviceTools.filter(tool=>retainedAllowed(tool,user)&&textMatches(query,tool.label,tool.spaceLabel));
 const shown=query.trim()||expanded?available:available.slice(0,6);
 if(!shown.length)return null;
 return <section className={styles.directory} aria-label="Служебные инструменты"><h3>Служебные инструменты</h3><ul>{shown.map(tool=><li key={tool.id}><Link className="fat-result-link" data-search-result href={tool.href} onClick={onNavigate}><span>{tool.label}</span><small>{tool.spaceLabel} · Инструмент</small></Link></li>)}</ul>{!query.trim()&&!expanded&&available.length>shown.length&&<button type="button" className="fat-button fat-button-secondary" onClick={()=>setExpanded(true)}>Все инструменты · {available.length}</button>}</section>;
}
