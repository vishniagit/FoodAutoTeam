import {beforeEach,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ProductRegistry} from '../features/products/ProductRegistry';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({query:'',push:vi.fn()}));
const session=vi.hoisted(()=>({roles:['head'],permissions:['catalog.read','tasks.write','finance.read']}));
vi.mock('next/navigation',()=>({useRouter:()=>({push:nav.push}),usePathname:()=>'/products',useSearchParams:()=>new URLSearchParams(nav.query)}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const product={id:'sku-1',name:'Печенье без сахара',code:'TEST-1',units:12,stock:7,days_stock:'15',revenue:'1500',channels:{wb:{sales_complete:true}},photo_url:null,attention:[]};
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});const tree=()=> <QueryClientProvider client={client}><ProductRegistry/></QueryClientProvider>;const result=render(tree());return {...result,refresh:()=>result.rerender(tree())};}
beforeEach(()=>{nav.query='';nav.push.mockReset().mockImplementation((url:string)=>{nav.query=url.split('?')[1]??'';});session.permissions=['catalog.read','tasks.write','finance.read'];vi.mocked(api).mockReset().mockImplementation(async path=>path.startsWith('/v2/products/attention')?{total:1,kinds:[{key:'cost',label:'Нет себестоимости',count:1,tone:'neutral'}]}:{items:[product],total:1});});
it('opens the operational table by default and preserves an explicit card view',async()=>{
 const view=mount();await screen.findByRole('region',{name:'Товары'});
 expect(screen.getByRole('button',{name:'Таблица'}).getAttribute('aria-pressed')).toBe('true');
 nav.query='view=tiles&period=7';view.refresh();await screen.findByRole('region',{name:'Карточки товаров'});
 expect(screen.getByRole('button',{name:'Карточки'}).getAttribute('aria-pressed')).toBe('true');
});
it('submits search explicitly, preserves the period and resets pagination',async()=>{
 nav.query='period=7&from=2026-10-01&to=2026-10-07&offset=25';mount();await screen.findByRole('region',{name:'Товары'});
 const search=screen.getByRole('textbox',{name:'Поиск по товару'});fireEvent.change(search,{target:{value:'печенье'}});expect(nav.push).not.toHaveBeenCalled();fireEvent.submit(search.closest('form')!);
 const params=new URL('http://test'+nav.push.mock.calls[0][0]).searchParams;expect(params.get('q')).toBe('печенье');expect(params.get('period')).toBe('7');expect(params.get('from')).toBe('2026-10-01');expect(params.has('offset')).toBe(false);
});
it('keeps detailed problem filters available and marks the applied choice',async()=>{
 const view=mount();await screen.findByRole('region',{name:'Товары'});
 const group=screen.getByRole('group',{name:'Проблемы товаров'}),details=group.querySelector('details')!;details.open=true;
 fireEvent.click(within(group).getByRole('button',{name:'Нет себестоимости 1'}));expect(details.open).toBe(false);view.refresh();
 expect(new URLSearchParams(nav.query).get('problem')).toBe('cost');expect(within(screen.getByRole('group',{name:'Проблемы товаров'})).getByText('Нет себестоимости',{selector:'summary'}).getAttribute('data-active')).toBe('true');
});
it('clears the selected problem and status while preserving the reporting period',async()=>{
 nav.query='q=test&status=archived&problem=cost&offset=25&period=90';mount();await screen.findByRole('region',{name:'Товары'});fireEvent.click(screen.getByRole('button',{name:'Сбросить поиск и фильтры'}));const params=new URLSearchParams(nav.query);expect(params.get('period')).toBe('90');for(const key of ['q','status','problem','offset'])expect(params.has(key)).toBe(false);
});
it('does not expose finance or bulk selection to a reader',async()=>{
 session.permissions=['catalog.read'];mount();const region=await screen.findByRole('region',{name:'Товары'});expect(within(region).queryByRole('checkbox')).toBeNull();expect(within(region).queryByText('Выручка')).toBeNull();const menu=region.querySelector('details')!;menu.open=true;expect(within(menu).queryByRole('link',{name:'Экономика'})).toBeNull();expect(within(menu).getByRole('link',{name:'Продажи'}).getAttribute('href')).toBe('/products/sku-1/sales');
});
it('closes the product action disclosure with Escape and keeps navigation context',async()=>{
 nav.query='period=7';mount();const region=await screen.findByRole('region',{name:'Товары'});const menu=region.querySelector('details')!;menu.open=true;expect(within(menu).getByRole('link',{name:'Остатки'}).getAttribute('href')).toBe('/products/sku-1/stock?period=7');fireEvent.keyDown(menu,{key:'Escape'});expect(menu.open).toBe(false);expect(document.activeElement).toBe(menu.querySelector('summary'));
});
