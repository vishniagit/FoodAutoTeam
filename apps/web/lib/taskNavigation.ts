/** Only task queue filters may be carried into a direct task link. */
export function taskQueueHref(value:string|null){
 const source=new URLSearchParams(value??''),safe=new URLSearchParams();
 for(const key of ['scope','view','layout','role','source','status','q','sort']){const item=source.get(key);if(item)safe.set(key,item)}
 return '/tasks'+(safe.size?'?'+safe:'');
}
