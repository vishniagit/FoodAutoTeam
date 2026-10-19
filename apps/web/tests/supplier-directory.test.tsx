import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Suppliers} from '../features/supply/Suppliers';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));

const supplier=(id:string,name:string,country:string,status:string)=>({id,name,country,status,status_label:status==='active'?'Активен':'Оценка',language:'Русский',lead_days:14,moq:1,pack_size:1,version:1,next:'',moves:[],quality:null,received:0,quotes:[],samples:{open:0,accepted:0,rejected:0},orders:{open:0,sum:'0',all:0},contract:null});
const data=(write=true)=>({items:[supplier('a','Ферма Север','Россия','active'),supplier('b','Зелёный чай','Китай','evaluation')],statuses:[{key:'active',label:'Активные',count:1},{key:'evaluation',label:'Оценка',count:1}],products:[],can:{write,samples:false}});
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><Suppliers/></QueryClientProvider>)}
beforeEach(()=>vi.mocked(api).mockResolvedValue(data()));
afterEach(()=>{cleanup();vi.resetAllMocks()});
describe('supplier directory',()=>{
 it('searches by country and resets a combination of search and stage with no results',async()=>{
  mount();const search=await screen.findByRole('searchbox',{name:'Поиск поставщика'});
  fireEvent.change(search,{target:{value:'кИтАй чай'}});
  expect(screen.queryByRole('link',{name:'Ферма Север'})).toBeNull();
  expect(screen.getByRole('link',{name:'Зелёный чай'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Активные · 1'}));
  expect(screen.getByRole('heading',{name:'Поставщики по фильтру не найдены'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Показать всех поставщиков'}));
  expect((search as HTMLInputElement).value).toBe('');
  expect(screen.getByRole('link',{name:'Ферма Север'})).toBeTruthy();
  expect(screen.getByRole('link',{name:'Зелёный чай'})).toBeTruthy();
  expect(vi.mocked(api).mock.calls).toEqual([['/v2/supply/suppliers']]);
 });
 it('opens the first supplier form without creating a record',async()=>{
  vi.mocked(api).mockResolvedValue({...data(),items:[],statuses:[]});mount();
  fireEvent.click(await screen.findByRole('button',{name:'Добавить первого поставщика'}));
  expect(await screen.findByRole('dialog',{name:'Новый поставщик'})).toBeTruthy();
  await waitFor(()=>expect(vi.mocked(api).mock.calls).toEqual([['/v2/supply/suppliers']]));
 });
 it('keeps creation unavailable when the directory is read only',async()=>{
  vi.mocked(api).mockResolvedValue({...data(false),items:[],statuses:[]});mount();
  await screen.findByRole('heading',{name:'Поставщиков пока нет'});
  expect(screen.queryByRole('button',{name:'Новый поставщик'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Добавить первого поставщика'})).toBeNull();
 });
});
