import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {ProductEconomics} from '../features/finance/ProductEconomics';
import {CalculationUnitCosts} from '../features/finance/CalculationUnitCosts';
import type {EconomyOffer,EconomyPreview,ScenarioInput} from '../features/finance/productEconomics';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['finance.read','finance.write']})}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('month=2026-10'),usePathname:()=>'/finance/unit',useRouter:()=>({push:vi.fn()})}));
const offer:EconomyOffer={offer_id:'offer-1',sku_id:'sku-1',code:'ECO-1',name:'Тестовый товар',account_id:'account-1',account:'Кабинет 1',provider:'wb',external_sku:'123',factor:2,price:'1000',price_loaded_at:'2026-10-30T09:00:00Z',price_day:'2026-10-30',price_fresh:true,unit_cost:'200',cost_effective_on:'2026-01-01',cost_version:1,cost_expected_version:1,cost_unit:'ед. каталога',expenses:'380',profit:'420',margin:'42',expense_percent:'30',expense_fixed:'80',history:{since:'2026-10-02',until:'2026-10-29',complete:true,units:'28',average_sale_price:'950'},actual:{units:'5',revenue:'4750',profit:null,complete:false},actions:[]};
const second={...offer,offer_id:'offer-2',account:'Кабинет 2',factor:1,price:'2000',unit_cost:'100',profit:'1220'};
let savedBody:unknown;
const preview=(inputs:ScenarioInput):EconomyPreview=>({inputs,preview_hash:'a'.repeat(64),source_hash:'b'.repeat(64),pnl:{rows:[],totals:[],complete:false,unallocated:{marketplace:null}},items:inputs.items.map(item=>({offer_id:item.offer_id,sku_id:'sku-1',name:offer.name,account:offer.account,provider:'wb',external_sku:'123',units:item.units,now:{price:'1000',unit_cost:'200',expenses:'380',profit:'420'},plan:{price:'1100',unit_cost:'200',expenses:'410',profit:'490'},totals:{price:'34100',unit_cost:'6200',expenses:'12710',profit:'15190'},complete:true,drivers:{price:'3100',cost:'0',expenses:'-930',quantity:'0',month:'2170',per_unit:'70'},expense_basis:'Оценка по отчёту'}))});
function mount(node=<ProductEconomics/>){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{node}</QueryClientProvider>)}
beforeEach(()=>{
 savedBody=undefined;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path==='/v2/finance/economics?month=2026-10')return {month:'2026-10',as_of:'2026-10-30',items:[offer,second],shared:[]};
  if(path.includes('/scenarios?'))return {items:[]};
  if(path.endsWith('/compare'))return preview(body as ScenarioInput);
  if(path.endsWith('/costs')&&method!=='POST')return {items:[{id:'cost-1',version:1,unit_cost:'100',effective_on:'2026-01-01',state:'confirmed',unit:'ед. каталога',source_ref:'Счёт поставщика'}]};
  if(path.endsWith('/cost-impact'))return {old_cost:'100',new_cost:'150',effective_on:'2026-10-30',state:'confirmed',preview_hash:'d'.repeat(64),periods:[{month:'2026-10',units:12,profit_delta:'-600',complete:true,closed:true,href:'/finance/pnl/readiness?month=2026-10'}],note:'Закрытые месяцы сохраняют значения.'};
  if(path.endsWith('/costs')&&method==='POST'){savedBody=body;return {id:'cost-2'}}
  throw new Error('Unexpected API '+path);
 });
});
afterEach(()=>{vi.mocked(api).mockReset();vi.unstubAllGlobals()});

it('keeps separate accounts and separates current API prices from historical averages',async()=>{
 mount();
 const table=within(await screen.findByRole('region',{name:'Экономика предложений'}));
 expect(table.getAllByRole('row')).toHaveLength(3);
 expect(table.getByText(/Кабинет 1/)).toBeTruthy();expect(table.getByText(/Кабинет 2/)).toBeTruthy();
 fireEvent.click(table.getAllByRole('button',{name:'Тестовый товар'})[0]);
 const dialog=within(await screen.findByRole('dialog'));
 expect(dialog.getByText(/Средняя цена прошлых продаж/).textContent).toContain('950');
 expect(dialog.getByText(/Факт за месяц/).textContent).toContain('предварительный');
 expect(dialog.getByText(/Одна продажа/).textContent).toContain('2 ед. каталога');
});

it('previews cost consequences before saving and sends the reviewed hash',async()=>{
 mount();fireEvent.click((await screen.findAllByRole('button',{name:'Тестовый товар'}))[0]);
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.change(dialog.getByLabelText('Сумма за единицу каталога, ₽'),{target:{value:'150'}});
 fireEvent.change(dialog.getByLabelText('Основание'),{target:{value:'Исправленный счёт 123'}});
 fireEvent.click(dialog.getByRole('button',{name:'Показать последствия'}));
 await dialog.findByText(/требуется корректировка/);
 expect(savedBody).toBeUndefined();
 fireEvent.click(dialog.getByRole('button',{name:'Подтвердить изменение'}));
 await waitFor(()=>expect(savedBody).toMatchObject({impact_hash:'d'.repeat(64),expected_version:1,lines:[{unit_price:'150'}]}));
});

it('preserves entered scenario values after a conflict and saves a separate copy',async()=>{
 vi.spyOn(window,'confirm').mockReturnValue(true);
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path==='/v2/finance/economics?month=2026-10')return {month:'2026-10',as_of:'2026-10-30',items:[offer],shared:[]};
  if(path.includes('/scenarios?'))return {items:[]};
  if(path.endsWith('/compare'))return preview(body as ScenarioInput);
  if(path.endsWith('/scenarios')){savedBody=body;throw Object.assign(new Error('Сценарий изменился'),{status:409})}
  throw new Error(path);
 });
 mount();fireEvent.click(screen.getByRole('button',{name:'Планирование'}));
 fireEvent.click((await screen.findAllByRole('button',{name:'Тестовый товар'}))[0]);
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.change(dialog.getByLabelText('Продажи за месяц, предложений'),{target:{value:'31'}});
 fireEvent.click(dialog.getByRole('button',{name:'Добавить изменение условий'}));
 fireEvent.change(dialog.getByLabelText('Предполагаемая цена, ₽'),{target:{value:'1100'}});
 fireEvent.click(dialog.getByRole('button',{name:'Применить к сценарию'}));
 fireEvent.click(screen.getByRole('button',{name:'Пересчитать'}));
 await screen.findByRole('heading',{name:'Результат плана'});
 fireEvent.click(screen.getByRole('button',{name:'Сохранить сценарий'}));
 await screen.findByText(/Введённые значения сохранены в форме/);
 expect(savedBody).toMatchObject({inputs:{items:[{units:31,conditions:[{price:'1100'}]}]}});
 fireEvent.click(screen.getByRole('button',{name:'Сохранить копию'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.filter(([p])=>p.endsWith('/scenarios'))).toHaveLength(2));
 expect(savedBody).toMatchObject({scenario_id:null,expected_revision_id:null,inputs:{items:[{units:31}]}});
});

it('shows the same offer actions on mobile cards',async()=>{
 vi.stubGlobal('matchMedia',vi.fn(()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()})));
 mount();await screen.findAllByRole('button',{name:'Тестовый товар'});
 expect(screen.queryByRole('region',{name:'Экономика предложений'})).toBeNull();
 expect(screen.getAllByRole('button',{name:'Цена и себестоимость'})).toHaveLength(2);
 fireEvent.click(screen.getAllByRole('button',{name:'Цена и себестоимость'})[1]);
 expect(within(await screen.findByRole('dialog')).getByText(/Кабинет 2/)).toBeTruthy();
});

it('previews pasted costs through the existing bulk review API',async()=>{
 vi.mocked(api).mockImplementation(async(path,_method,body)=>{
  savedBody=body;
  if(path.endsWith('/unit-costs/preview'))return {effective_on:'2026-10-30',history_start:'2026-01-01',today:'2026-10-30',items:[],summary:{},fingerprint:'f'.repeat(64)};
  throw new Error(path);
 });
 mount(<CalculationUnitCosts write/>);
 fireEvent.change(screen.getByLabelText('Артикул — стоимость'),{target:{value:'ECO-1 — 120,50\nECO-2\t240'}});
 fireEvent.click(screen.getByRole('button',{name:'Показать различия'}));
 await waitFor(()=>expect(savedBody).toMatchObject({rows:[{code:'ECO-1',cost:'120.50',source_cost:'120,50'},{code:'ECO-2',cost:'240',source_cost:'240'}]}));
 expect(vi.mocked(api).mock.calls.every(([p])=>p.endsWith('/preview'))).toBe(true);
});
