import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {MarketplaceOperationsWorkspace,type OperatingContext} from '../components/MarketplaceOperationsWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const user:User={roles:['head'],permissions:['finance.read','finance.write','catalog.read','catalog.write','integrations.read','integrations.write','marketplace_reports.sync'],role_names:{},demo:false};
const context:OperatingContext={since:'2026-10-01',until:'2026-10-07',account:'a',q:''};
const sources={accounts:[{id:'a',label:'WB основной',provider:'wb',configured:true,streams:[]}],jobs:[]};
const report={status:'incomplete',revenue:'100.00',expenses:'0.00',known_result:'100.00',profit:null,unallocated:'0.00',methodology:'management-v1',revenue_basis:'Synthetic source',gaps:[{kind:'costs',message:'Не подтверждена себестоимость периода.'}],components:[],products:[],sources:[],sales_sources:[]};
function view(mode:'sources'|'offers'|'stocks'|'profit',actor=user){return render(<MarketplaceOperationsWorkspace user={actor} mode={mode} context={context} onContext={vi.fn()} onNavigate={vi.fn()}/>);}
describe('Marketplace operating workspaces',()=>{
 it('never shows a confirmed profit when costs are absent',async()=>{
  vi.mocked(api).mockImplementation(async path=>path==='/marketplace-work/sources'?sources:report);view('profit');
  expect(await screen.findByText('Не рассчитана')).toBeTruthy();expect(screen.getByText('Не подтверждена себестоимость периода.')).toBeTruthy();
  expect(screen.getByText(/Результат по известным компонентам/)).toBeTruthy();
 });
 it('keeps a late previous employee response out of a new session',async()=>{
  let resolveOld:(value:unknown)=>void=()=>{};
  const old=new Promise(resolve=>{resolveOld=resolve;});let reads=0;
  vi.mocked(api).mockImplementation(async path=>path==='/marketplace-work/sources'?sources:++reads===1?old:report);
  const result=view('profit');const next={...user,roles:['finance']};
  result.rerender(<MarketplaceOperationsWorkspace user={next} mode="profit" context={context} onContext={vi.fn()} onNavigate={vi.fn()}/>);
  await screen.findByText('Не рассчитана');resolveOld({...report,profit:'999999.00',status:'confirmed'});
  await waitFor(()=>expect(screen.queryByText('999 999,00 ₽')).toBeNull());
 });
 it('requires explicit packaging and internal SKU confirmation',async()=>{
  const sku={id:'s',code:'ST-1',name:'Внутренний товар',version:3,status:'active'};
  const offer={id:'offer',name:'Пакет 6 штук',article:'Article',external_sku:'123',provider:'wb',account:'WB',version:2,sku_id:null,sku_name:null,packaging:null,unit_factor:null,suggestions:[]};
  vi.mocked(api).mockImplementation(async (path,method)=>method==='PUT'?{ok:true}:path==='/marketplace-work/sources'?sources:path.startsWith('/catalog-options/')?sku:path.startsWith('/catalog-page?')?{items:[sku],has_more:false,next_cursor:null}: {items:[offer],has_more:false});
  view('offers');fireEvent.click(await screen.findByRole('button',{name:/Пакет 6 штук/}));
  expect(screen.getByRole('spinbutton',{name:'Внутренних единиц в предложении'}).getAttribute('value')).toBe('1');
  expect((screen.getByRole('button',{name:'Подтвердить связь'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(await screen.findByRole('button',{name:'Выбрать ST-1 · Внутренний товар'}));
  fireEvent.change(screen.getByRole('spinbutton',{name:'Внутренних единиц в предложении'}),{target:{value:'6'}});
  fireEvent.click(screen.getByRole('button',{name:'Подтвердить связь'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls).toContainEqual(['/marketplace-work/offers/offer/mapping','PUT',{version:2,sku_id:'s',sku_version:3,packaging:'product',unit_factor:6}]));
 });
 it('does not offer source setup to a read-only employee',async()=>{
  vi.mocked(api).mockResolvedValue({accounts:[],jobs:[]});view('sources',{...user,permissions:['integrations.read']});
  await screen.findByText('Подключите основные кабинеты');expect(screen.queryByRole('button',{name:'Подготовить кабинеты WB и Ozon'})).toBeNull();
 });
 it('keeps unknown lots visible and opens stock provenance',async()=>{
  vi.mocked(api).mockImplementation(async path=>path==='/marketplace-work/sources'?sources:path.includes('/facts/')?{raw:{quantity:4}}:{items:[{id:'stock',name:'Товар',external_sku:'123',provider:'wb',account:'WB',warehouse:'Склад',status:'quantity',quantity:4,observed_at:'2026-10-10T10:00:00Z'}],has_more:false});
  view('stocks');fireEvent.click(await screen.findByRole('button',{name:'4'}));
  await screen.findByText('Исходные операции и подтверждения');
  expect(screen.getByText(/Связь с партиями и сроками годности неизвестна/)).toBeTruthy();
  expect(vi.mocked(api).mock.calls.some(([path])=>path==='/marketplace-work/facts/stock')).toBe(true);
 });
 it('allows revenue drilldown beyond the first page of source operations',async()=>{
  vi.mocked(api).mockImplementation(async path=>{
   if(path==='/marketplace-work/sources')return sources;
   if(path.includes('/operations?'))return {items:[{id:'operation',source_id:'synthetic',day:'2026-10-07',external_sku:path.includes('offset=25')?'999':'123',category:'sale',amount:'100.00',quantity:1,revision:1}],has_more:!path.includes('offset=25')};
   return report;
  });
  view('profit');fireEvent.click(await screen.findByRole('button',{name:/^Выручка после возвратов/}));
  fireEvent.click(await screen.findByRole('button',{name:'Следующие операции'}));
  expect(await screen.findByText(/товар площадки 999/)).toBeTruthy();
  expect((screen.getByRole('button',{name:'Следующие операции'}) as HTMLButtonElement).disabled).toBe(true);
 });
});
