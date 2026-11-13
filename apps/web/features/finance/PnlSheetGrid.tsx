'use client';
import {useMemo,type ClipboardEvent,type KeyboardEvent} from 'react';
import {ChevronRight,ChevronDown} from 'lucide-react';
import {helpMoney} from '../../lib/contextHelp';
import {monthName,type PnlReport} from './pnl';
import {cents} from './pnlMath';
import {sheetChanged,sheetInput,sheetLocked,sheetPreview,sheetTotal,type PnlSheetCell,type PnlSheetDraft,type PnlSheetMode,type PnlSheetRow} from './pnlSheetModel';
import s from './PnlSheet.module.css';
export type SheetSelection={anchor:PnlSheetCell;focus:PnlSheetCell};
const equal=(a:PnlSheetCell,b:PnlSheetCell)=>a.month===b.month&&a.code===b.code;
export const sheetCellId=(cell:PnlSheetCell)=>'pnl-sheet-'+cell.month+'-'+encodeURIComponent(cell.code);

export function PnlSheetGrid({reports,draft,mode,rows,expanded,disabled,selection,onToggle,onSelect,onChange,onInspect,onPaste,onCopy,onUndo,onRedo,onEscape,onStart}:{reports:PnlReport[];draft:PnlSheetDraft;mode:PnlSheetMode;rows:PnlSheetRow[];expanded:Set<string>;disabled:boolean;selection:SheetSelection|null;onToggle:(code:string)=>void;onSelect:(cell:PnlSheetCell,extend:boolean)=>void;onChange:(cell:PnlSheetCell,value:string)=>void;onInspect:(cell:PnlSheetCell)=>void;onPaste:(cell:PnlSheetCell,text:string)=>void;onCopy:(event:ClipboardEvent)=>void;onUndo:()=>void;onRedo:()=>void;onEscape:(cell:PnlSheetCell)=>void;onStart:(cell:PnlSheetCell)=>void}){
 const preview=useMemo(()=>Object.fromEntries(reports.map(report=>[report.month,sheetPreview(report,draft[report.month])])),[reports,draft]);
 const articleRows=rows.filter(row=>row.kind==='article');
 const inRange=(cell:PnlSheetCell)=>{if(!selection)return false;const a=articleRows.findIndex(row=>row.code===selection.anchor.code),b=articleRows.findIndex(row=>row.code===selection.focus.code),y=articleRows.findIndex(row=>row.code===cell.code),x=reports.findIndex(report=>report.month===cell.month),l=reports.findIndex(report=>report.month===selection.anchor.month),r=reports.findIndex(report=>report.month===selection.focus.month);return y>=Math.min(a,b)&&y<=Math.max(a,b)&&x>=Math.min(l,r)&&x<=Math.max(l,r)};
 const key=(event:KeyboardEvent<HTMLInputElement|HTMLDivElement>,cell:PnlSheetCell)=>{
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'){event.preventDefault();if(event.shiftKey)onRedo();else onUndo();return}
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='y'){event.preventDefault();onRedo();return}
  if(event.key==='Escape'){event.preventDefault();onEscape(cell);return}
  let y=articleRows.findIndex(row=>row.code===cell.code),x=reports.findIndex(report=>report.month===cell.month),handled=true;
  if(event.key==='ArrowUp')y--;else if(event.key==='ArrowDown'||event.key==='Enter')y+=event.shiftKey&&event.key==='Enter'?-1:1;
  else if(event.key==='Tab'){x+=event.shiftKey?-1:1;if(x>=reports.length){x=0;y++}if(x<0){x=reports.length-1;y--}}
  else if(event.key==='ArrowLeft'||event.key==='ArrowRight'){
   const element=event.currentTarget,all=element instanceof HTMLInputElement&&element.selectionStart===0&&element.selectionEnd===element.value.length,edge=element instanceof HTMLInputElement&&(event.key==='ArrowLeft'?element.selectionStart===0:element.selectionEnd===element.value.length);
   if(element instanceof HTMLInputElement&&!all&&!edge)return;x+=event.key==='ArrowRight'?1:-1;
  }else handled=false;
  if(!handled)return;
  const month=reports[x],row=articleRows[y];if(!month||!row){if(event.key!=='Tab')event.preventDefault();return}
  event.preventDefault();const next={month:month.month,code:row.code};onSelect(next,event.shiftKey&&event.key!=='Enter'&&event.key!=='Tab');
  requestAnimationFrame(()=>{const input=document.getElementById(sheetCellId(next));input?.focus();if(input instanceof HTMLInputElement)input.select();input?.scrollIntoView?.({block:'nearest',inline:'nearest'})});
 };
 return <div className={s.frame} role="region" tabIndex={0} aria-label="Область прокрутки таблицы P&L" onCopy={onCopy}><table className={s.table} aria-label="P&L по месяцам"><thead><tr><th scope="col">Статьи P&L<small>Расходы вводятся положительными суммами</small></th>{reports.map(report=><th key={report.month} scope="col">{monthName(report.month)}<small>{report.status==='closed'?'Закрыт':report.can_write?'Доступен для изменений':'Только просмотр'}</small></th>)}</tr></thead><tbody>
  {rows.map(row=>{const children=rows.some(item=>item.parent_code===row.code),hasChild=children||!!row.parent_code||row.kind==='article';return <tr key={row.kind+row.code} data-pnl-sheet-code={row.code} className={row.kind==='total'?row.code==='net_profit'?s.final:s.total:row.depth?s.child:undefined}>
   <th scope="row"><div className={s.rowLabel}>{row.kind==='article'&&!row.parent_code&&<button type="button" aria-label={(expanded.has(row.code)?'Свернуть ':'Раскрыть ')+row.label} aria-expanded={expanded.has(row.code)} onClick={()=>onToggle(row.code)}>{expanded.has(row.code)?<ChevronDown size={16}/>:<ChevronRight size={16}/>}</button>}<span>{row.kind==='article'&&row.sign<0?'− ':''}{row.label}</span></div>{row.custom&&<small>{row.custom.effect==='detail'?'В том числе — уже включено':'Дополнительная сумма'}</small>}{row.kind==='article'&&!row.parent_code&&expanded.has(row.code)&&<small>Состав доступен для каждого месяца</small>}</th>
   {reports.map(report=>{
    const month=draft[report.month],cell={month:report.month,code:row.code},selected=!!selection&&equal(selection.focus,cell),changed=row.kind==='article'&&sheetChanged(report,month,mode,row.code),source=preview[report.month].rows.find(item=>item.code===row.code),base=report.rows.find(item=>item.code===row.code),input=sheetInput(report,month,row.code);
    if(row.kind==='total'){
     const value=sheetTotal(report,month,mode,row.code),total=preview[report.month].totals.find(item=>item.key===row.code),partial=mode!=='actual'||!total?.complete;
     return <td key={report.month} data-pnl-sheet-month={report.month}><span className={partial?s.preliminary:undefined}>{value===null?'—':(partial?'≈ ':'')+helpMoney(value)}</span>{partial&&value!==null&&<small>По заполненным строкам</small>}</td>;
    }
    const locked=disabled||sheetLocked(report)||!source||mode!=='actual'&&!base;
    const value=source?mode==='actual'?report.status==='closed'?source.amount??'':input&&('mode'in input?input.mode==='replace':true)?input.amount??'':source.amount??'':month[mode][row.code]??'':'';
    const invalid=changed&&mode==='actual'&&input&&('mode'in input?input.mode!=='auto':true)?!!value.trim()&&cents(value)===null:changed&&!!value.trim()&&cents(value)===null;
    const label=report.status==='closed'?'Закрыт':changed?'Черновик':mode==='budget'?value.trim()?'Рабочий план':'Нет плана':mode==='forecast'?value.trim()?'Ручной прогноз':'Автоматическая основа':source?.manual_stale?'Нужна сверка':row.custom?.effect==='detail'?'В том числе':input&&'mode'in input&&input.mode==='add'?'Поправка':input&&'mode'in input&&input.mode==='replace'?'Ручной итог':!source||source.amount===null?'Нет данных':!source.complete?'Предварительно':'Из системы';
    return <td key={report.month} data-pnl-sheet-month={report.month} onPointerDown={event=>onSelect(cell,event.shiftKey)}><div className={s.cell} data-changed={changed||undefined} data-selected={selected||undefined} data-range={inRange(cell)||undefined}>
     {locked?<div id={sheetCellId(cell)} className={s.readonlyAmount} tabIndex={selected?0:-1} onFocus={()=>onSelect(cell,false)} onKeyDown={event=>key(event,cell)}>{source?value.trim()?helpMoney(value):mode==='forecast'?helpMoney(report.forecast?.automatic_lines?.[row.code]??null):'—':'—'}</div>:<input id={sheetCellId(cell)} aria-label={row.label+' — '+monthName(report.month)} data-pnl-sheet-month={report.month} inputMode="decimal" maxLength={24} value={value} placeholder={mode==='forecast'?report.forecast?.automatic_lines?.[row.code]??'—':'—'} aria-invalid={invalid||undefined} onFocus={event=>{onSelect(cell,false);onStart(cell);event.currentTarget.select()}} onChange={event=>onChange(cell,event.target.value)} onKeyDown={event=>key(event,cell)} onPaste={event=>{const text=event.clipboardData.getData('text/plain');if(text.includes('\t')||/\n/.test(text.trimEnd())){event.preventDefault();onPaste(cell,text)}}}/>}
     <div className={s.cellMeta}><span>{label}</span>{source&&<button type="button" aria-label={'Настроить '+row.label+' за '+monthName(report.month)} onClick={()=>onInspect(cell)}>Подробнее</button>}</div>
     {hasChild&&source&&!row.parent_code&&expanded.has(row.code)&&<div className={s.cellMeta}><button type="button" aria-label={'Состав '+row.label+' за '+monthName(report.month)} onClick={()=>onInspect(cell)}>Состав</button><span>{base?.breakdown?.warning??''}</span></div>}
    </div></td>;
   })}
  </tr>})}
 </tbody></table></div>;
}
