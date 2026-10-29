'use client';
import {useState} from 'react';
import Link from 'next/link';
import type {User} from '../../lib/types';
import {serviceTools,retainedAllowed} from '../../lib/retainedTools';
import {textMatches} from '../../lib/textSearch';
import styles from './ToolDirectory.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {useModuleVisibility} from './ModuleVisibility';
import {Button} from '../../ui';
/** The command search and settings share the same permission-filtered tool catalog. */
export function ToolDirectory({user,query='',onNavigate,full=false}:{user:User;query?:string;onNavigate?:()=>void;full?:boolean}){
 const {hiddenModules,visible}=useModuleVisibility();
 const [expanded,setExpanded]=useState(false);
 const available=[...serviceTools.filter(tool=>retainedAllowed(tool,user,hiddenModules)),...(user.permissions.includes('design.read')?[{id:'designer',href:'/products/designer',label:'Студия дизайнера',spaceLabel:'Новые продукты'}]:[])].filter(tool=>visible(tool.href)&&textMatches(query,tool.label,tool.spaceLabel));
 const shown=full||query.trim()||expanded?available:available.slice(0,6);
 if(!shown.length)return full?<p role="status">По вашему запросу инструменты не найдены.</p>:null;
 return <section className={styles.directory} aria-label="Служебные инструменты" data-help-anchor>{!full&&<HelpHeading as="h3" help={{id:'workspace-tool-directory.98c0bce8'}}>Служебные инструменты</HelpHeading>}<ul>{shown.map(tool=><li key={tool.id}><Link className="fat-result-link" data-search-result href={tool.href} onClick={onNavigate}><span>{tool.label}</span><small>{tool.spaceLabel} · Инструмент</small></Link></li>)}</ul>{!full&&!query.trim()&&!expanded&&available.length>shown.length&&<Button type="button" variant="secondary" onClick={()=>setExpanded(true)}>Все инструменты · {available.length}</Button>}</section>;
}
