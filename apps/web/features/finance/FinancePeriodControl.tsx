'use client';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {CalendarDays} from 'lucide-react';
import {DateInput} from '../../ui';
import styles from './Pnl.module.css';

/** One localized month label for P&L and offer economics; navigation still checks unsaved input. */
export function FinancePeriodControl({month,beforeNavigate}:{month:string;beforeNavigate?:()=>boolean}){
 const path=usePathname(),[chosen,setChosen]=useState(month),ref=useRef<HTMLDetailsElement>(null);
 const valid=/^(20\d{2}|2100)-(0[1-9]|1[0-2])$/.test(chosen);
 const label=/^(20\d{2}|2100)-(0[1-9]|1[0-2])$/.test(month)?new Intl.DateTimeFormat('ru-RU',{year:'numeric',month:'long',timeZone:'UTC'}).format(new Date(month+'-01T00:00:00Z')):month;
 return <details ref={ref} className={styles.month} onKeyDown={event=>{if(event.key==='Escape'){event.preventDefault();ref.current!.open=false;ref.current!.querySelector('summary')?.focus()}}}>
  <summary className="fat-button fat-button-secondary" role="button" aria-label={'Месяц: '+label}><CalendarDays size={16} aria-hidden="true"/>{label}</summary>
  <div className={styles.monthPanel}><DateInput label="Месяц P&L" type="month" min="2000-01" max="2100-12" value={chosen} onChange={event=>setChosen(event.target.value)} onKeyDown={event=>{if(event.key==='Enter')event.preventDefault()}}/>
   {valid&&<Link className="fat-button fat-button-primary" href={path+'?month='+chosen} onClick={event=>{if(beforeNavigate&&!beforeNavigate()){event.preventDefault();return}ref.current!.open=false}}>Открыть месяц</Link>}
  </div>
 </details>;
}
