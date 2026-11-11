import type {FinanceOverview} from './Finance';

export type ProductMetric='profit'|'revenue'|'loss';
export function financeAnalytics(data:FinanceOverview){
 const products=data.products.filter(p=>!p.shared);
 const known=products.filter(p=>p.profit!==null);
 return {
  units:products.some(p=>p.units===null)?null:products.reduce((sum,p)=>sum+(p.units??0),0),
  profitable:known.filter(p=>Number(p.profit)>0).length,
  losses:known.filter(p=>Number(p.profit)<0).length,
  unknown:products.length-known.length,
  margin:data.total.profit!==null&&Number(data.total.revenue)>0?Number(data.total.profit)*100/Number(data.total.revenue):null,
  providers:data.providers.map(p=>({name:`${p.name} · ${p.label}`,revenue:Number(p.revenue),payout:p.payout_known===false?null:Number(p.payout)})),
  // API amounts are signed: deductions are negative, refunds are positive.
  fees:data.groups.map(g=>({name:g.label,amount:-data.providers.reduce((sum,p)=>sum+Number(p.lines.find(l=>l.key===g.key)?.amount??0),0)})).filter(g=>g.amount!==0).sort((a,b)=>Math.abs(b.amount)-Math.abs(a.amount)),
 };
}
export function rankedProducts(data:FinanceOverview,metric:ProductMetric){
 return data.products.filter(p=>!p.shared&&(metric==='revenue'||p.profit!==null)&&(metric!=='loss'||Number(p.profit)<0))
  .map(p=>({name:p.name,code:p.code,id:p.id,value:Number(metric==='revenue'?p.revenue:p.profit)}))
  .filter(p=>p.value!==0).sort((a,b)=>metric==='loss'?a.value-b.value:b.value-a.value).slice(0,6);
}
