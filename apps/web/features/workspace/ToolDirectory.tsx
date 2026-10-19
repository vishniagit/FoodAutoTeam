'use client';
import {useState} from 'react';
import Link from 'next/link';
import {Wrench,ArrowUpRight} from 'lucide-react';
import type {User} from '../../lib/types';
import {serviceTools,retainedAllowed} from '../../lib/retainedTools';
import {textMatches} from '../../lib/textSearch';
import {Button,Dialog,EmptyState} from '../../ui';
import {SearchInput} from '../../ui/SearchInput';
import styles from './ToolDirectory.module.css';
export function ToolDirectory({user}:{user:User}){
 const [open,setOpen]=useState(false),[search,setSearch]=useState(''),[space,setSpace]=useState('all');
 const available=serviceTools.filter(tool=>retainedAllowed(tool,user)),groups=[...new Map(available.map(t=>[t.space,t.spaceLabel])).entries()];
 const shown=available.filter(t=>(space==='all'||space===t.space)&&textMatches(search,t.label,t.spaceLabel));
 return <><Button type="button" className={styles.trigger} aria-label="Инструменты" data-ui="tools-directory-trigger" variant="secondary" onClick={()=>setOpen(true)}><Wrench size={16} aria-hidden="true"/><span className={styles.triggerLabel}>Инструменты</span></Button><Dialog open={open} onOpenChange={setOpen} title="Инструменты приложения" description="Основные и дополнительные инструменты, доступные вашей роли.">
  <p className="fat-muted">Основные действия находятся в рабочих разделах. Здесь также доступны источники полей, дефекты импорта, прогнозы, правила и другие дополнительные операции.</p>
  <div className={styles.filters}><SearchInput label="Поиск инструмента" placeholder="Название или рабочее пространство" value={search} onValueChange={setSearch}/><label>Рабочее пространство<select value={space} onChange={e=>setSpace(e.target.value)}><option value="all">Все пространства</option>{groups.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label></div>
  <p className="fat-muted" role="status">Показано: {shown.length} из {available.length}</p>
  {shown.length?<div className={styles.groups}>{groups.map(([id,label])=>{const items=shown.filter(t=>t.space===id);return items.length?<section key={id}><h3>{label}</h3><ul>{items.map(tool=><li key={tool.id}><Link href={tool.href} onClick={()=>setOpen(false)}><span><strong>{tool.label}</strong><small>{tool.retained?'Дополнительный инструмент':'Рабочий раздел'}</small></span><ArrowUpRight size={16} aria-hidden="true"/></Link>{!tool.retained&&<Link className={styles.additional} href={'/tools/'+tool.id} onClick={()=>setOpen(false)}>Дополнительные операции</Link>}</li>)}</ul></section>:null})}</div>:<EmptyState title="Инструменты не найдены" description="Измените поиск или рабочее пространство." action={<Button type="button" variant="secondary" onClick={()=>{setSearch('');setSpace('all')}}>Сбросить фильтры</Button>}/>}
 </Dialog></>;
}
