import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {Orders} from '../features/supply/Orders';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(),usePathname:()=>'/supply/orders',useRouter:()=>({push:vi.fn()})}));
const fingerprint='f'.repeat(64);
const conditions={ready:true,state:'ready',moq:100,pack_size:12,lead_days:4,fingerprint,reason:null,settings_href:'/supply/parameters?sku=p',assignment_href:'/supply/sourcing?sku=p'};
const data={items:[],statuses:[],late:0,open_sum:'0',today:'2026-11-11',filter:{supplier:null,sku:null},can:{create:true,write:true,approve:true,cost:true},suppliers:[{id:'s',name:'Поставщик с общими подсказками',moq:1,pack_size:1,lead_days:45}],products:[{id:'p',name:'Товар с индивидуальными условиями',code:'P-1'}],primary:[{sku_id:'p',supplier_id:'s',lead_days:4}],prices:[]};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Orders sku="p"/></QueryClientProvider>)}
beforeEach(()=>vi.mocked(api).mockImplementation(async(path)=>{if(path.startsWith('/v2/supply/order-conditions?'))return conditions;if(path.startsWith('/v2/supply/orders'))return data;throw new Error(path)}));
afterEach(()=>vi.mocked(api).mockReset());
it('uses SKU terms and preserves a filled order on a source conflict',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>{if(path==='/purchase-orders')throw Object.assign(new Error('Условия закупки изменились; обновите основания'),{status:409});return original(path,method,body)});
 mount();fireEvent.click(await screen.findByRole('button',{name:'Новый заказ'}));const dialog=within(await screen.findByRole('dialog',{name:'Новый заказ поставщику'}));
 await dialog.findAllByText(/Минимальный заказ 100 шт/);expect(dialog.queryByText(/Минимальный заказ 1 шт/)).toBeNull();
 fireEvent.click(dialog.getByRole('button',{name:'Поставить 108 шт.'}));fireEvent.change(dialog.getByLabelText('Цена за шт., ₽'),{target:{value:'7'}});fireEvent.change(dialog.getByLabelText('Комментарий'),{target:{value:'Не терять при смене условий'}});
 fireEvent.click(dialog.getByRole('button',{name:'Создать заказ'}));await dialog.findAllByText(/Условия закупки изменились/);
 expect((dialog.getByLabelText('Количество, шт.') as HTMLInputElement).value).toBe('108');expect((dialog.getByLabelText('Комментарий') as HTMLTextAreaElement).value).toBe('Не терять при смене условий');
 await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path])=>path==='/purchase-orders')?.[2]).toMatchObject({quantity:108,conditions_fingerprint:fingerprint}));
});
it('does not claim global supplier hints are known when SKU terms are missing',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>path.startsWith('/v2/supply/order-conditions?')?{...conditions,ready:false,state:'incomplete',moq:null,pack_size:null,lead_days:null,reason:'Подтвердите условия товара'}:original(path,method,body));
 mount();fireEvent.click(await screen.findByRole('button',{name:'Новый заказ'}));const dialog=within(await screen.findByRole('dialog'));await dialog.findByText(/Минимальный заказ не указан/);expect(dialog.getByRole('link',{name:'Параметры закупки'}).getAttribute('href')).toBe('/supply/parameters?sku=p');expect(dialog.getByText(/Можно подготовить черновик/)).toBeTruthy();
});
