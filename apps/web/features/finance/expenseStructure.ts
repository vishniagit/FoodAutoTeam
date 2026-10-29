import {helpMoney,type HelpId,type HelpReference} from '../../lib/contextHelp';
import type {ExpenseScenario} from './expensePlans';
export type StructureRow={key:string;group:string;label:string;amount:string|null;share:string|null;per_unit:string|null;previous_share:string|null;source:string;complete:boolean;estimate?:boolean;included?:boolean;coverage?:string|null;href?:string;providers?:{provider:string;amount:string;revenue:string;share:string|null;complete:boolean;estimate:boolean;per_unit?:string|null;previous_share?:string|null}[]};
export type StructureGroup={key:string;label:string;amount:string|null;share:string|null;previous_share?:string|null;source:string;complete:boolean};
type Total={revenue:string;units:number;profit_net:string|null;profit_net_known:string|null;profit_net_share:string|null;profit_net_known_share:string|null;cost_coverage:string|null;ads_source:string};
export type StructurePeriod={since:string;until:string;rows:StructureRow[];total:Total;quality:{key:string;title:string;href?:string}[];partial:boolean};
export type ExpenseStructureReport=StructurePeriod&{group_totals:StructureGroup[];groups:{key:string;label:string}[];previous:{since:string;until:string;total:Total};months:StructurePeriod[];payroll_access:boolean;scenario?:ExpenseScenario};
export const structureHelpIds={marketplace:'finance-structure.marketplace',goods:'finance-structure.goods',promotion:'finance-structure.promotion',execution:'finance-structure.execution',team:'finance-structure.team',office:'finance-structure.office',tax:'finance-structure.tax',financial:'finance-structure.financial',unclassified:'finance-structure.unclassified',business:'finance-structure.business',profit:'finance-structure.profit'} as const satisfies Record<string,HelpId>;
export function structureHelp(data:StructurePeriod,row:StructureGroup|StructureRow,denominator:string|null=data.total.revenue):HelpReference{return {id:structureHelpIds[row.key as keyof typeof structureHelpIds]??structureHelpIds[(row as StructureRow).group as keyof typeof structureHelpIds]??'finance-structure.overview',context:{value:row.amount,unit:'money',since:data.since,until:data.until,source:row.source,complete:row.complete,calculation:row.amount!=null&&row.share!=null?helpMoney(row.amount)+' / '+helpMoney(denominator)+' × 100 % = '+shareLabel(row.share):undefined,warnings:data.quality.map(q=>q.title)}}}
export const shareLabel=(value:string|null|undefined)=>value==null?'—':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(Number(value))+' %';
export function shareChange(value:string|null|undefined,previous:string|null|undefined){return value==null||previous==null?null:Number(value)-Number(previous)}
/** Cumulative percentages are chart geometry only; money and profit come from the API. */
export function waterfallRows(data:ExpenseStructureReport){
 let balance=100;
 return [{key:'revenue',label:'Выручка',share:'100',amount:data.total.revenue,source:'Начисления площадок',complete:true,range:[0,100]},
  ...data.group_totals.filter(g=>g.key!=='business').map(g=>{const from=balance;if(g.share!=null)balance-=Number(g.share);return {...g,range:[Math.min(from,balance),Math.max(from,balance)]}}),
  {key:'profit',label:'Осталось',share:data.total.profit_net_share,amount:data.total.profit_net,source:'После всех расходов',complete:data.total.profit_net!=null,range:data.total.profit_net_share==null?[0,0]:[Math.min(0,Number(data.total.profit_net_share)),Math.max(0,Number(data.total.profit_net_share))]}];
}
