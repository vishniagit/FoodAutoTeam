'use client';
import {useState} from 'react';
import Link from 'next/link';
import {Button} from '../../ui';
import {SearchInput} from '../../ui/SearchInput';
import {textMatches} from '../../lib/textSearch';
import type {SignalGroup as Group} from './taskModel';
import styles from './SignalGroup.module.css';

export function SignalGroup({group}:{group:Group}){
 const [search,setSearch]=useState(''),[limit,setLimit]=useState(15);
 const rows=group.items.filter(row=>textMatches(search,row.label));
 return <section className={styles.panel} aria-label="Состав сводной задачи"><h3>{group.title}</h3><p>Позиций: {group.items.length}.{group.week?' Неделя с '+group.week+'.':''} Основания и действия по каждой позиции приведены ниже.</p>
  <SearchInput label="Поиск в сводной задаче" value={search} onValueChange={value=>{setSearch(value);setLimit(15)}} placeholder="Товар или причина"/>
  <ul>{rows.slice(0,limit).map((row,index)=><li key={row.ref+':'+index} data-ui="record-card"><p>{row.label}</p>{row.observed===false&&<small>Нужно обновить данные по позиции. Сохранено последнее основание.</small>}<Link href={row.href}>Открыть данные</Link></li>)}</ul>
  {!rows.length&&<p>По этому запросу ничего не найдено.</p>}
  {limit<rows.length&&<Button variant="secondary" onClick={()=>setLimit(limit+15)}>Показать ещё 15</Button>}
 </section>;
}
