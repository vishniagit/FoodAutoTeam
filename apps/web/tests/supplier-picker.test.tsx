import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {PagedSupplierPicker} from '../components/PagedSupplierPicker';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api),user:User={roles:['logistician'],permissions:['procurement.read'],role_names:{},demo:false};
const row={id:'supplier1001',name:'Поставщик за первой страницей',status:'active',version:3,lead_days:12,moq:10,pack_size:5};
const page={items:[{...row,id:'other',name:'Другой поставщик'}],has_more:true,next_cursor:'second'};
function deferred(){let resolve!:(value:unknown)=>void;const promise=new Promise<unknown>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{request.mockReset();request.mockImplementation(async path=>path.startsWith('/supplier-options?')?page:row);});
describe('Minimal supplier choice with source and scope guards',()=>{
 it('preserves an off-page selected identity without automatically adopting a newer version',async()=>{
  const change=vi.fn();render(<PagedSupplierPicker user={user} value={{id:row.id,version:2}} onChange={change} label="Поставщик"/>);await screen.findByText(row.name);expect(screen.getByText('Сведения поставщика изменились. Исходный выбор не обновляется автоматически.')).toBeTruthy();expect(change).not.toHaveBeenCalled();expect(request.mock.calls.every(([path])=>path.startsWith('/supplier-options'))).toBe(true);
 });
 it('searches and pages with limit25 without clearing selection or performing writes',async()=>{
  const change=vi.fn();render(<PagedSupplierPicker user={user} value={{id:row.id}} onChange={change} label="Поставщик"/>);await screen.findByText(row.name);fireEvent.change(screen.getByLabelText('Поиск поставщика'),{target:{value:'тест %_ Ёж'}});fireEvent.click(screen.getByRole('button',{name:'Найти поставщиков'}));await waitFor(()=>expect(request.mock.calls.some(([path])=>new URLSearchParams(path.split('?')[1]).get('q')==='тест %_ Ёж')).toBe(true));fireEvent.click(await screen.findByRole('button',{name:'Следующие поставщики'}));await waitFor(()=>expect(request.mock.calls.some(([path])=>path.includes('cursor=second'))).toBe(true));expect(change).not.toHaveBeenCalled();expect(request.mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
 it('blocks a refreshed callback when the parent becomes disabled while lookup is pending',async()=>{
  const old=deferred(),change=vi.fn();let exact=0;request.mockImplementation(async path=>path.startsWith('/supplier-options?')?page:++exact===1?row:old.promise);const view=render(<PagedSupplierPicker user={user} value={{id:row.id,version:2}} onChange={change} label="Поставщик"/>);await screen.findByText(row.name);fireEvent.click(screen.getByRole('button',{name:'Обновить сведения поставщика'}));view.rerender(<PagedSupplierPicker user={user} value={{id:row.id,version:2}} onChange={change} label="Поставщик" disabled/>);await act(async()=>old.resolve({...row,version:4}));expect(change).not.toHaveBeenCalled();
 });
 it('discards pending private results after a same-valued user reference is replaced',async()=>{
  const old=deferred(),change=vi.fn();request.mockImplementation(async()=>old.promise);const view=render(<PagedSupplierPicker user={user} value={{id:row.id}} onChange={change} label="Поставщик"/>);request.mockImplementation(async path=>path.includes('?')?{items:[],has_more:false,next_cursor:null}:{...row,name:'Новый профиль'});view.rerender(<PagedSupplierPicker user={{...user}} value={{id:row.id}} onChange={change} label="Поставщик"/>);await screen.findByText('Новый профиль');await act(async()=>old.resolve(row));expect(screen.queryByText(row.name)).toBeNull();expect(change).not.toHaveBeenCalled();
 });
 it('does not issue reads after the minimal directory permission is revoked',async()=>{
  const actor={...user,permissions:[]};render(<PagedSupplierPicker user={actor} value={{id:row.id}} onChange={vi.fn()} label="Поставщик"/>);expect(screen.getByText('Нет доступа к выбору поставщика.')).toBeTruthy();await act(async()=>{});expect(request).not.toHaveBeenCalled();
 });
 it('keeps a blocked current record visible without selecting it and permits explicit clearing',async()=>{
  request.mockImplementation(async path=>path.includes('?')?{items:[{...row,status:'blocked'}],has_more:false,next_cursor:null}:{...row,status:'blocked'});const change=vi.fn();render(<PagedSupplierPicker user={user} value={{id:row.id}} onChange={change} label="Поставщик"/>);await screen.findByText('Поставщик заблокирован. Выберите другого поставщика.');expect((screen.getByRole('button',{name:'Выбрать поставщика '+row.name}) as HTMLButtonElement).disabled).toBe(true);fireEvent.click(screen.getByRole('button',{name:'Снять выбор поставщика'}));expect(change).toHaveBeenCalledWith(null);
 });
 it('passes only seven public source facts after an explicit choice',async()=>{
  request.mockResolvedValue({items:[{...row,email:'private@example.invalid',unit_cost:'999.99'}],has_more:false,next_cursor:null});const change=vi.fn();render(<PagedSupplierPicker user={user} value={null} onChange={change} label="Поставщик"/>);fireEvent.click(await screen.findByRole('button',{name:'Выбрать поставщика '+row.name}));expect(change).toHaveBeenCalledWith(row);expect(document.querySelectorAll('form form')).toHaveLength(0);
 });
});
