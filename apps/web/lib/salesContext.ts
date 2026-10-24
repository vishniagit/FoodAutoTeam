type Params={get:(key:string)=>string|null};
export function salesRange(params:Params){const since=params.get('from'),until=params.get('to');if(!since||!until||!/^\d{4}-\d{2}-\d{2}$/.test(since)||!/^\d{4}-\d{2}-\d{2}$/.test(until)||since>until)return null;if([since,until].some(v=>!Number.isFinite(Date.parse(v))||new Date(v).toISOString().slice(0,10)!==v))return null;return {since,until};}
/** Reports support at most 31 days; retain a longer request for an explicit explanation. */
export function salesHref(target:string,path:string,params:Params){
 if(!['/sales','/sales/report'].includes(path)||!['/sales','/sales/report'].includes(target))return target;
 const range=salesRange(params);if(!range)return target;
 const query=new URLSearchParams({from:range.since,to:range.until});const period=params.get('period');if(period)query.set('period',period);const provider=params.get('provider');if(provider==='wb'||provider==='ozon'||provider==='ym')query.set('provider',provider);return target+'?'+query;
}
