import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Prices} from '../features/sales/Prices';
import {api} from '../lib/api';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/sales/prices',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:[],permissions:['sales.read']})}));
vi.mock('../ui/MarketplaceLayoutContext',()=>({useMarketplaceLayout:()=>false}));
const item=(id:string,name:string)=>({id,name,code:id,provider:'wb',photo_url:null,units:10,units_before:8,recent:true,seller_price:'100',current_price:'110',buyer_price:'90',previous_price:'99',price_change:1,payout:'70',payout_share:70,marketplace_discount:10,price_index:null,cost:null,profit:null,margin:null,includes_logistics:false});
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><Prices mode="prices"/></QueryClientProvider>)}
beforeEach(()=>{localStorage.clear();vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));vi.mocked(api).mockResolvedValue({since:'2026-10-01',until:'2026-10-28',before_since:'2026-09-03',items:[item('one','Первый товар'),item('two','Второй товар')],current_loaded:false})});

it('uses the selected table or cards on a phone, preserves the filter and restores the selected view',async()=>{
 const view=mount();await screen.findByRole('region',{name:'Цены по товарам'});
 const modes=within(screen.getByRole('group',{name:'Вид цен'}));
 expect(modes.getByRole('button',{name:'Таблица'}).getAttribute('aria-pressed')).toBe('true');
 expect(screen.getByRole('table')).toBeTruthy();
 fireEvent.change(screen.getByRole('textbox',{name:'Поиск товара'}),{target:{value:'Второй'}});
 fireEvent.click(modes.getByRole('button',{name:'Карточки'}));
 expect(screen.queryByRole('table')).toBeNull();
 expect(screen.getByRole('link',{name:'Второй товар'})).toBeTruthy();
 expect(screen.queryByRole('link',{name:'Первый товар'})).toBeNull();
 expect((screen.getByRole('textbox',{name:'Поиск товара'}) as HTMLInputElement).value).toBe('Второй');
 view.unmount();mount();await screen.findByRole('link',{name:'Первый товар'});
 expect(within(screen.getByRole('group',{name:'Вид цен'})).getByRole('button',{name:'Карточки'}).getAttribute('aria-pressed')).toBe('true');
 expect(screen.queryByRole('table')).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Таблица'}));
 expect(screen.getByRole('table')).toBeTruthy();
 expect(vi.mocked(api).mock.calls.every(([,method])=>method!=='POST')).toBe(true);
});

it('keeps same-product packs in separate rows and exposes unknown pack actions in cards',async()=>{
 vi.mocked(api).mockResolvedValue({since:'2026-10-01',until:'2026-10-28',before_since:'2026-09-03',items:[
  {...item('one','Один товар'),offer_id:'single',account:'Кабинет 1',external_sku:'123',unit_factor:1},
  {...item('one','Один товар'),offer_id:'double',account:'Кабинет 2',external_sku:'321',unit_factor:null,unit_factor_confirmed:false,next_action:{label:'Проверить комплектацию',href:'/products/one/channels'}},
 ]});
 mount();await screen.findByRole('region',{name:'Цены по товарам'});
 expect(screen.getAllByRole('link',{name:'Один товар'})).toHaveLength(2);
 expect(screen.getByText(/Кабинет 1/)).toBeTruthy();expect(screen.getByText(/Кабинет 2/)).toBeTruthy();
 expect(screen.getByRole('link',{name:'Проверить комплектацию'}).getAttribute('href')).toBe('/products/one/channels');
 fireEvent.click(screen.getByRole('button',{name:'Карточки'}));
 expect(screen.getAllByRole('link',{name:'Один товар'})).toHaveLength(2);
 expect(screen.getByRole('link',{name:'Проверить комплектацию'}).getAttribute('href')).toBe('/products/one/channels');
});

