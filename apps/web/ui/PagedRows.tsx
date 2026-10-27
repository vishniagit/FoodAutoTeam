'use client';
import type {ReactNode} from 'react';
import {MobileListMore,useMobileRows} from './MobileList';

/** Table body rows paged on phones (15 at a time; `desktop` pages wide screens too).
 * The "show more" control is the last row, so it stays inside the table markup. */
export function PagedRows<T>({items,scope,render,desktop}:{items:readonly T[];scope:string;render:(item:T,index:number)=>ReactNode;desktop?:number}){
 const page=useMobileRows(items,scope+'|'+items.length,desktop);
 return <>{page.rows.map(render)}{page.remaining>0&&<tr className="fat-paged-more"><td colSpan={100}><MobileListMore remaining={page.remaining} step={page.step} onMore={page.more}/></td></tr>}</>;
}

/** A card grid paged the same way, with the control under the grid. */
export function PagedGrid<T>({items,scope,render,desktop=30,className,as='div'}:{items:readonly T[];scope:string;render:(item:T,index:number)=>ReactNode;desktop?:number;className?:string;as?:'div'|'ul'}){
 const page=useMobileRows(items,scope+'|'+items.length,desktop);
 const Container=as;
 return <><Container className={className}>{page.rows.map(render)}</Container><MobileListMore remaining={page.remaining} step={page.step} onMore={page.more}/></>;
}
