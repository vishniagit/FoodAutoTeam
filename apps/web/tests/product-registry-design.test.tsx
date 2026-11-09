import {beforeEach,expect,it,vi} from 'vitest';
import {act,fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ProductRegistry} from '../features/products/ProductRegistry';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({query:'',push:vi.fn()}));
const session=vi.hoisted(()=>({roles:['head'],permissions:['catalog.read','tasks.write','finance.read','sales.read']}));
vi.mock('next/navigation',()=>({useRouter:()=>({push:nav.push}),usePathname:()=>'/products',useSearchParams:()=>new URLSearchParams(nav.query)}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const product={id:'sku-1',name:'Печенье без сахара',code:'TEST-1',units:12,stock:7,days_stock:'15',revenue:'1500',channels:{wb:{sales_complete:true}},photo_url:null,attention:[{key:'cost',label:'Нет себестоимости',count:1,tone:'neutral'}]};
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});const tree=()=> <QueryClientProvider client={client}><ProductRegistry/></QueryClientProvider>;const result=render(tree());return {...result,refresh:()=>result.rerender(tree())};}
beforeEach(()=>{vi.unstubAllGlobals();vi.restoreAllMocks();localStorage.clear();nav.query='';nav.push.mockReset().mockImplementation((url:string)=>{nav.query=url.split('?')[1]??'';});session.permissions=['catalog.read','tasks.write','finance.read','sales.read'];vi.mocked(api).mockReset().mockImplementation(async path=>path.endsWith('/channels')?[{id:'offer',provider:'wb',external_sku:'123'}]:{items:[product],total:1});});
it('opens the desktop table by default and preserves an explicit card view',async()=>{
 const view=mount();await screen.findByRole('region',{name:'Товары'});
 expect(screen.getByRole('button',{name:'Таблица'}).getAttribute('aria-pressed')).toBe('true');
 nav.query='view=tiles&period=7';view.refresh();await screen.findByRole('region',{name:'Карточки товаров'});
 expect(screen.getByRole('button',{name:'Карточки'}).getAttribute('aria-pressed')).toBe('true');
});
it('uses the same WB then Ozon badge order in the table and cards and omits a noninteractive sort label',async()=>{
 vi.mocked(api).mockResolvedValue({items:[{...product,channels:{ozon:{sales_complete:true},wb:{sales_complete:true}}}],total:1});
 const view=mount();const table=await screen.findByRole('region',{name:'Товары'});const badges=table.querySelector('tbody tr td[data-label="Площадки"]')!;expect(badges.textContent).toBe('WBOzon');expect(screen.queryByText('Порядок: по названию')).toBeNull();
 nav.query='view=tiles';view.refresh();const cards=await screen.findByRole('region',{name:'Карточки товаров'});expect([...cards.querySelectorAll('.fat-badge')].map(e=>e.textContent)).toEqual(['WB','Ozon']);
});
it('defaults to cards on phones without an explicit view',async()=>{
 vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 mount();await screen.findByRole('region',{name:'Карточки товаров'});expect(screen.queryByRole('region',{name:'Товары'})).toBeNull();
});
it('adapts the default view to the available container width and preserves an explicit table choice',async()=>{
 let width=600,resize:()=>void=()=>{};
 vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(()=>({width,height:0,x:0,y:0,top:0,bottom:0,left:0,right:width,toJSON:()=>({})}));
 vi.stubGlobal('ResizeObserver',class{constructor(callback:()=>void){resize=callback}observe(){}disconnect(){}});
 const view=mount();await screen.findByRole('region',{name:'Карточки товаров'});
 width=1000;await act(async()=>resize());await screen.findByRole('region',{name:'Товары'});
 width=600;await act(async()=>resize());await screen.findByRole('region',{name:'Карточки товаров'});
 nav.query='view=table';view.refresh();await screen.findByRole('region',{name:'Товары'});
});
it('preserves a saved table choice on a narrow screen',async()=>{
 localStorage.setItem('foodautoteam:catalog-view','table');vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 mount();await screen.findByRole('region',{name:'Товары'});
});
it('remembers the desktop choice on a new catalog visit',async()=>{
 const view=mount();await screen.findByRole('region',{name:'Товары'});fireEvent.click(screen.getByRole('button',{name:'Карточки'}));view.refresh();await screen.findByRole('region',{name:'Карточки товаров'});
 nav.query='';view.refresh();expect(screen.getByRole('button',{name:'Карточки'}).getAttribute('aria-pressed')).toBe('true');expect(localStorage.getItem('foodautoteam:catalog-view')).toBe('tiles');
});
it('keeps view switching usable when local storage is disabled',async()=>{
 vi.spyOn(Storage.prototype,'getItem').mockImplementation(()=>{throw new Error('Disabled')});vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('Disabled')});
 const view=mount();await screen.findByRole('region',{name:'Товары'});fireEvent.click(screen.getByRole('button',{name:'Карточки'}));view.refresh();await screen.findByRole('region',{name:'Карточки товаров'});
});
it('submits search explicitly, preserves the period and resets pagination',async()=>{
 nav.query='period=7&from=2026-10-01&to=2026-10-07&offset=25';mount();await screen.findByRole('region',{name:'Товары'});
 const search=screen.getByRole('textbox',{name:'Поиск по товару'});fireEvent.change(search,{target:{value:'печенье'}});expect(nav.push).not.toHaveBeenCalled();fireEvent.submit(search.closest('form')!);
 const params=new URL('http://test'+nav.push.mock.calls[0][0]).searchParams;expect(params.get('q')).toBe('печенье');expect(params.get('period')).toBe('7');expect(params.get('from')).toBe('2026-10-01');expect(params.has('offset')).toBe(false);
});
it('applies search after a pause in typing without a separate submit button',async()=>{
 nav.query='period=7';mount();await screen.findByRole('region',{name:'Товары'});expect(screen.queryByRole('button',{name:'Найти'})).toBeNull();
 vi.useFakeTimers();try{fireEvent.change(screen.getByRole('textbox',{name:'Поиск по товару'}),{target:{value:'печенье '}});expect(nav.push).not.toHaveBeenCalled();vi.advanceTimersByTime(500);}finally{vi.useRealTimers()}
 const params=new URL('http://test'+nav.push.mock.calls[0][0]).searchParams;expect(params.get('q')).toBe('печенье');expect(params.get('period')).toBe('7');
});
it('filters by marketplace with one select instead of per-marketplace chips',async()=>{
 mount();await screen.findByRole('region',{name:'Товары'});expect(screen.queryByRole('button',{name:/^Только /})).toBeNull();
 const marketplace=await screen.findByRole('combobox',{name:'Площадка'});await within(marketplace).findByRole('option',{name:'WB · 1'});fireEvent.change(marketplace,{target:{value:'ozon'}});expect(new URLSearchParams(nav.query).get('provider')).toBe('ozon');
});
it('keeps rows compact: hides zero chips, the all-clear line and dash badges',async()=>{
 vi.mocked(api).mockResolvedValue({items:[{...product,days_stock:null,stock:null,attention:[]}],total:1});
 mount();const table=await screen.findByRole('region',{name:'Товары'});await screen.findByRole('combobox',{name:'Площадка'});
 expect(screen.queryByRole('button',{name:/^Мало запаса/})).toBeNull();expect(screen.queryByText(/Без замечаний/)).toBeNull();
 const days=table.querySelector('tbody td[data-label="Дней запаса"]')!;expect(days.textContent).toBe('—');expect(days.querySelector('.fat-badge')).toBeNull();
 expect(within(table).getByRole('link',{name:'Печенье без сахара'}).getAttribute('title')).toBe('Печенье без сахара');
});
it('puts missing cost and low stock in visible chips with real counts',async()=>{
 const view=mount();await screen.findByRole('button',{name:'Без себестоимости 1'});
 const group=screen.getByRole('group',{name:'Проблемы товаров'});fireEvent.click(within(group).getByRole('button',{name:'Без себестоимости 1'}));view.refresh();
 expect(new URLSearchParams(nav.query).get('problem')).toBe('cost');expect(within(screen.getByRole('group',{name:'Проблемы товаров'})).getByRole('button',{name:'Без себестоимости 1'}).getAttribute('aria-pressed')).toBe('true');
 expect(screen.getByRole('button',{name:'Мало запаса 1'})).toBeTruthy();
});
it('clears the problem, marketplace and stock filters while keeping the period',async()=>{
 nav.query='q=test&status=archived&problem=cost&stock=low&provider=wb&offset=25&period=90';mount();await screen.findByRole('button',{name:'Сбросить'});fireEvent.click(screen.getByRole('button',{name:'Сбросить'}));const params=new URLSearchParams(nav.query);expect(params.get('period')).toBe('90');for(const key of ['q','status','problem','stock','provider','offset'])expect(params.has(key)).toBe(false);
});
it('offers only permitted actions to a catalog reader and resolves actual marketplace links',async()=>{
 session.permissions=['catalog.read'];mount();const region=await screen.findByRole('region',{name:'Товары'});expect(within(region).queryByRole('checkbox')).toBeNull();expect(within(region).queryByText('Выручка')).toBeNull();
 const menu=region.querySelector('details')!;fireEvent.click(menu.querySelector('summary')!);expect(await within(menu).findByRole('link',{name:'Открыть на WB'})).toHaveProperty('href','https://www.wildberries.ru/catalog/123/detail.aspx');expect(within(menu).queryByRole('button',{name:'Создать задачу'})).toBeNull();expect(within(menu).queryByRole('link',{name:'Изменить цену'})).toBeNull();
});
it('keeps real task and price actions, closes with Escape and preserves catalog context',async()=>{
 nav.query='period=7&provider=wb&stock=low';mount();const region=await screen.findByRole('region',{name:'Товары'});const menu=region.querySelector('details')!;menu.open=true;
 expect(within(menu).getByRole('button',{name:'Создать задачу'})).toBeTruthy();expect(within(menu).getByRole('link',{name:'Изменить цену'}).getAttribute('href')).toBe('/sales/prices/preview?sku=sku-1');expect(within(menu).getByRole('link',{name:'Открыть товар'}).getAttribute('href')).toBe('/products/sku-1?period=7&provider=wb&stock=low');
 fireEvent.keyDown(menu,{key:'Escape'});expect(menu.open).toBe(false);expect(document.activeElement).toBe(menu.querySelector('summary'));
});
it('closes the action menu when opening a task and performs no write before submission',async()=>{
 mount();const region=await screen.findByRole('region',{name:'Товары'}),menu=region.querySelector('details')!;menu.open=true;
 fireEvent.click(within(menu).getByRole('button',{name:'Создать задачу'}));expect(menu.open).toBe(false);expect(screen.getByRole('dialog',{name:'Задача по товару'})).toBeTruthy();expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});
