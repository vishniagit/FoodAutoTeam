'use client';
import {CalendarDays,Check} from 'lucide-react';
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import {ActionMenu} from './FormControls';
export function usePeriod(){const params=useSearchParams();const since=params.get('from'),until=params.get('to');return since&&until?'&since='+encodeURIComponent(since)+'&until='+encodeURIComponent(until):'';}
export function PeriodPicker(){
 const params=useSearchParams(),router=useRouter(),path=usePathname(),current=params.get('period')??'30';
 const periods=[{days:7,label:'7 дней'},{days:30,label:'30 дней'},{days:90,label:'90 дней'}];
 const label=periods.find(period=>String(period.days)===current)?.label??(params.get('from')&&params.get('to')?params.get('from')+' — '+params.get('to'):'Выбрать период');
 const choose=(days:number)=>{const end=new Date(),start=new Date(end.getTime()-(days-1)*86400000),next=new URLSearchParams(params);next.set('period',String(days));next.set('from',start.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}));next.set('to',end.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}));router.push(path+'?'+next.toString(),{scroll:false});};
 return <ActionMenu label={<><CalendarDays size={16} aria-hidden="true"/>{label}</>} ariaLabel={'Период: '+label} small={false} items={periods.map(period=>({key:String(period.days),label:<>{period.label}{String(period.days)===current&&<Check size={14} aria-label="Выбран"/>}</>,onSelect:()=>choose(period.days)}))}/>;
}
