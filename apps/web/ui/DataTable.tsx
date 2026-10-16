'use client';
import {useState} from 'react';
import {useReactTable,getCoreRowModel,getSortedRowModel,flexRender,type ColumnDef,type SortingState} from '@tanstack/react-table';
export function DataTable<T>({data,columns}:{data:T[];columns:ColumnDef<T>[]}){
 const [sorting,setSorting]=useState<SortingState>([]);
 // TanStack Table intentionally supplies stable mutable functions.
 // eslint-disable-next-line react-hooks/incompatible-library
 const table=useReactTable({data,columns,state:{sorting},onSortingChange:setSorting,getCoreRowModel:getCoreRowModel(),getSortedRowModel:getSortedRowModel()});
 return <div className="fat-table-wrap" tabIndex={0} role="region" aria-label="Таблица данных"><table className="fat-table"><thead>{table.getHeaderGroups().map(g=><tr key={g.id}>{g.headers.map(h=><th key={h.id} aria-sort={h.column.getIsSorted()==='asc'?'ascending':h.column.getIsSorted()==='desc'?'descending':undefined}>{h.column.getCanSort()?<button className="fat-sort-button" onClick={h.column.getToggleSortingHandler()}>{flexRender(h.column.columnDef.header,h.getContext())}{h.column.getIsSorted()==='asc'?' ↑':h.column.getIsSorted()==='desc'?' ↓':''}</button>:flexRender(h.column.columnDef.header,h.getContext())}</th>)}</tr>)}</thead><tbody>{table.getRowModel().rows.map(r=><tr key={r.id}>{r.getVisibleCells().map(c=><td key={c.id}>{flexRender(c.column.columnDef.cell,c.getContext())}</td>)}</tr>)}</tbody></table></div>;
}
