export type SupplyProduct={name:string;quantity:number|null;days_stock:string|null;lead_days:number|null;supplier_id:string|null};
export function supplyAnalytics(items:SupplyProduct[]){
 const needed=items.filter(p=>p.quantity!==null&&p.quantity>0);
 const known=needed.filter((p):p is SupplyProduct&{lead_days:number}=>p.days_stock!==null&&p.lead_days!==null);
 return {quantity:needed.reduce((s,p)=>s+p.quantity!,0),urgent:known.filter(p=>Number(p.days_stock)<=p.lead_days).length,noSupplier:needed.filter(p=>!p.supplier_id).length,
  ranking:[...known].sort((a,b)=>(Number(a.days_stock)-a.lead_days)-(Number(b.days_stock)-b.lead_days)).slice(0,6).map(p=>({name:p.name,value:Number(p.days_stock),comparison:p.lead_days,color:Number(p.days_stock)<=p.lead_days?'var(--chart-5)':'var(--chart-1)'}))};
}
export type OrderSummaryRow={status?:string;outstanding?:number|null;expected_on?:string|null};
export function orderSummary(rows:OrderSummaryRow[],asOf:string){
 const open=rows.filter(p=>p.status==='approved'||p.status==='in_transit');
 const today=asOf.slice(0,10);
 const pending=open.filter(p=>p.outstanding!=null&&p.outstanding>0);
 return {open:open.length,outstanding:pending.reduce((s,p)=>s+p.outstanding!,0),unknown:open.filter(p=>p.outstanding==null).length,overdue:pending.filter(p=>p.expected_on&&p.expected_on<today).length};
}
