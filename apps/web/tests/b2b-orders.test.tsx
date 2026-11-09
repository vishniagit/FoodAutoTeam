import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {B2BOrders,type CustomerOrder} from '../features/discovery/B2BOrders';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const access=vi.hoisted(()=>({permissions:['crm.read','crm.write','finance.read','finance.write','catalog.read']}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>access}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(),usePathname:()=>'/sales/b2b/orders',useRouter:()=>({push:vi.fn()})}));
const order:CustomerOrder={id:'order-1',revision:3,status:'confirmed',reference:'CUSTOMER-123',customer_id:'customer-1',customer:'Клиент СТМ',deal_id:'deal-1',deal:'Поставка клиенту',source_ref:'Согласованные условия',note:'',delivery_on:'2026-11-12',payment_due_on:'2026-11-10',repeat_of:null,
 lines:[{sku_id:'sku-1',sku_version:1,name:'Товар клиента',code:'SKU-1',quantity:10,unit_price:'150.25',shipped_quantity:4,remaining_quantity:6}],shipments:[],payments:[],can_edit:true,can_record_payment:true,
 summary:{total:'1502.50',shipped_value:'601',paid:'250.10',known_paid:'250.10',remaining_payment:'1252.40',receivable:'350.90',overdue_receivable:'0',complete:true,warnings:[],cogs:'400',contribution:'201'},history:[]};
const cash={id:'cash-1',day:'2026-11-04',amount:'1000',counterparty:'Клиент СТМ',source_hash:'a'.repeat(64)};
const issue={id:'issue-1',quantity:10,reference:'OUT-123',source_hash:'b'.repeat(64)};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><B2BOrders/></QueryClientProvider>)}
beforeEach(()=>{access.permissions=['crm.read','crm.write','finance.read','finance.write','catalog.read'];vi.mocked(api).mockImplementation(async(path)=>{
 if(path.startsWith('/v2/b2b/orders?'))return {items:[order],has_more:false};
 if(path==='/v2/b2b/orders/order-1')return order;
 if(path.startsWith('/v2/b2b/orders/cash-options'))return {items:[cash],has_more:false};
 if(path.startsWith('/v2/b2b/orders/issue-options'))return {items:[issue],has_more:false};
 if(path.startsWith('/v2/b2b/orders/deal-options'))return {items:[{id:'deal-1',version:2,title:'Поставка клиенту',customer:'Клиент СТМ',customer_id:'customer-1'}],has_more:false};
 if(path==='/catalog-options/sku-1')return {id:'sku-1',name:'Товар клиента',code:'SKU-1',version:1,status:'active'};
 throw new Error(path);
})});
afterEach(()=>vi.mocked(api).mockReset());

it('shows order fulfilment separately from cash, receivables and contribution',async()=>{
 mount();const region=within(await screen.findByRole('region',{name:'Заказы клиентов'}));
 expect(region.getByRole('heading',{name:'CUSTOMER-123'})).toBeTruthy();
 expect(region.getByText('Дебиторская задолженность')).toBeTruthy();
 fireEvent.click(region.getByRole('button',{name:'Открыть заказ'}));
 const dialog=within(await screen.findByRole('dialog'));
 await dialog.findByText('Товар клиента');
 expect(dialog.getByText(/Отгружено 4; осталось 6 шт/)).toBeTruthy();
 expect(dialog.getByRole('button',{name:'Связать поступление'})).toBeTruthy();
});

it.each([false,true])('offers the inventory journal link only with procurement read access: %s',async(allowed)=>{
 if(allowed)access.permissions.push('procurement.read');
 mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть заказ'}));
 const dialog=within(await screen.findByRole('dialog'));fireEvent.click(await dialog.findByRole('button',{name:'Связать отгрузку'}));
 const link=dialog.queryByRole('link',{name:'Оформить отпуск со склада'});
 if(allowed){expect(link?.getAttribute('href')).toBe('/supply/issues?sku=sku-1');expect(link?.getAttribute('target')).toBe('_blank');expect(link?.getAttribute('rel')).toBe('noopener noreferrer')}
 else expect(link).toBeNull();
});

it('requires explicit customer/order confirmation before linking a cash source',async()=>{
 let saved:unknown;
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{if(path.endsWith('/events')){saved=body;return order}return original(path,method,body)});
 mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть заказ'}));
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.click(await dialog.findByRole('button',{name:'Связать поступление'}));
 await waitFor(()=>expect(dialog.getByRole('option',{name:/Клиент СТМ.*1.*000/})).toBeTruthy());
 fireEvent.change(dialog.getByLabelText('Проверенное поступление'),{target:{value:'cash-1'}});
 fireEvent.change(dialog.getByLabelText('Сумма, относящаяся к заказу, ₽'),{target:{value:'250.10'}});
 fireEvent.change(dialog.getByLabelText('Документ или основание'),{target:{value:'Счёт CUSTOMER-123'}});
 fireEvent.change(dialog.getByLabelText('Результат или причина'),{target:{value:'Подтверждено назначение оплаты'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить действие'}));
 expect(saved).toBeUndefined();
 fireEvent.click(dialog.getByRole('checkbox',{name:/Подтверждаю: выбранное поступление/}));
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить действие'}));
 await waitFor(()=>expect(saved).toMatchObject({action:'payment',revision:3,cash_entry_id:'cash-1',source_hash:'a'.repeat(64),customer_id:'customer-1',attribution:'confirmed_customer_order',amount:'250.10',occurred_on:'2026-11-04'}));
});

it('uses a selected stock issue and preserves entered evidence after a conflict',async()=>{
 let saved:unknown;
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{if(path.endsWith('/events')){saved=body;throw Object.assign(new Error('Складской документ изменился'),{status:409})}return original(path,method,body)});
 mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть заказ'}));
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.click(await dialog.findByRole('button',{name:'Связать отгрузку'}));
 await dialog.findByRole('option',{name:/OUT-123/});
 fireEvent.change(dialog.getByLabelText('Проведённое складское выбытие'),{target:{value:'issue-1'}});
 fireEvent.change(dialog.getByLabelText('Количество из складского документа'),{target:{value:'2'}});
 fireEvent.change(dialog.getByLabelText('Документ или основание'),{target:{value:'Накладная 123'}});
 fireEvent.change(dialog.getByLabelText('Результат или причина'),{target:{value:'Передано клиенту две единицы'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить действие'}));
 await dialog.findByText('Складской документ изменился');
 expect(saved).toMatchObject({revision:3,action:'shipment',sku_id:'sku-1',quantity:2,inventory_issue_id:'issue-1',source_hash:'b'.repeat(64)});
 expect((dialog.getByLabelText('Результат или причина') as HTMLTextAreaElement).value).toBe('Передано клиенту две единицы');
});

it('edits a draft through a new revision while preserving prices after a conflict',async()=>{
 let saved:unknown;
 const draft={...order,status:'draft',revision:1} as CustomerOrder;
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path==='/v2/b2b/orders/order-1')return draft;
  if(path.endsWith('/events')){saved=body;throw Object.assign(new Error('Заказ изменился'),{status:409})}
  return original(path,method,body);
 });
 mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть заказ'}));
 let dialog=within(await screen.findByRole('dialog'));
 fireEvent.click(await dialog.findByRole('button',{name:'Изменить черновик'}));
 dialog=within(await screen.findByRole('dialog'));
 fireEvent.change(await dialog.findByLabelText('Согласованная цена за единицу, ₽'),{target:{value:'200.75'}});
 fireEvent.change(dialog.getByLabelText('Причина исправления'),{target:{value:'Уточнены условия клиента'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить черновик заказа'}));
 await dialog.findByText('Заказ изменился');
 expect(saved).toMatchObject({revision:1,action:'revise',lines:[{sku_id:'sku-1',quantity:10,unit_price:'200.75'}]});
 expect((dialog.getByLabelText('Согласованная цена за единицу, ₽') as HTMLInputElement).value).toBe('200.75');
});
