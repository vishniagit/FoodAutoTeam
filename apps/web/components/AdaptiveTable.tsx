"use client";
import {useId,useLayoutEffect,useRef,useState,type ComponentProps} from 'react';

/** Keep one native table and its controls; mobile cards expose the same fields. */
export function AdaptiveTable({children,className,mobileLayout='cards',...props}:ComponentProps<'table'>&{mobileLayout?:'cards'|'table'}){
 const ref=useRef<HTMLTableElement>(null),id=useId();
 const [layout,setLayout]=useState(mobileLayout),[simple,setSimple]=useState(false);
 useLayoutEffect(()=>{
  const table=ref.current;if(!table)return;
  const headers=table.tHead?.rows;
  const labels=headers?.length===1?Array.from(headers[0].cells).map(cell=>cell.textContent?.trim()??''):[];
  const rows=Array.from(table.tBodies).flatMap(body=>Array.from(body.rows));
  const valid=labels.length>0&&Array.from(headers?.[0]?.cells??[]).every(cell=>cell.colSpan===1&&cell.rowSpan===1)&&rows.every(row=>row.cells.length===1&&row.cells[0].colSpan===labels.length||row.cells.length===labels.length&&Array.from(row.cells).every(cell=>cell.colSpan===1&&cell.rowSpan===1));
  rows.forEach(row=>Array.from(row.cells).forEach((cell,index)=>{if(valid&&cell.colSpan===1)cell.dataset.fieldLabel=labels[index]||'Значение';else delete cell.dataset.fieldLabel;}));
  setSimple(valid);
 },[children]);
 return <div className="adaptive-records" data-layout={simple?layout:'table'}>
  {simple&&<div className="adaptive-records-switch" role="group" aria-label="Вид списка"><button className="fat-control" type="button" aria-pressed={layout==='cards'} aria-controls={id} onClick={()=>setLayout('cards')}>Карточки</button><button className="fat-control" type="button" aria-pressed={layout==='table'} aria-controls={id} onClick={()=>setLayout('table')}>Таблица</button></div>}
  <div className="adaptive-records-scroll" tabIndex={simple&&layout==='cards'?undefined:0} role="region" aria-label="Данные списка"><table {...props} ref={ref} id={id} className={['adaptive-record-table',className].filter(Boolean).join(' ')}>{children}</table></div>
 </div>;
}
