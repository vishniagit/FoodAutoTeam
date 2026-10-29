export type ExpenseMode='fact'|'plan';
export type ExpenseScenario={mode:ExpenseMode;configured?:number;applied?:number;blocked?:number};
export const expenseFields=[
 {key:'commission_pct',expense:'commission',label:'Комиссия, %',basis:'percent'},
 {key:'acquiring_pct',expense:'acquiring',label:'Эквайринг, %',basis:'percent'},
 {key:'ads_pct',expense:'ads',label:'Реклама площадки, %',basis:'percent'},
 {key:'logistics_per_unit',expense:'logistics',label:'Логистика, ₽/ед.',basis:'unit'},
 {key:'storage_per_unit',expense:'storage',label:'Хранение, ₽/ед.',basis:'unit'},
 {key:'other_per_unit',expense:'other',label:'Прочие расходы площадки, ₽/ед.',basis:'unit'},
] as const;
export type ExpenseField=typeof expenseFields[number]['key'];
export type ExpensePlan={id:string;revision:number;effective_on:string;source_ref:string;overrides:Record<ExpenseField,string|null>};
export type ExpenseDetail={key:string;label:string;amount:string|null;actual_amount:string|null;share:string|null;per_unit:string|null;actual_share:string|null;actual_per_unit:string|null;planned:boolean};
export type UnitExpenseRow={id:string|null;code:string;name:string;provider:string;units:number|null;seller_price:string|null;payout:string|null;cost:string|null;profit:string|null;margin:number|null;includes_logistics:boolean;period_revenue:string;period_profit:string|null;source_complete:boolean;expense_details:ExpenseDetail[];plan:ExpensePlan|null;scenario_state:'fact'|'plan'|'blocked';scenario_reason:string|null;ads_override_allowed:boolean};
export type UnitExpenseReport={since:string;until:string;mode:ExpenseMode;items:UnitExpenseRow[];scenario:ExpenseScenario;can_write:boolean;shared:{provider:string;amount:string;label:string}[];quality:{key:string;title:string}[];note:string};
export const expenseRowKey=(row:UnitExpenseRow)=>row.provider+':'+(row.id??row.code);
export function expenseModeHref(href:string,mode:ExpenseMode,period?:{since:string;until:string}){
 const params=new URLSearchParams();if(mode==='plan')params.set('expenses','plan');
 if(period){params.set('from',period.since);params.set('to',period.until)}
 return href+(params.size?'?'+params:'');
}
