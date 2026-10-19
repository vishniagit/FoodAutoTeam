import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Specs} from '../features/products/Specs';
import {Attributes} from '../features/products/Attributes';
import {QualityDocs} from '../features/products/QualityDocs';
import {Samples} from '../features/products/Samples';
import {Clients} from '../features/sales/Clients';
import {api} from '../lib/api';
vi.mock('next/navigation',()=>({usePathname:()=>'/products/specs',useSearchParams:()=>new URLSearchParams('sku=a&catalog=q%3Dfood')}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['catalog.write'],role_names:{head:'Руководитель'}})}));
vi.mock('../features/products/ProductScope',()=>({ProductScope:({sku}:{sku:string})=><p>Контекст товара {sku}</p>}));
vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));

vi.mock('../lib/api',()=>({api:vi.fn()}));
const product=(id:string)=>({sku_id:id,name:id==='a'?'Печенье с мёдом':'Гранола с орехами',code:id==='a'?'COOKIE-17':'GRAN-26',category:'Сладости'});
const spec=(id:string)=>({...product(id),version:3,state:'empty',ingredients:null,allergens:null,energy_kcal:null,protein_g:null,fat_g:null,carbs_g:null,net_weight_g:null,shelf_life_days:null,storage:null,manufacturer_name:null,manufacturer_address:null,source_note:null,facts_confirmed:false,missing:[],missing_names:[],energy_gap:null});
const specs={items:[spec('a'),spec('b')],summary:{empty:2,partial:0,unconfirmed:0,complete:0},allergens:[],can:{write:true}};
const attrs={items:['a','b'].map(id=>({...product(id),sku_version:3,state:'empty',filled:0,stale:[],values:{}})),summary:{empty:2,filled:0,stale:0},keys:[],sources:[]};
const docs={items:['a','b'].map(id=>({...product(id),state:'missing',state_name:'Нет документа',until:null,days_left:null,documents:[]})),summary:{missing:2,expired:0,soon:0,valid:0},kinds:{declaration:'Декларация'},today:'2026-10-18',soon_days:30,can:{write:true}};
function mount(child:React.ReactNode){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{child}</QueryClientProvider>)}
beforeEach(()=>{vi.mocked(api).mockReset()});
it.each([
 ['food',()=> <Specs sku="a"/>,specs,'Поиск товара'],
 ['attributes',()=> <Attributes sku="a"/>,attrs,'Поиск товара'],
 ['documents',()=> <QualityDocs sku="a"/>,docs,'Поиск документа'],
] as const)('%s search spans fields and clearing returns focus in the same product scope',async(_name,view,data,label)=>{
 vi.mocked(api).mockResolvedValue(data);mount(view());const search=await screen.findByRole('searchbox',{name:label});await screen.findByText('Показано: 1 из 1');
 fireEvent.change(search,{target:{value:'  МЕДОМ  cookie-17  '}});expect(screen.getByText('Показано: 1 из 1')).toBeTruthy();expect(screen.getByRole('link',{name:'Печенье с мёдом'})).toBeTruthy();
 fireEvent.change(search,{target:{value:'Нет такого товара'}});expect(screen.getByText('Показано: 0 из 1')).toBeTruthy();expect(screen.queryByRole('link',{name:'Гранола с орехами'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Очистить поиск: '+label}));expect(document.activeElement).toBe(search);expect(screen.getByText('Показано: 1 из 1')).toBeTruthy();
 fireEvent.change(screen.getByRole('combobox',{name:'Состояние'}),{target:{value:_name==='attributes'?'filled':_name==='food'?'complete':'valid'}});expect(screen.getByText('Показано: 0 из 1')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Показать все товары'}));expect(screen.getByText('Показано: 1 из 1')).toBeTruthy();expect(screen.getByText('Контекст товара a')).toBeTruthy();expect(vi.mocked(api).mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
});
it('explains an empty attention queue separately from an empty catalog or failed search',async()=>{
 vi.mocked(api).mockResolvedValue({...specs,items:[{...spec('a'),state:'complete'}],summary:{empty:0,partial:0,unconfirmed:0,complete:1}});mount(<Specs/>);await screen.findByRole('heading',{name:'Дозаполнять нечего'});fireEvent.click(screen.getByRole('button',{name:'Показать все товары'}));expect(screen.getByRole('link',{name:'Печенье с мёдом'})).toBeTruthy();
});
it('offers a catalog entry when no products exist',async()=>{
 vi.mocked(api).mockResolvedValue({...attrs,items:[],summary:{empty:0,filled:0,stale:0}});mount(<Attributes/>);await screen.findByRole('heading',{name:'Товаров пока нет'});expect(screen.getByRole('link',{name:'Открыть каталог'}).getAttribute('href')).toBe('/products');expect(screen.queryByRole('button',{name:'Сбросить фильтры'})).toBeNull();
});
it('distinguishes permission failure from no data and allows a deliberate refresh',async()=>{
 vi.mocked(api).mockRejectedValueOnce(Object.assign(new Error('Нет доступа к данным'),{status:403})).mockResolvedValue(attrs);mount(<Attributes/>);await screen.findByRole('heading',{name:'Недостаточно прав доступа'});expect(screen.queryByRole('heading',{name:'Товаров пока нет'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Повторить'}));await screen.findByText('Показано: 2 из 2');
});
it('sample search spans supplier and product, and reset retains the selected SKU',async()=>{
 const data={items:[{id:'s',sku_id:'a',sku_name:'Печенье с мёдом',sku_code:'COOKIE-17',supplier_name:'Поставщик Сибирь',status:'requested',stage:'Запрошен',action:null,next:'Ждём отправки',quantity:2,due_on:'2026-11-01',criteria:['Вкус'],scores:[],tracking:'TRACK-33',note:'',summary:''}],products:[],suppliers:[],product:null,can:{request:false,decide:false}};
 vi.mocked(api).mockResolvedValue(data);mount(<Samples/>);const search=await screen.findByRole('searchbox',{name:'Поиск образца'});fireEvent.change(search,{target:{value:'сибирь cookie-17'}});expect(screen.getByText('Показано: 1 из 1')).toBeTruthy();fireEvent.change(search,{target:{value:'не найдено'}});fireEvent.click(screen.getByRole('button',{name:'Показать все образцы'}));expect(screen.getByText('Показано: 1 из 1')).toBeTruthy();expect(vi.mocked(api).mock.calls[0][0]).toContain('sku_id=a');
});
it('does not call an unsuccessful customer search an empty customer registry',async()=>{
 const customer={id:'c',version:1,name:'Кофейня Лето',company:'Лето',email:'',phone:'',source:'manual',note:'',active:true,deals:0,open_amount:'0',won_amount:'0'};
 vi.mocked(api).mockResolvedValue({deals:[],customers:[customer,{...customer,id:'other',name:'Другой клиент'}],summary:{open:0,open_amount:'0',late:0,won_amount:'0'},owners:[],today:'2026-10-18',can:{write:false}});mount(<Clients customer="c"/>);const search=await screen.findByRole('searchbox',{name:'Поиск'});expect(screen.getByText('Показано: 1 из 1')).toBeTruthy();fireEvent.change(search,{target:{value:'несуществующий клиент'}});expect(screen.getByRole('heading',{name:'Клиенты не найдены'})).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Сбросить поиск'}));expect(screen.getByText('Показано: 1 из 1')).toBeTruthy();expect(screen.queryByText('Другой клиент')).toBeNull();
});
it('clears a query with Escape without changing the state filter',async()=>{
 vi.mocked(api).mockResolvedValue(attrs);mount(<Attributes/>);const search=await screen.findByRole('searchbox',{name:'Поиск товара'});fireEvent.change(screen.getByRole('combobox',{name:'Состояние'}),{target:{value:'empty'}});fireEvent.change(search,{target:{value:'медом'}});search.focus();fireEvent.keyDown(search,{key:'Escape'});await waitFor(()=>expect(search).toHaveProperty('value',''));expect(screen.getByRole('combobox',{name:'Состояние'})).toHaveProperty('value','empty');expect(document.activeElement).toBe(search);
});
