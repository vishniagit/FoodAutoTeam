export function notificationHref(item:{kind:string;object_ref:string}){
 const id=encodeURIComponent(item.object_ref);
 if(item.kind==='discovery.completed')return '/products/discovery?research='+id;
 return item.kind.startsWith('task.')?'/tasks/'+id:'/tasks';
}
