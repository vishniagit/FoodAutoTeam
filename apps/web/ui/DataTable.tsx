'use client';
import {Fragment,useLayoutEffect,useRef,useState,type HTMLAttributes,type ReactNode} from 'react';
import {useReactTable,getCoreRowModel,getSortedRowModel,getFilteredRowModel,flexRender,type ColumnDef,type SortingState,type VisibilityState,type RowData,type Row} from '@tanstack/react-table';
import {useVirtualizer} from '@tanstack/react-virtual';
import {Columns3,Download} from 'lucide-react';
import type {HelpReference} from '../lib/contextHelp';
import {download,decimal} from '../lib/csv';
import {ContextHelp} from './ContextHelp';
import {SearchInput} from './SearchInput';
import {MobileListMore,useMobileRows} from './MobileList';
import {Button} from './index';
// These generic parameters must match TanStack's merged interface.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
declare module '@tanstack/react-table' {interface ColumnMeta<TData extends RowData,TValue> {help?:HelpReference;numeric?:boolean;csv?:(row:TData)=>string|number|null|undefined;className?:string;label?:string;sort?:'ascending'|'descending'}}

/** From this many rows the body renders only the rows in view of its scroll frame. */
export const VIRTUAL_FROM=200;
const headerText=(header:unknown,id:string)=>typeof header==='string'?header:id;
// The phone-card label of a cell: meta.label, else a plain-text header.
const cellLabel=(def:{header?:unknown;meta?:{label?:string}})=>def.meta?.label??(typeof def.header==='string'?def.header:undefined);
type RowProps=HTMLAttributes<HTMLTableRowElement>&{[data:`data-${string}`]:string|boolean|undefined};

/**
 * Shared table. Optional tools above it: `search` (its label) filters rows, `columnPicker` hides
 * columns, `exportName` saves the filtered, sorted rows as CSV. A column's `footer` adds a totals
 * row; `meta.numeric` aligns figures right; `meta.csv` gives the exported value when the cell
 * value is not plain text. `rowClassName` marks rows, e.g. `fat-row-alert`;
 * `rowId` keeps a row's React state (an open input) with its record when the order changes. `cards="sales"` keeps the legacy `.fat-sales` phone cards (the sticky
 * column is the card title) and pages phones by 15 rows.
 * Reports in a fixed order (P&L) pass `sortable={false}`; `rowHeader` renders that column as row headers, `rowProps` adds an id or
 * data attributes to a row, `rowAfter` renders a full-width row under it (open details), and `meta.className` marks a column's cells.
 * `fullHeight` overrides the default: reports with up to 12 rows grow with the page, longer lists scroll inside their frame. A page with its own sort passes
 * `meta.sort` (aria-sort) and, for a header that is a button, `meta.label` as the phone-card label.
 */
export function DataTable<T>({data,columns,label='Таблица данных',stickyHeader=true,stickyColumn,mobileCards=false,search,columnPicker=false,exportName,empty='Нет строк по этому поиску.',cards,rowClassName,rowId,sortable=true,rowHeader,rowProps,rowAfter,className,frameClassName,fullHeight}:{data:T[];columns:ColumnDef<T>[];label?:string;stickyHeader?:boolean;stickyColumn?:string;mobileCards?:boolean;search?:string;columnPicker?:boolean;exportName?:string;empty?:ReactNode;cards?:'sales';rowClassName?:(row:T)=>string|undefined;rowId?:(row:T)=>string;sortable?:boolean;rowHeader?:string;rowProps?:(row:T)=>RowProps;rowAfter?:(row:T,span:number)=>ReactNode;className?:string;frameClassName?:string;fullHeight?:boolean}){
 const [sorting,setSorting]=useState<SortingState>([]),[filter,setFilter]=useState(''),[visibility,setVisibility]=useState<VisibilityState>({});
 // TanStack Table intentionally supplies stable mutable functions.
 // eslint-disable-next-line react-hooks/incompatible-library
 const table=useReactTable({data,columns,getRowId:rowId,enableSorting:sortable,state:{sorting,globalFilter:filter,columnVisibility:visibility},onSortingChange:setSorting,onGlobalFilterChange:setFilter,onColumnVisibilityChange:setVisibility,getCoreRowModel:getCoreRowModel(),getSortedRowModel:getSortedRowModel(),getFilteredRowModel:getFilteredRowModel()});
 const rows=table.getRowModel().rows,grow=fullHeight??rows.length<=12,large=rows.length>=VIRTUAL_FROM,frame=useRef<HTMLDivElement>(null),[height,setHeight]=useState(0);
 // A frame without height (no layout yet, or a test DOM) renders every row.
 useLayoutEffect(()=>{const f=frame.current;setHeight(f&&f.scrollHeight>f.clientHeight?f.clientHeight:0);},[large]);
 const page=useMobileRows(rows,label+'|'+rows.length);
 const virtual=stickyHeader&&!grow&&!mobileCards&&!rowAfter&&!page.mobile&&large&&height>0;
 const rowsInView=useVirtualizer({count:rows.length,getScrollElement:()=>frame.current,estimateSize:()=>40,overscan:12,enabled:virtual});
 const items=virtual?rowsInView.getVirtualItems():[];
 const shown=virtual?items.map(i=>rows[i.index]):cards?page.rows:rows;
 const padTop=virtual?items[0]?.start??0:0,padBottom=virtual?rowsInView.getTotalSize()-(items.at(-1)?.end??0):0;
 const span=table.getVisibleLeafColumns().length;
 const cellClass=(meta?:{className?:string})=>meta?.className;
 const hasFooter=table.getVisibleLeafColumns().some(c=>c.columnDef.footer!==undefined);
 const exportRows=()=>{const visible=table.getVisibleLeafColumns();download(exportName+'.csv',[visible.map(c=>headerText(c.columnDef.header,c.id)),...table.getRowModel().rows.map((r:Row<T>)=>visible.map(c=>{const v=c.columnDef.meta?.csv?c.columnDef.meta.csv(r.original):r.getValue(c.id);return v===null||v===undefined?'':typeof v==='number'?decimal(v):String(v);}))]);};
 const tools=search!==undefined||columnPicker||exportName;
 return <>{tools&&<div className="fat-table-tools">{search!==undefined&&<SearchInput label={search} placeholder={search} value={filter} onValueChange={setFilter}/>}{filter&&<span className="fat-table-count" role="status">Найдено: {rows.length} из {data.length}</span>}<span className="fat-table-actions">{columnPicker&&<details className="fat-column-picker"><summary className="fat-button fat-button-secondary fat-button-small"><Columns3 size={15} aria-hidden="true"/>Колонки</summary><fieldset><legend className="fat-sr">Показывать колонки</legend>{table.getAllLeafColumns().filter(c=>c.getCanHide()).map(c=><label key={c.id}><input type="checkbox" checked={c.getIsVisible()} disabled={c.getIsVisible()&&span===1} onChange={c.getToggleVisibilityHandler()}/>{headerText(c.columnDef.header,c.id)}</label>)}</fieldset></details>}{exportName&&<Button type="button" variant="secondary" size="small" disabled={!rows.length} onClick={exportRows}><Download size={15} aria-hidden="true"/>CSV</Button>}</span></div>}
 <div ref={frame} className={"fat-table-wrap"+(cards?" fat-borderless":"")+(frameClassName?" "+frameClassName:"")} data-sticky-header={stickyHeader||undefined} data-mobile-cards={mobileCards||undefined} data-full-height={grow||undefined} data-scroll-layout={grow?'page':'contained'} data-virtual={virtual||undefined} tabIndex={0} role="region" aria-label={label}><table className={"fat-table"+(cards?" fat-sales":"")+(className?" "+className:"")} aria-rowcount={virtual?rows.length+1:undefined}><thead>{table.getHeaderGroups().map(g=><tr key={g.id}>{g.headers.map(h=><th key={h.id} scope="col" className={cellClass(h.column.columnDef.meta)} data-sticky-column={h.column.id===stickyColumn||undefined} data-numeric={h.column.columnDef.meta?.numeric||undefined} aria-sort={h.column.getIsSorted()==='asc'?'ascending':h.column.getIsSorted()==='desc'?'descending':h.column.columnDef.meta?.sort}>{h.column.getCanSort()?<button type="button" className="fat-sort-button" onClick={h.column.getToggleSortingHandler()}>{flexRender(h.column.columnDef.header,h.getContext())}{h.column.getIsSorted()==='asc'?' ↑':h.column.getIsSorted()==='desc'?' ↓':''}</button>:flexRender(h.column.columnDef.header,h.getContext())}{h.column.columnDef.meta?.help&&<ContextHelp help={h.column.columnDef.meta.help}/>}</th>)}</tr>)}</thead>
 <tbody>{padTop>0&&<tr aria-hidden="true" style={{height:padTop}}/>}{shown.map(r=>{const props=rowProps?.(r.original),marked=[rowClassName?.(r.original),props?.className].filter(Boolean).join(' ')||undefined;return <Fragment key={r.id}><tr {...props} className={marked} aria-rowindex={virtual?r.index+2:undefined}>{r.getVisibleCells().map(c=>{const Cell=c.column.id===rowHeader?'th':'td';return <Cell key={c.id} scope={Cell==='th'?'row':undefined} className={cellClass(c.column.columnDef.meta)} data-label={!(cards&&c.column.id===stickyColumn)?cellLabel(c.column.columnDef):undefined} data-sticky-column={c.column.id===stickyColumn||undefined} data-numeric={c.column.columnDef.meta?.numeric||undefined}>{flexRender(c.column.columnDef.cell,c.getContext())}{(mobileCards||cards&&c.column.id!==stickyColumn)&&c.column.columnDef.meta?.help&&<span className="fat-mobile-column-help"><ContextHelp help={c.column.columnDef.meta.help}/></span>}</Cell>})}</tr>{rowAfter?.(r.original,span)}</Fragment>})}{padBottom>0&&<tr aria-hidden="true" style={{height:padBottom}}/>}{cards&&page.remaining>0&&<tr className="fat-paged-more"><td colSpan={span}><MobileListMore remaining={page.remaining} step={page.step} onMore={page.more}/></td></tr>}{!rows.length&&<tr><td colSpan={span} className="fat-table-empty">{empty}</td></tr>}</tbody>
 {hasFooter&&<tfoot>{table.getFooterGroups().slice(0,1).map(g=><tr key={g.id}>{g.headers.map(h=><td key={h.id} className={cellClass(h.column.columnDef.meta)} data-label={!(cards&&h.column.id===stickyColumn)?cellLabel(h.column.columnDef):undefined} data-sticky-column={h.column.id===stickyColumn||undefined} data-numeric={h.column.columnDef.meta?.numeric||undefined}>{h.column.columnDef.footer!==undefined&&flexRender(h.column.columnDef.footer,h.getContext())}</td>)}</tr>)}</tfoot>}</table></div></>;
}
