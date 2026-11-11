export type WbSummary={revenue:string;sales_amount:string;returns_amount:string;payout:string;deductions:string;deduction_pct:number|null;compensation:string;sold:number;returned:number;operations:number;cogs:string|null;profit:string|null;margin:number|null;cost_complete:boolean;unit_basis_known?:boolean;components:Record<string,string>};
export type WbProduct=WbSummary&{key:string;id:string|null;code:string;name:string;photo_url:string|null;linked:boolean};
export type WbReport={key:string;id:string;account_id:string;account:string;since:string;until:string;currency:string;type:number;rows:number;total?:WbSummary};
export type WbOverview={connected:boolean;ready:boolean;since:string;until:string;currency:string;selected_report:string|null;
 source:{origin?:'cabinet'|'api';enabled:boolean;updated_at:string|null;status:string;pages:number;loaded_rows:number;next_attempt_at:string|null;error:string|null};
 accounts:{id:string;label:string}[];currencies:string[];reports:WbReport[];quality:string[];total:WbSummary|null;
 daily:(WbSummary&{day:string})[];weeks:(WbSummary&{since:string;until:string})[];products:WbProduct[];
 lines:{key:string;label:string;amount:string;share:number|null}[];shared_payout:string|null};
export type WbOperation={key:string;id:string;day:string;report_key:string;report_id:string;account:string;sku_id:string|null;code:string;name:string;external_sku:string;operation:string;document:string;quantity:number;revenue:string;payout:string;components:Record<string,string>;transport_reference:string};
export type WbJournal={ready:boolean;currency:string;total:number;offset:number;limit:number;items:WbOperation[];has_more:boolean};
export type WbView='overview'|'reports'|'products'|'operations';
export const WB_GROUPS:Record<string,string>={commission:'Комиссия WB',acquiring:'Платёжные услуги',logistics:'Доставка и возвраты',storage:'Хранение',acceptance:'Обработка и приёмка',penalties:'Штрафы',ads:'Продвижение',loyalty:'Программа лояльности',other:'Прочие удержания',compensation:'Компенсации и корректировки'};
export const wbMoney=(value:string|number|null|undefined,currency='RUB')=>value==null?'—':new Intl.NumberFormat('ru-RU',{style:'currency',currency,maximumFractionDigits:2}).format(Number(value));
export const wbDay=(value:string)=>new Date(value.slice(0,10)+'T12:00:00Z').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export const wbMoment=(value:string|null)=>value?new Date(value).toLocaleString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})+' МСК':'ещё не было';
export function wbFilters(params:URLSearchParams){const result=new URLSearchParams();for(const[from,to]of[['from','since'],['to','until'],['report','report'],['currency','currency'],['account_id','account_id']]){const value=params.get(from);if(value)result.set(to,value)}return result;}
export function wbReportHref(report:WbReport,view:WbView='overview'){const params=new URLSearchParams({from:report.since,to:report.until,report:report.key,currency:report.currency});return '/finance/wb'+(view==='overview'?'':'/'+view)+'?'+params;}
