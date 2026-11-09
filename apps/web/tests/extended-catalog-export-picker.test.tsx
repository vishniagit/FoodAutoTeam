import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {ExtendedCatalogExportWorkspace} from '../components/ExtendedCatalogExportWorkspace';
import {api} from '../lib/api';
import {type User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api);
const user:User={roles:['viewer'],permissions:['catalog.read'],role_names:{},demo:false};
const chosen={id:'sku1001',code:'SKU1001',name:'Offpage product',version:7,status:'active'};
const first=Array.from({length:25},(_,index)=>({id:'sku'+index,code:'SKU'+index,name:'Page product '+index,version:1,status:'active'}));
function page(items=first,has_more=false){return {items,has_more,next_cursor:has_more?'next-page':null,as_of:'2026-10-06T04:00:00Z'};}
beforeEach(()=>{request.mockReset();request.mockImplementation(async(path)=>path.includes('/catalog-page?')?page(path.includes('cursor=')?[chosen]:first,!path.includes('cursor=')):chosen);});
describe('Real bounded multi-export selection',()=>{
 it('offpageSKU1001 is explicitly added and retained across searches; exactSKUversions submitted without full catalog',async()=>{render(<ExtendedCatalogExportWorkspace user={user}/>);await screen.findByText('Выбрать SKU0 · Page product 0');expect(screen.queryByText('Удалить SKU0 из набора')).toBeNull();fireEvent.click(screen.getByText('Следующая страница товаров'));fireEvent.click(await screen.findByText('Выбрать SKU1001 · Offpage product'));await screen.findByText(/Выбрана версия 7/);fireEvent.click(screen.getByText('Добавить товар в набор'));fireEvent.change(screen.getByLabelText('Поиск товара для выбора'),{target:{value:'other'}});fireEvent.click(screen.getByRole('button',{name:'Найти товары для выбора'}));await screen.findByText('Выбрать SKU0 · Page product 0');expect(screen.getByText('Удалить SKU1001 из набора')).toBeTruthy();expect(request.mock.calls.some(call=>call[0]==='/catalog'||call[1]==='POST')).toBe(false);expect(request.mock.calls.filter(call=>call[0].includes('/catalog-page?')).every(call=>new URLSearchParams(call[0].split('?')[1]).get('limit')==='25')).toBe(true);});
 it('search form does not preview/export; refreshed selected SKU requires explicit replacement in set',async()=>{let version=7;request.mockImplementation(async(path)=>path.includes('/catalog-page?')?page([chosen]):{...chosen,version});render(<ExtendedCatalogExportWorkspace user={user}/>);fireEvent.click(await screen.findByText('Выбрать SKU1001 · Offpage product'));await screen.findByText(/Выбрана версия 7/);fireEvent.click(screen.getByText('Добавить товар в набор'));version=8;fireEvent.click(screen.getByText('Обновить выбранный товар'));await waitFor(()=>expect(screen.getByText(/Выбрана версия 8/)).toBeTruthy());expect(screen.getByText(/Версия товара 7/)).toBeTruthy();fireEvent.click(screen.getByText('Обновить версию товара в наборе'));expect(screen.getByText(/Версия товара 8/)).toBeTruthy();expect(request.mock.calls.some(call=>call[1]==='POST')).toBe(false);});
});
