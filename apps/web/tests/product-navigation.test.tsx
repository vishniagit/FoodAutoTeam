import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ProductLayout} from '../features/products/ProductCard';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({query:'q=мармелад&offset=25&view=table&period=30',path:'/products/a/data',push:vi.fn()}));
const user=vi.hoisted(()=>({roles:['head'],permissions:['catalog.read','content.read','procurement.read','finance.read'],role_names:{},demo:false}));
vi.mock('next/navigation',()=>({usePathname:()=>nav.path,useSearchParams:()=>new URLSearchParams(nav.query),useRouter:()=>({push:nav.push})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>user}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const product=(id:string)=>({id,name:id==='a'?'Товар А':'Товар Б',code:id.toUpperCase(),status:'active',brand:'',photo_url:null,channels:{},sales_complete:true,stock_complete:true,unit_factor_confirmed:true,updated_at:'2026-10-17T10:00:00Z',stock:10,units:20,days_stock:'15',revenue:'500',margin:'20'});
function deferred(){let resolve!:(value:ReturnType<typeof product>)=>void;const promise=new Promise<ReturnType<typeof product>>(done=>{resolve=done});return {promise,resolve};}
function mount(id='a'){const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0}}});const tree=(id:string)=><QueryClientProvider client={client}><ProductLayout id={id}><p>Рабочие данные {id}</p></ProductLayout></QueryClientProvider>;const view=render(tree(id));return {...view,replace:(id:string)=>view.rerender(tree(id))};}
beforeEach(()=>{nav.query='q=мармелад&offset=25&view=table&period=30';nav.path='/products/a/data';nav.push.mockReset();user.permissions=['catalog.read','content.read','procurement.read','finance.read'];vi.mocked(api).mockReset().mockImplementation(async path=>product(path.includes('/b/')?'b':'a') as never)});
it('does not show the preceding product while another SKU is loading',async()=>{
 const pending=deferred();vi.mocked(api).mockImplementation(async path=>path.includes('/b/')?pending.promise as never:product('a') as never);
 const view=mount();await screen.findByRole('heading',{name:'Товар А'});view.replace('b');expect(screen.queryByRole('heading',{name:'Товар А'})).toBeNull();expect(screen.queryByText('Рабочие данные a')).toBeNull();
 await act(async()=>pending.resolve(product('b')));await screen.findByRole('heading',{name:'Товар Б'});expect(document.querySelector('[data-ui=product-content]')?.getAttribute('data-sku')).toBe('b');
});
it('keeps the same product and workspace mounted when its period changes',async()=>{
 const pending=deferred();vi.mocked(api).mockImplementation(async path=>path.includes('since=')?pending.promise as never:product('a') as never);
 const view=mount();await screen.findByRole('heading',{name:'Товар А'});nav.query+='&from=2026-10-01&to=2026-10-07';view.replace('a');
 expect(screen.getByRole('heading',{name:'Товар А'})).toBeTruthy();expect(screen.getByText('Рабочие данные a')).toBeTruthy();await waitFor(()=>expect(screen.getByText('Обновляем показатели выбранного периода…')).toBeTruthy());
 await act(async()=>pending.resolve({...product('a'),units:50}));expect(await screen.findByText('50')).toBeTruthy();
});
it('preserves catalog state in the back link and avoids a scroll reset for period changes',async()=>{
 mount();await screen.findByRole('heading',{name:'Товар А'});const back=new URL(screen.getByRole('link',{name:'Товары'}).getAttribute('href')!,'http://test');expect(back.searchParams.get('view')).toBe('table');expect(back.searchParams.get('offset')).toBe('25');expect(back.searchParams.get('q')).toBe('мармелад');
 fireEvent.click(screen.getByRole('button',{name:'Период: 30 дней'}));fireEvent.click(screen.getByRole('menuitem',{name:'7 дней'}));expect(nav.push.mock.calls[0][1]).toEqual({scroll:false});
});
it('hides product workspaces that the current role cannot read',async()=>{
 user.permissions=['catalog.read'];mount();await screen.findByRole('heading',{name:'Товар А'});const tabs=within(screen.getByRole('navigation',{name:'Вкладки'}));for(const name of ['Контент','Закупка','Экономика'])expect(tabs.queryByRole('link',{name})).toBeNull();expect(tabs.getByRole('link',{name:'Данные'})).toBeTruthy();
});

it('shows six workspaces and keeps the product KPIs above the tabs',async()=>{
 mount();await screen.findByRole('heading',{name:'Товар А'});const tabs=within(screen.getByRole('navigation',{name:'Вкладки'}));
 expect(tabs.getAllByRole('link').map(link=>link.textContent)).toEqual(['Обзор','Данные','Продажи','Запас','Контент','Документы']);
 const metrics=screen.getByRole('region',{name:'Показатели товара'});expect(metrics.querySelectorAll('a')).toHaveLength(4);
 expect(metrics.compareDocumentPosition(screen.getByRole('navigation',{name:'Вкладки'}))&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 const economics=new URL(within(metrics).getByText('Маржа по базовой цене').closest('a')!.href);expect(economics.pathname).toBe('/products/a/sales');expect(economics.hash).toBe('#economics');
});
