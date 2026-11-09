export const expenseRoot='/v2/finance/expense-requests';
export const managementRoot='/v2/finance/management';

export type FinanceWarning={code:string;title:string;href?:string|null};
export type CashCalendarEntry={id:string;day:string;label:string;amount:string;direction:'in'|'out';source:string;confidence:'confirmed'|'expected'|'unverified';href:string|null};
export type CashCalendarWeek={since:string;until:string;income:string;outgoing:string;net:string;balance:string|null;entries:CashCalendarEntry[]};
export type CashCalendar={since:string;until:string;as_of:string;opening_balance:string|null;opening_complete:boolean;complete:boolean;warnings:FinanceWarning[];weeks:CashCalendarWeek[];unscheduled?:{id:string;label:string;amount:string;source:string;confidence:'expected'|'unverified';href:string|null}[]};
export type ExpenseAllocation={month:string;amount:string};
export type ExpenseSchedule={id:string;label:string;due_on:string;amount:string};
export type ExpensePayment={id:string;cash_entry_id:string;cash_version:number;amount:string;paid_on:string;stage_id:string|null;void:boolean};
export type ExpenseAccrual={id:string;month:string;amount:string;pnl_code:string};
export type ExpenseDraft={title:string;counterparty:string;amount:string;currency:'RUB';pnl_code:string;allocations:ExpenseAllocation[];payment_schedule:ExpenseSchedule[];source_note:string;documents:string[];correction_of:string|null;is_payroll:boolean};
export type ExpenseRequest=ExpenseDraft&{id:string;version:number;status:string;approval_id:string|null;approval_version:number|null;paid:string;remaining:string;net_amount:string;overpaid:string;payment_request_id:string;accruals:ExpenseAccrual[];payments:ExpensePayment[];created_at:string;updated_at:string;can:{edit:boolean;submit:boolean;confirm:boolean;cancel:boolean;pay:boolean;correct:boolean}};
export type ExpenseOptions={pnl_codes:{code:string;label:string}[];currency:'RUB';can_payroll:boolean;can_write:boolean};
export type ExpensePage={items:ExpenseRequest[];offset:number;limit:number;has_more:boolean};
export type ExpenseHistory={id:string;revision:number;action:string;reason:string;created_at:string;snapshot:ExpenseRequest};
export type ExpenseCashOption={id:string;version:number;paid_on:string;amount:string;available:string;category:string;counterparty:string};
export type ExpenseReportItem={id:string;title:string;counterparty:string;status:string;amount:string;approved_amount:string;accrued_amount:string;paid_amount:string;remaining_amount:string;overdue_amount:string;href:string;source:'expense_request'|'purchase_order'};
export type ExpenseExecutionReport={since:string;until:string;totals:{requested:string;approved:string;accrued:string;paid:string;remaining:string;overdue:string};items:ExpenseReportItem[]};
export const expenseStatuses:Record<string,string>={draft:'Черновик',submitted:'На согласовании',approved:'Согласована',rejected:'Отклонена',confirmed:'Начислена',cancelled:'Отменена',aggregate:'Сводно'};

export const financeDay=()=>new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
export const financeMonth=()=>financeDay().slice(0,7);
export const financeMoney=(value:string|null|undefined)=>value==null?'—':new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',minimumFractionDigits:0,maximumFractionDigits:2}).format(Number(value));
export const financeDate=(value:string)=>{
 const timestamp=value.includes('T'),instant=timestamp?new Date(/[Zz]|[+-]\d\d:\d\d$/.test(value)?value:value+'Z'):new Date(value.slice(0,10)+'T12:00:00Z');
 return new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'short',year:'numeric',timeZone:timestamp?'Europe/Moscow':'UTC'}).format(instant);
};

/** Input normalization is exact; floating point is used only by the formatter. */
export function financeCents(value:string):bigint|null{
 const cleaned=value.trim().replace(/[\s\u00a0\u202f]/g,'').replace(',','.').replace(/^−/,'-').replace(/^\+/, '');
 if(!/^-?\d{1,16}(?:\.\d{1,2})?$/.test(cleaned))return null;
 const negative=cleaned.startsWith('-'),[whole,fraction='']=cleaned.replace(/^-/, '').split('.');
 return (BigInt(whole)*100n+BigInt(fraction.padEnd(2,'0')))*(negative?-1n:1n);
}
export function centsString(value:bigint){const negative=value<0n,amount=negative?-value:value;return (negative?'-':'')+(amount/100n)+'.'+String(amount%100n).padStart(2,'0')}
export function exactMoney(value:string){const cents=financeCents(value);return cents===null?null:centsString(cents)}
export function financeSum(values:string[]){let total=0n;for(const value of values){const amount=financeCents(value);if(amount===null)return null;total+=amount}return centsString(total)}
export function safeFinanceHref(href:string|null|undefined){return href?.startsWith('/')&&!href.startsWith('//')?href:null}
