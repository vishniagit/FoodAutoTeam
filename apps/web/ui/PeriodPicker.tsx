'use client';
import {CalendarDays,Check} from 'lucide-react';
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import {ActionMenu} from './FormControls';
import {useMarketplaceLayout} from './MarketplaceLayoutContext';
export function usePeriod(){const params=useSearchParams();const since=params.get('from'),until=params.get('to');return since&&until?'&since='+encodeURIComponent(since)+'&until='+encodeURIComponent(until):'';}
export function PeriodPicker({standalone=false}:{standalone?:boolean}={}){
 const managed=useMarketplaceLayout();
 const params=useSearchParams(),router=useRouter(),path=usePathname(),current=params.get('period')??(params.get('from')&&params.get('to')?'custom':'30');
 const periods=[{days:7,label:'7 дней'},{days:30,label:'30 дней'},{days:90,label:'90 дней'},{days:0,label:'Текущий месяц'}];
 const label=periods.find(period=>String(period.days)===current)?.label??(params.get('from')&&params.get('to')?params.get('from')+' — '+params.get('to'):'Выбрать период');
 const choose=(days:number)=>{const end=new Date(),endDay=end.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}),startDay=days===0?endDay.slice(0,8)+'01':new Date(Date.parse(endDay+'T12:00:00Z')-(days-1)*86400000).toISOString().slice(0,10),next=new URLSearchParams(params);next.set('period',String(days));next.set('from',startDay);next.set('to',endDay);router.push(path+'?'+next.toString(),{scroll:false});};
 return managed&&!standalone?null:<ActionMenu label={<><CalendarDays size={16} aria-hidden="true"/>{label}</>} ariaLabel={'Период: '+label} small={false} items={periods.map(period=>({key:String(period.days),label:<>{period.label}{String(period.days)===current&&<Check size={14} aria-label="Выбран"/>}</>,onSelect:()=>choose(period.days)}))}/>;
}
