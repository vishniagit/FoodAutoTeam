'use client';
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import {Button} from '../../ui';
import {type ExpenseMode,type ExpenseScenario} from './expensePlans';
import s from './ExpensePlans.module.css';

export function useExpenseBasis(){
 const params=useSearchParams(),router=useRouter(),path=usePathname();
 const mode:ExpenseMode=params.get('expenses')==='plan'?'plan':'fact';
 const change=(value:ExpenseMode)=>{const next=new URLSearchParams(params.toString());if(value==='plan')next.set('expenses','plan');else next.delete('expenses');router.push(path+(next.size?'?'+next:''),{scroll:false})};
 return {mode,change};
}
export function ExpenseBasis({mode,onChange,scenario}:{mode:ExpenseMode;onChange:(mode:ExpenseMode)=>void;scenario?:ExpenseScenario}){
 return <section className={s.basis} aria-label="Основание расходов"><div className={s.switch} role="group" aria-label="Режим расходов">
  <Button variant="secondary" type="button" aria-pressed={mode==='fact'} onClick={()=>onChange('fact')}>Текущие условия</Button>
  <Button variant="secondary" type="button" aria-pressed={mode==='plan'} onClick={()=>onChange('plan')}>Плановые расходы</Button>
 </div><p>{mode==='fact'?'Фактические удержания из финансовых отчётов за выбранный период.':<>Расчёт выбранного периода при плановых ставках. Цены и объёмы продаж сохранены; незаданные статьи берутся из отчётов. {scenario&&<>Применено планов: {scenario.applied??0} из {scenario.configured??0}.{!!scenario.blocked&&<> Не рассчитано: {scenario.blocked}.</>}</>}</>}</p>
 {mode==='plan'&&scenario?.configured===0&&<p role="status">Плановые ставки ещё не заданы. Откройте «Расходы и план» у нужного товара в юнит-экономике.</p>}
 </section>;
}
