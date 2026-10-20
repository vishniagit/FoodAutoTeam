import {Star} from 'lucide-react';

/** One named image; decorative SVGs are hidden from assistive technology. */
export function Stars({value,max=5,size=14}:{value:number;max?:number;size?:number}){
 const filled=Math.max(0,Math.min(max,Math.round(value)));
 return <span className="fat-star-row" role="img" aria-label={Math.max(0,Math.min(max,value)).toLocaleString('ru-RU')+' из '+max}>{Array.from({length:max},(_,i)=><Star key={i} size={size} strokeWidth={1.6} aria-hidden="true" data-filled={i<filled||undefined}/>)}</span>;
}
