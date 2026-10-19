'use client';
import {useState} from 'react';
import {useReactTable,getCoreRowModel,getSortedRowModel,flexRender,type ColumnDef,type SortingState} from '@tanstack/react-table';
export function DataTable<T>({data,columns,label='Таблица данных',stickyHeader=true,stickyColumn,mobileCards=false}:{data:T[];columns:ColumnDef<T>[];label?:string;stickyHeader?:boolean;stickyColumn?:string;mobileCards?:boolean}){
 const [sorting,setSorting]=useState<SortingState>([]);
 // TanStack Table intentionally supplies stable mutable functions.
 // eslint-disable-next-line react-hooks/incompatible-library
 const table=useReactTable({data,columns,state:{sorting},onSortingChange:setSorting,getCoreRowModel:getCoreRowModel(),getSortedRowModel:getSortedRowModel()});
 return <div className="fat-table-wrap" data-sticky-header={stickyHeader||undefined} data-mobile-cards={mobileCards||undefined} tabIndex={0} role="region" aria-label={label}><table className="fat-table"><thead>{table.getHeaderGroups().map(g=><tr key={g.id}>{g.headers.map(h=><th key={h.id} data-sticky-column={h.column.id===stickyColumn||undefined} aria-sort={h.column.getIsSorted()==='asc'?'ascending':h.column.getIsSorted()==='desc'?'descending':undefined}>{h.column.getCanSort()?<button type="button" className="fat-sort-button" onClick={h.column.getToggleSortingHandler()}>{flexRender(h.column.columnDef.header,h.getContext())}{h.column.getIsSorted()==='asc'?' ↑':h.column.getIsSorted()==='desc'?' ↓':''}</button>:flexRender(h.column.columnDef.header,h.getContext())}</th>)}</tr>)}</thead><tbody>{table.getRowModel().rows.map(r=><tr key={r.id}>{r.getVisibleCells().map(c=><td key={c.id} data-label={typeof c.column.columnDef.header==='string'?c.column.columnDef.header:undefined} data-sticky-column={c.column.id===stickyColumn||undefined}>{flexRender(c.column.columnDef.cell,c.getContext())}</td>)}</tr>)}</tbody></table></div>;
}
