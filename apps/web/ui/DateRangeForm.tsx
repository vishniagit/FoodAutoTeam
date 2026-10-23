'use client';
import {useState} from 'react';
import {Button} from './index';
import styles from './DateRangeForm.module.css';
type Props={since:string;until:string;max:string;pending?:boolean;onApply:(since:string,until:string)=>void};
export function DateRangeForm(props:Props){return <RangeSession key={props.since+'|'+props.until} {...props}/>;}
function RangeSession({since,until,max,pending,onApply}:Props){
 const [from,setFrom]=useState(since),[to,setTo]=useState(until),[error,setError]=useState('');
 function apply(){if(from>to){setError('Дата начала должна быть не позже даты окончания.');return;}if(to>max||(Date.parse(to)-Date.parse(from))/86400000>365){setError('Выберите период до 366 дней, без будущих дат.');return;}setError('');onApply(from,to);}
 function quick(days:number){const end=new Date(Date.parse(max)-86400000),start=new Date(end.getTime()-(days-1)*86400000);onApply(start.toISOString().slice(0,10),end.toISOString().slice(0,10));}
 return <section className={styles.panel} aria-label="Период динамики продаж"><form className={styles.form} onSubmit={event=>{event.preventDefault();apply();}}>
  <label>Дата начала<input aria-label="Дата начала" type="date" required value={from} max={max} disabled={pending} onChange={event=>{setFrom(event.target.value);setError('');}}/></label>
  <label>Дата окончания<input aria-label="Дата окончания" type="date" required value={to} max={max} disabled={pending} onChange={event=>{setTo(event.target.value);setError('');}}/></label>
  <Button variant="secondary" disabled={pending} type="submit">Применить период</Button>
 </form><div className={styles.quick} role="group" aria-label="Быстрый выбор периода">{[7,28,90].map(days=><Button key={days} type="button" variant="ghost" size="small" disabled={pending} onClick={()=>quick(days)}>{days} дней</Button>)}<span>Сравнение с предыдущим периодом той же длины · только активные товары</span></div>{error&&<p role="alert" className={styles.error}>{error}</p>}</section>;
}
