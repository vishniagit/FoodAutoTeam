import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {CatalogExport} from '../components/CatalogExport';
import type {User} from '../lib/types';

const user:User={roles:['head'],permissions:['catalog.read','finance.read'],role_names:{},demo:true};
const items=[{id:'one',version:3}];
const fetchMock=vi.fn(),create=vi.fn(()=> 'blob:synthetic-export'),revoke=vi.fn();
const response=()=>({ok:true,headers:new Headers({'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}),blob:async()=>new Blob(['synthetic'])});
beforeEach(()=>{fetchMock.mockReset().mockResolvedValue(response());create.mockClear();revoke.mockClear();vi.stubGlobal('fetch',fetchMock);vi.stubGlobal('URL',Object.assign(URL,{createObjectURL:create,revokeObjectURL:revoke}));});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe('catalog export',()=>{
 it('requires an explicit request and freezes selected CAS versions',async()=>{
  render(<CatalogExport user={user} items={items}/>);expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:/Выгрузить выбранные/}));
  await screen.findByRole('link',{name:'Скачать XLSX · 1 товаров'});
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({items:[{sku_id:'one',version:3}]});
  expect(fetchMock.mock.calls[0][1].cache).toBe('no-store');
 });
 it('invalidates a prepared file when selection/version changes',async()=>{
  const view=render(<CatalogExport user={user} items={items}/>);fireEvent.click(screen.getByRole('button',{name:/Выгрузить выбранные/}));await screen.findByRole('link');
  view.rerender(<CatalogExport user={user} items={[{id:'one',version:4}]}/>);
  expect(screen.queryByRole('link')).toBeNull();expect(revoke).toHaveBeenCalledWith('blob:synthetic-export');
 });
 it('ignores an old financial export response after session change and aborts its request',async()=>{
  let resolve!:(value:unknown)=>void;fetchMock.mockImplementation(()=>new Promise(done=>{resolve=done;}));
  const view=render(<CatalogExport user={user} items={items}/>);fireEvent.click(screen.getByRole('button',{name:/Выгрузить выбранные/}));
  const signal=fetchMock.mock.calls[0][1].signal as AbortSignal;
  view.rerender(<CatalogExport user={{...user,roles:['viewer'],permissions:['catalog.read']}} items={items}/>);
  expect(signal.aborted).toBe(true);resolve(response());
  await waitFor(()=>expect(screen.queryByRole('link')).toBeNull());expect(create).not.toHaveBeenCalled();
 });
 it('shows a stale version error without generating a download URL',async()=>{
  fetchMock.mockResolvedValue({ok:false,status:409,json:async()=>({detail:'Каталог изменился'})});
  render(<CatalogExport user={user} items={items}/>);fireEvent.click(screen.getByRole('button',{name:/Выгрузить выбранные/}));
  expect((await screen.findByRole('alert')).textContent).toContain('Каталог изменился');expect(create).not.toHaveBeenCalled();
 });
 it('rejects an unexpected successful HTML response',async()=>{
  fetchMock.mockResolvedValue({ok:true,headers:new Headers({'Content-Type':'text/html'}),blob:async()=>new Blob(['wrong'])});
  render(<CatalogExport user={user} items={items}/>);fireEvent.click(screen.getByRole('button',{name:/Выгрузить выбранные/}));
  await screen.findByRole('alert');expect(create).not.toHaveBeenCalled();
 });
 it('blocks excessive selection and roles without catalog read',()=>{
  const view=render(<CatalogExport user={user} items={Array.from({length:501},(_,i)=>({id:String(i),version:1}))}/>);
  expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(true);expect(screen.getByText(/Сократите выборку/)).toBeTruthy();
  view.rerender(<CatalogExport user={{...user,permissions:[]}} items={items}/>);expect(screen.queryByRole('button')).toBeNull();
 });
});
