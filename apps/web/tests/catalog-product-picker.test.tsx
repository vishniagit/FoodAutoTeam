import {useState} from 'react';
import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {CatalogProductPicker} from '../components/CatalogProductPicker';
import type {CatalogOption} from '../components/PagedCatalogPicker';
import type {User} from '../lib/types';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const user:User={id:'u',tenant_id:'t',roles:['head'],permissions:['catalog.read'],role_names:{},demo:false};
const first:CatalogOption={id:'first',code:'A',name:'Первый товар',version:1,status:'active'},distant:CatalogOption={id:'distant',code:'B',name:'Другой товар',version:7,status:'active'};
const changed=vi.fn();
function Controlled({actor=user,initial=null}:{actor?:User;initial?:CatalogOption|null}){const [value,setValue]=useState(initial);return <CatalogProductPicker user={actor} value={value} label="Товар макета" onChange={next=>{changed(next);setValue(next)}}/>}
beforeEach(()=>{changed.mockReset();vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?distant:{items:path.includes('cursor=next')?[distant]:[first],has_more:!path.includes('cursor=next'),next_cursor:path.includes('cursor=next')?null:'next'})});
it('selects an offpage version explicitly and keeps it while searching the whole catalog',async()=>{
 render(<Controlled/>);expect(api).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));
 await screen.findByRole('button',{name:'Выбрать A · Первый товар'});expect(changed).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'Далее'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать B · Другой товар'}));
 expect(changed).toHaveBeenLastCalledWith(distant);await screen.findByText(/Выбрана версия 7/);
 fireEvent.click(screen.getByRole('button',{name:'Изменить товар'}));fireEvent.change(screen.getByRole('textbox',{name:'Товар макета: поиск товара'}),{target:{value:'Другой'}});fireEvent.click(screen.getByRole('button',{name:'Найти'}));
 await screen.findByRole('button',{name:'Выбрать A · Первый товар'});expect(screen.getByText(/Выбрана версия 7/)).toBeTruthy();
 expect(vi.mocked(api).mock.calls.filter(([path])=>path.startsWith('/catalog-page?')).every(([path])=>new URLSearchParams(path.split('?')[1]).get('limit')==='10')).toBe(true);
 expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});
it('refreshes the selected version only on request and rejects a response for another product',async()=>{
 vi.mocked(api).mockResolvedValue({...distant,version:8});render(<Controlled initial={distant}/>);await screen.findByText(/Выбрана версия 7/);
 expect(changed).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Обновить выбранный товар'}));await screen.findByText(/Выбрана версия 8/);expect(changed).toHaveBeenCalledTimes(1);
 vi.mocked(api).mockResolvedValue(first);fireEvent.click(screen.getByRole('button',{name:'Обновить выбранный товар'}));await screen.findByRole('alert');expect(changed).toHaveBeenCalledTimes(1);
});
it('ignores a late refresh from the previous account',async()=>{
 let complete!:(value:CatalogOption)=>void;const view=render(<Controlled initial={distant}/>);await waitFor(()=>expect(api).toHaveBeenCalled());
 vi.mocked(api).mockImplementation(()=>new Promise(resolve=>{complete=resolve}));fireEvent.click(screen.getByRole('button',{name:'Обновить выбранный товар'}));
 view.rerender(<Controlled actor={{...user,tenant_id:'other',permissions:[]}} initial={distant}/>);await act(async()=>complete({...distant,version:9}));
 expect(changed).not.toHaveBeenCalled();expect(screen.getByText('Нет доступа к выбору товара.')).toBeTruthy();
});
