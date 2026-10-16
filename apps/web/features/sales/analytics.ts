export type SalesProduct={name:string;revenue:string;previous_revenue:string};
export type SalesFocus='impact'|'growth'|'drop';
export function salesMovement(products:SalesProduct[],focus:SalesFocus='impact'){
 const rows=products.map(p=>({name:p.name,value:Number(p.revenue)-Number(p.previous_revenue)}));
 return rows.filter(p=>focus==='growth'?p.value>0:focus==='drop'?p.value<0:p.value!==0)
  .sort((a,b)=>focus==='growth'?b.value-a.value:focus==='drop'?a.value-b.value:Math.abs(b.value)-Math.abs(a.value)).slice(0,6);
}
export function salesSummary(products:SalesProduct[],since:string,until:string,net:string){
 const days=Math.round((Date.parse(until+'T00:00:00Z')-Date.parse(since+'T00:00:00Z'))/86400000)+1;
 return {days,daily:Number.isFinite(days)&&days>0?Number(net)/days:null,growth:products.filter(p=>Number(p.revenue)>Number(p.previous_revenue)).length,drop:products.filter(p=>Number(p.revenue)<Number(p.previous_revenue)).length};
}
