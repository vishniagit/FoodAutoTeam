import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {Supply} from '../features/workspace/Supply';
import {ReplenishmentDetails,type ReplenishmentEvidence} from '../features/workspace/ReplenishmentDetails';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['procurement.read','procurement.order.write','finance.read']})}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(),usePathname:()=>'/supply',useRouter:()=>({push:vi.fn()})}));
const pipeline:ReplenishmentEvidence={own:{physical:20,available:15,unavailable:5,quarantined:5,expired:0,tracked:20,free:10,reserved_shipments:5,consistent:true,over_reserved:false},
 available_for_horizon:10,expiring_before_arrival:0,incoming:20,overdue:8,gross_need:65,net_need:'35',early_gap:5,expected_on:'2026-11-15',horizon_until:'2026-11-22',order_by:'2026-11-01',warehouse_as_of:'2026-11-03',blockers:[],orders:[{id:'order-1',status:'approved',outstanding:20,expected_on:'2026-11-08',overdue:false,href:'/supply/orders/order-1'}],lots:[],lots_total:0,channels:[{provider:'wb',stock:10,daily:'3',need:65,stockout_on:'2026-11-06'}]};
const funding={unit_cost:'12.35',amount:'494.00',source_ref:'КП поставщика',quote_id:null,unpaid:'70.05',overdue_payments:'0',unplanned_orders:1,currency:'RUB'};
const row={id:'sku-1',code:'TEST',name:'Товар пополнения',version:2,parameter_version:3,stock:10,days_stock:'3',quantity:40,estimate_quantity:40,parameters_complete:true,reason:null,note:null,supplier_id:'supplier-1',supplier_version:1,supplier_name:'Поставщик',lead_days:12,moq:10,pack_size:10,enough:false,pipeline,funding,recommendation_hash:'a'.repeat(64)};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Supply/></QueryClientProvider>)}
beforeEach(()=>vi.mocked(api).mockImplementation(async(path)=>{
 if(path==='/v2/supply/recommendations')return {items:[row],suppliers:[{id:'supplier-1',name:'Поставщик',version:1,moq:10,pack_size:10,lead_days:12}]};
 if(path.endsWith('/preview'))return {items:[{sku:row.name,supplier:'Поставщик',quantity:40,unit_cost:'12.35',amount:'494.00',expected_on:pipeline.expected_on}],total:'494.00'};
 throw new Error(path);
}));
afterEach(()=>vi.mocked(api).mockReset());

it('explains dated incoming, early shortage and missing payment plans',()=>{
 render(<ReplenishmentDetails pipeline={pipeline} funding={funding} quantity={40}/>);
 expect(screen.getByText(/может не хватить 5 шт/)).toBeTruthy();
 expect(screen.getByText(/Просрочено к получению 8 шт/)).toBeTruthy();
 expect(screen.getByText(/Полная потребность в деньгах пока неизвестна/)).toBeTruthy();
 expect(screen.getByRole('link',{name:'Заказ order-1'}).getAttribute('href')).toBe('/supply/orders/order-1');
});

it('shows stock evidence without inventing procurement prices',()=>{
 render(<ReplenishmentDetails pipeline={pipeline} quantity={null}/>);
 expect(screen.queryByRole('heading',{name:'Деньги на закупку'})).toBeNull();
 expect(screen.getByText('Нужна проверка')).toBeTruthy();
});

it('prefills the actual procurement price and guards both preview and create',async()=>{
 let posted:unknown;
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path==='/v2/supply/orders'){posted=body;return {orders:[{id:'order-created'}]}}
  return original(path,method,body);
 });
 mount();fireEvent.click(await screen.findByRole('checkbox',{name:'Выбрать Товар пополнения'}));
 fireEvent.click(screen.getByRole('button',{name:/Сформировать заказы/}));
 const dialog=within(await screen.findByRole('dialog'));
 expect((dialog.getByLabelText('Закупочная цена, ₽') as HTMLInputElement).value).toBe('12.35');
 expect((dialog.getByLabelText('Ожидаемая дата') as HTMLInputElement).value).toBe(pipeline.expected_on);
 fireEvent.click(dialog.getByRole('button',{name:'Проверить заказ'}));
 fireEvent.click(await dialog.findByRole('button',{name:'Создать черновики и отправить на согласование'}));
 await waitFor(()=>expect(posted).toMatchObject({items:[{sku_id:'sku-1',parameter_version:3,recommendation_hash:'a'.repeat(64),unit_cost:'12.35',quantity:40}]}));
 const preview=vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/preview'))?.[2];
 expect((preview as {idempotency_key:string}).idempotency_key).toBe((posted as {idempotency_key:string}).idempotency_key);
});
