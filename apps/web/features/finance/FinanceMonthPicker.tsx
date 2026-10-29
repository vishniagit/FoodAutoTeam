'use client';
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import s from './FinanceMonthPicker.module.css';
import {DateInput} from '../../ui';
export function FinanceMonthPicker(){
 const path=usePathname(),router=useRouter(),params=useSearchParams();
 const from=params.get('from')??'',to=params.get('to')??'';
 const lastDay=from?new Date(Date.UTC(Number(from.slice(0,4)),Number(from.slice(5,7)),0)).getUTCDate():0;
 const value=from.endsWith('-01')&&from.slice(0,7)===to.slice(0,7)&&to.endsWith('-'+String(lastDay).padStart(2,'0'))?from.slice(0,7):'';
 return <DateInput className={s.picker} label="Полный месяц" aria-label="Полный месяц расчёта" type="month" min="2000-01" max="2100-12" value={value} onChange={event=>{
  const month=event.target.value;if(!/^20\d{2}-\d{2}$/.test(month))return;
  const [year,number]=month.split('-').map(Number),last=new Date(Date.UTC(year,number,0)).getUTCDate();
  const next=new URLSearchParams(params);next.set('from',month+'-01');next.set('to',month+'-'+last);next.set('period','month');
  router.push(path+'?'+next.toString(),{scroll:false});
 }}/>;
}
