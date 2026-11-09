import {dayRange} from '../../lib/format';
export type PnlSettings={recognition_basis:'accrual';tax_regime:string;vat_status:'unknown'|'payer'|'not_payer';tax_rate:string|null;vat_rate:string|null;tax_effective_from:string|null;business_expenses_confirmed:boolean;delivery_treatment:'unconfirmed'|'journal_opex'|'included_in_cogs';self_buyouts:'unconfirmed'|'as_source'|'manual_adjusted';accounting_note:string};
export type PnlManual={mode:'auto'|'add'|'replace';amount:string|null;source_note:string;verified:boolean;source_proof?:string|null};
export type PnlIssue={code:string;title:string;href:string};
export type PnlCustom={article_id:string;catalog_version:number;name:string;parent_code:string;group:string;sign:number;effect:'additional'|'detail';amount:string|null;source_note:string;verified:boolean;source_proof:string|null};
export type PnlArticle={id:string;name:string;parent_code:string;active:boolean;version:number};
export type PnlCatalog={items:PnlArticle[];parents:{code:string;label:string;group:string;sign:number}[]};
export type PnlRow={plan?:string|null;forecast?:string|null;manual_stale?:boolean;allocation?:Record<string,string>|null;parent_code?:string;contributing?:boolean;source_proof?:string;custom?:PnlCustom;breakdown?:{codes:string[];known_amount:string;remainder:string|null;complete:boolean;warning:string|null};code:string;label:string;group:string;sign:number;auto:{amount:string|null;complete:boolean;source:string;href:string;basis_hash?:string;calculation?:string;issues?:PnlIssue[];details_note?:string;details?:{label:string;amount:string|null;note?:string;href?:string}[]};manual:PnlManual;amount:string|null;complete:boolean;status?:'missing'|'partial'|'complete'|'confirmed_zero';issues?:PnlIssue[]};
export type PnlTotal={plan?:string|null;forecast?:string|null;key:string;label:string;amount:string|null;draft_amount:string;complete:boolean;formula:string;row_codes?:string[];known_count?:number};
export type PnlChannels={accounts:{id:string;label:string;provider:string;complete:boolean}[];rows:{code:string;label:string;sign:number;values:Record<string,string|null>;unallocated:string|null;amount:string|null;complete:boolean}[];result:Record<string,string>;missing:string[];note:string};
export type PnlAttachment={id:string;file_name:string;size:number;code:string;created_at:string};
export type PnlReadinessAxis={state:string;label:string;description:string};
export type PnlReadinessState={version:number;conclusion:string;period:{state:'future'|'open'|'ended';as_of:string;expected_through:string|null};
 sources:PnlReadinessAxis&{items:{key:string;label:string;provider:string;state:string;sales_kind:string;sales_through:string|null;finance_through:string|null;expected_through:string|null;finance_due_through:string|null;href:string}[];normalization?:{revision:string;checked_rows:number;stale_rows:number;delta:string;errors:unknown}|null};
 review:PnlReadinessAxis&{saved:boolean;calculated_rows:number;total_rows:number;manual_rows:number;verified_manual_rows:number};
 reconciliation:PnlReadinessAxis&{internal:{state:string;label:string};external:{state:string;label:string}};
 closure:PnlReadinessAxis&{can_close:boolean;blockers_count:number};
 bank:{last_imported_at:string|null;statement_last_operation_on:string|null;ledger_last_operation_on:string|null;verified_through:string|null};
 actions:{key:string;title:string;href:string}[]};
export type PnlReport={readiness?:PnlReadinessState;id?:string|null;budget?:{version:number;lines:Record<string,string>;approved?:{version:number;lines:Record<string,string>;approved_at:string;reason:string}|null};forecast?:{version:number;lines:Record<string,string>;history_count:number;automatic_lines?:Record<string,string>;commitments?:Record<string,string>;effective_lines?:Record<string,string>;stale?:boolean;source_proof?:string|null;current_source_proof?:string;history?:{version:number;lines:Record<string,string>;reason:string;created_at:string}[]};channels?:PnlChannels;attachments?:PnlAttachment[];layout?:{kind:'row'|'total';code:string}[];month:string;since:string;until:string;as_of:string;version:number;status:'draft'|'closed';settings:PnlSettings;source_hash:string;rows:PnlRow[];totals:PnlTotal[];quality:{key:string;label:string;complete:boolean;state?:string;description:string;href:string}[];bank_tax_payments:string|null;payroll_access:boolean;cost_method:string;blockers:{key:string;title:string;href?:string}[];can_close:boolean;can_write:boolean;can_transition?:boolean;history_count:number};
export type PnlPeriodValue={amount:string|null;draft_amount?:string|null;complete:boolean;known_count?:number|null;plan?:string|null;forecast?:string|null};
export type PnlChanges={items:{id:string;version:number;created_at:string;actor:string;reason?:string|null;changes:{code:string;before:unknown;after:unknown}[]}[]};
export type PnlPeriod={since:string;until:string;months:{month:string;status:'draft'|'closed';can_close:boolean;readiness?:PnlReadinessState;rows:Record<string,PnlPeriodValue>;totals:Record<string,PnlPeriodValue>}[];rows:{code:string;label:string;sign:number;group:string}[];stages:{key:string;label:string}[];total:{rows:Record<string,PnlPeriodValue>;totals:Record<string,PnlPeriodValue>}};
export const pnlTabs=[['','P&L'],['/period','Динамика'],['/auto','Источники'],['/manual','Заполнение'],['/plan','План'],['/readiness','Закрытие месяца']] as const;
const utc=(day:string)=>new Date(day+'T00:00:00Z');
const valid=(day:string)=>/^\d{4}-\d{2}-\d{2}$/.test(day)&&!Number.isNaN(utc(day).getTime());
/** «октябрь 2026»; short — «окт 2026» for narrow column headers. Unknown input is returned as is. */
export function monthName(month:string,short=false){if(!valid(month+'-01'))return month;return new Intl.DateTimeFormat('ru-RU',{month:short?'short':'long',year:'numeric',timeZone:'UTC'}).format(utc(month+'-01')).replace(/\s?г\.$/,'').replace('.','')}
/** «26 октября». */
export function dayName(day:string){return valid(day)?new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',timeZone:'UTC'}).format(utc(day)):day}
/** «1–31 октября 2026». */
export {dayRange};
/** «авг — окт 2026» or «ноя 2025 — окт 2026». */
export function monthRange(since:string,until:string){if(since===until)return monthName(since,true);const a=monthName(since,true),b=monthName(until,true);return since.slice(0,4)===until.slice(0,4)?a.replace(/\s\d{4}$/,'')+' — '+b:a+' — '+b}

/** Short article names shared by the month table, the period view and imports. */
export const short:Record<string,string>={sales:'Продажи',other_income:'Прочие доходы',cogs:'Себестоимость продаж',marketplace_costs:'Расходы площадок',compensation:'Компенсации',advertising:'Реклама',company_opex:'Команда, офис и сервисы',fulfillment:'Фулфилмент',delivery:'Доставка до МП',writeoffs:'Списания и брак',depreciation:'Амортизация',interest:'Проценты и комиссии',taxes:'Начисленные налоги',vat_adjustment:'Корректировка НДС'};
/** Result labels as the month table shows them. */
export const stageLabel=(key:string,label:string)=>key==='ebitda'?'EBITDA':key==='operating_profit'?'Операционная прибыль':label;
/** Mirrors STAGES in apps/api/services/pnl.py: each result follows the groups it closes. */
export const stageGroups:Record<string,string[]>={net_revenue:['revenue'],gross_profit:['goods'],contribution:['marketplace','promotion'],ebitda:['company'],operating_profit:['depreciation'],before_tax:['financing'],net_profit:['tax']};
/** Rows and results in report order; rows of an unknown group stay before the last result. */
export function periodLayout<R extends {code:string;group:string},S extends {key:string}>(rows:R[],stages:S[]):({kind:'row';row:R}|{kind:'stage';stage:S})[]{
 const placed=new Set<string>(),result:({kind:'row';row:R}|{kind:'stage';stage:S})[]=[];
 stages.forEach((stage,index)=>{
  const last=index===stages.length-1;
  for(const row of rows)if(!placed.has(row.code)&&(last||stageGroups[stage.key]?.includes(row.group))){placed.add(row.code);result.push({kind:'row',row})}
  result.push({kind:'stage',stage});
 });
 for(const row of rows)if(!placed.has(row.code))result.push({kind:'row',row});
 return result;
}
