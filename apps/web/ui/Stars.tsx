import {Star} from 'lucide-react';

/** Five stars, `value` of them filled. The accessible text is on the wrapper the caller provides. */
export function Stars({value,max=5,size=14}:{value:number;max?:number;size?:number}){
 const filled=Math.max(0,Math.min(max,Math.round(value)));
 return <span className="fat-star-row" aria-hidden="true">{Array.from({length:max},(_,i)=><Star key={i} size={size} strokeWidth={1.6} data-filled={i<filled||undefined}/>)}</span>;
}
