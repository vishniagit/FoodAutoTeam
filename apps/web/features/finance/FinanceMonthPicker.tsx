'use client';
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import s from './FinanceMonthPicker.module.css';
import {Select} from '../../ui';
const monthName=(month:string)=>new Intl.DateTimeFormat('ru-RU',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(month+'-01T00:00:00Z')).replace(/\s?г\.$/,'').replace(/^./,c=>c.toUpperCase());
/** The last four years of months, newest first, plus a selected month outside them. */
function months(selected:string){
 const now=new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}),list:string[]=[];
 for(let i=0;i<48;i++){const d=new Date(Date.UTC(Number(now.slice(0,4)),Number(now.slice(5,7))-1-i,1));list.push(d.toISOString().slice(0,7));}
 return selected&&!list.includes(selected)?[selected,...list]:list;
}
export function FinanceMonthPicker(){
 const path=usePathname(),router=useRouter(),params=useSearchParams();
 const from=params.get('from')??'',to=params.get('to')??'';
 const lastDay=from?new Date(Date.UTC(Number(from.slice(0,4)),Number(from.slice(5,7)),0)).getUTCDate():0;
 const value=from.endsWith('-01')&&from.slice(0,7)===to.slice(0,7)&&to.endsWith('-'+String(lastDay).padStart(2,'0'))?from.slice(0,7):'';
 return <Select className={s.picker} label="Полный месяц" hideLabel aria-label="Полный месяц расчёта" value={value} onChange={event=>{
  const month=event.target.value;if(!/^20\d{2}-\d{2}$/.test(month))return;
  const [year,number]=month.split('-').map(Number),last=new Date(Date.UTC(year,number,0)).getUTCDate();
  const next=new URLSearchParams(params);next.set('from',month+'-01');next.set('to',month+'-'+last);next.set('period','month');
  router.push(path+'?'+next.toString(),{scroll:false});
 }}>{!value&&<option value="">Полный месяц…</option>}{months(value).map(month=><option key={month} value={month}>{monthName(month)}</option>)}</Select>;
}
