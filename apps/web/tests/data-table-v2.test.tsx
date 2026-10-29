import {describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,within} from '@testing-library/react';
import type {ColumnDef} from '@tanstack/react-table';
import {DataTable} from '../ui/DataTable';

type Row={name:string;sum:number};
const rows:Row[]=[{name:'Чай',sum:1200.5},{name:'Кофе; молотый',sum:300},{name:'Какао',sum:40}];
const columns:ColumnDef<Row>[]=[{accessorKey:'name',header:'Товар',footer:'Итого'},{accessorKey:'sum',header:'Сумма',meta:{numeric:true},footer:({table})=>table.getFilteredRowModel().rows.reduce((t,r)=>t+r.original.sum,0)}];

describe('DataTable v2',()=>{
 it('keeps the plain table when no tools are asked for',()=>{
  render(<DataTable data={rows} columns={columns}/>);
  expect(screen.queryByRole('searchbox')).toBeNull();expect(screen.queryByText('CSV')).toBeNull();
  expect(screen.getAllByRole('row')).toHaveLength(5);
 });
 it('filters rows, counts them and recomputes the totals',()=>{
  render(<DataTable data={rows} columns={columns} search="Поиск по товарам"/>);
  fireEvent.change(screen.getByLabelText('Поиск по товарам'),{target:{value:'ка'}});
  expect(screen.getByText('Найдено: 1 из 3')).toBeTruthy();
  const foot=document.querySelector('tfoot')!;expect(within(foot as HTMLElement).getByText('40')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Поиск по товарам'),{target:{value:'нет такого'}});
  expect(screen.getByText('Нет строк по этому поиску.')).toBeTruthy();
 });
 it('marks figures as numeric and hides columns from the picker',()=>{
  render(<DataTable data={rows} columns={columns} columnPicker/>);
  expect(screen.getByRole('columnheader',{name:'Сумма'}).dataset.numeric).toBe('true');
  fireEvent.click(screen.getByRole('checkbox',{name:'Сумма'}));
  expect(screen.queryByRole('columnheader',{name:'Сумма'})).toBeNull();
  expect((screen.getByRole('checkbox',{name:'Товар'}) as HTMLInputElement).disabled).toBe(true);
 });
 it('exports the sorted rows (figures largest first) as CSV with Russian decimals',async()=>{
  let blob:Blob|null=null;
  const create=vi.fn((b:Blob)=>{blob=b;return 'blob:x';});Object.assign(URL,{createObjectURL:create,revokeObjectURL:()=>{}});
  const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
  render(<DataTable data={rows} columns={columns} exportName="товары"/>);
  fireEvent.click(screen.getByRole('button',{name:'Сумма'}));
  fireEvent.click(screen.getByRole('button',{name:'CSV'}));
  expect(click).toHaveBeenCalled();
  const text=await blob!.text();
  expect(text.replace('﻿','').split('\n')).toEqual(['Товар;Сумма','Чай;1200,5','"Кофе; молотый";300','Какао;40']);
  click.mockRestore();
 });
 it('marks the rows asked for',()=>{
  render(<DataTable data={rows} columns={columns} rowClassName={r=>r.sum<100?'fat-row-alert':undefined}/>);
  expect(document.querySelectorAll('tbody tr.fat-row-alert')).toHaveLength(1);
  expect(screen.getByText('Какао').closest('tr')!.className).toBe('fat-row-alert');
 });
 it('renders a report in fixed order with row headers, row attributes and an open details row',()=>{
  const marked:ColumnDef<Row>[]=[{id:'name',accessorKey:'name',header:'Товар'},{id:'sum',accessorKey:'sum',header:'Сумма',meta:{className:'money'}}];
  render(<DataTable data={rows} columns={marked} sortable={false} rowHeader="name" rowProps={r=>({id:'row-'+r.name,'data-sum':String(r.sum)})} rowAfter={(r,span)=>r.sum===300?<tr className="details"><td colSpan={span}>Подробности</td></tr>:null}/>);
  expect(screen.queryByRole('button',{name:'Сумма'})).toBeNull();
  expect(screen.getByRole('rowheader',{name:'Чай'}).getAttribute('scope')).toBe('row');
  const row=screen.getByRole('rowheader',{name:'Кофе; молотый'}).closest('tr')!;
  expect(row.id).toBe('row-Кофе; молотый');expect(row.dataset.sum).toBe('300');
  expect(row.nextElementSibling!.className).toBe('details');expect((row.nextElementSibling!.firstChild as HTMLTableCellElement).colSpan).toBe(2);
  expect(screen.getByRole('columnheader',{name:'Сумма'}).className).toBe('money');expect(screen.getByText('40').className).toBe('money');
 });
 it('renders every row when the frame has no height',()=>{
  const many=Array.from({length:250},(_,i)=>({name:'SKU '+i,sum:i}));
  render(<DataTable data={many} columns={columns}/>);
  expect(screen.getAllByRole('row')).toHaveLength(252);
 });
});
