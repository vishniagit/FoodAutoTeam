import {beforeEach,describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Attributes} from '../features/products/Attributes';
import {Specs} from '../features/products/Specs';
import {QualityDocs} from '../features/products/QualityDocs';
import {Readiness} from '../features/products/Readiness';
import {ContentWorkspace} from '../features/products/ContentWorkspace';
import {MarketplaceContentAudit} from '../features/products/ContentAudit';
import {LotCosts} from '../features/finance/LotCosts';
import {catalogHref,productHref,scopedHref,selectedProduct} from '../lib/productContext';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({query:'sku=a'}));
const user=vi.hoisted(()=>({roles:['head'],permissions:['catalog.read','catalog.write','content.read','content.write','compliance.read','compliance.write','design.read','finance.read'],role_names:{head:'Руководитель'},demo:false}));
vi.mock('next/navigation',()=>({usePathname:()=>'/products/specs',useSearchParams:()=>new URLSearchParams(nav.query)}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>user}));

vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const product=(id:string)=>({id,sku_id:id,name:id==='a'?'Мармелад А':'Печенье Б',code:id==='a'?'A-1':'B-2'});
const spec=(id:string,state='empty')=>({...product(id),state,category:'Сладости',version:1,ingredients:null,allergens:null,energy_kcal:null,protein_g:null,fat_g:null,carbs_g:null,net_weight_g:null,shelf_life_days:null,storage:null,manufacturer_name:null,manufacturer_address:null,source_note:null,facts_confirmed:false,missing:[],missing_names:[],energy_gap:null});
function show(ui:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0},mutations:{retry:false}}});const tree=(child:React.ReactNode)=><QueryClientProvider client={client}>{child}</QueryClientProvider>;const view=render(tree(ui));return {...view,replace:(child:React.ReactNode)=>view.rerender(tree(child))};}
beforeEach(()=>{nav.query='sku=a';vi.mocked(api).mockReset()});
describe('product identity and catalog return state',()=>{
 it('keeps catalog filters across a product workflow without inheriting another SKU',()=>{
  const params=new URLSearchParams('q=мармелад&offset=25&view=table&period=7&sku=other');
  expect(productHref('a',params,'sales')).toBe('/products/a/sales?q=%D0%BC%D0%B0%D1%80%D0%BC%D0%B5%D0%BB%D0%B0%D0%B4&offset=25&view=table&period=7');
  const href=scopedHref('/products/cards','a',params),next=new URLSearchParams(href.split('?')[1]);expect(next.get('designSku')).toBe('a');expect(next.has('sku')).toBe(false);expect(selectedProduct(next)).toBe('a');expect(catalogHref(next)).toBe('/products?q=%D0%BC%D0%B0%D1%80%D0%BC%D0%B5%D0%BB%D0%B0%D0%B4&offset=25&view=table&period=7');
  expect(scopedHref('/products/new','a')).toBe('/products/new');
 });
 it('calculates attribute counts for the chosen product only',async()=>{
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?product(path.slice(-1)) as never:{items:[{...product('a'),state:'empty',filled:0,stale:[],values:{},sku_version:1,category:'Еда'},{...product('b'),state:'filled',filled:1,stale:[],values:{},sku_version:1,category:'Еда'}],summary:{empty:87,filled:14,stale:9},keys:[],sources:[]} as never);
  show(<Attributes sku="a"/>);await screen.findByText('Нет данных · 1');expect(screen.getByRole('option',{name:'Все · 1'})).toBeTruthy();expect(screen.queryByText('Печенье Б')).toBeNull();expect([...document.querySelectorAll('[data-ui=metrics] strong')].map(x=>x.textContent)).toEqual(['0','0','1']);
 });
 it('closes the old product editor when the selected SKU changes',async()=>{
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?product(path.slice(-1)) as never:{items:[spec('a'),spec('b','complete')],summary:{empty:99,partial:0,unconfirmed:0,complete:99},allergens:[],can:{write:true}} as never);
  const view=show(<Specs sku="a"/>);fireEvent.click(await screen.findByRole('button',{name:'Заполнить'}));await screen.findByRole('dialog',{name:'Пищевая информация · Мармелад А'});
  view.replace(<Specs sku="b"/>);await screen.findByRole('button',{name:'Изменить'});expect(screen.queryByRole('dialog')).toBeNull();expect(screen.queryByRole('link',{name:'Мармелад А'})).toBeNull();expect([...document.querySelectorAll('[data-ui=metrics] strong')].map(x=>x.textContent)).toEqual(['0','0','0','1']);
 });
 it('scopes document counters and does not expose global reminder settings in a product',async()=>{
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?product(path.slice(-1)) as never:{items:[{...product('a'),state:'missing',state_name:'Нет документа',until:null,days_left:null,documents:[]},{...product('b'),state:'valid',state_name:'Действует',until:null,days_left:null,documents:[]}],summary:{missing:50,valid:12,expired:2,soon:8,future:1},kinds:{declaration:'Декларация'},soon_days:30,today:'2026-10-17',can:{write:true}} as never);
  show(<QualityDocs sku="a"/>);await screen.findByRole('option',{name:'Все · 1'});expect([...document.querySelectorAll('[data-ui=metrics] strong')].map(x=>x.textContent)).toEqual(['1','0','0','0']);expect(screen.queryByText('Печенье Б')).toBeNull();expect(vi.mocked(api).mock.calls.some(([path])=>path==='/quality-expiry/policy')).toBe(false);
 });
 it('limits readiness checks and totals to the selected SKU',async()=>{
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?product(path.slice(-1)) as never:{items:[{...product('a'),checks:[{key:'specs',ok:false,note:'Нет данных',href:'/products/specs?sku=a'}],done:0,total:1},{...product('b'),checks:[{key:'specs',ok:true,note:'Готово',href:'/products/specs?sku=b'}],done:1,total:1}],checks:[{key:'specs',label:'Пищевая информация',missing:45}],ready:12} as never);
  show(<Readiness/>);await screen.findByRole('button',{name:'Все · 1'});expect(screen.getByRole('button',{name:'Не готовы · 1'})).toBeTruthy();expect(screen.queryByText('Печенье Б')).toBeNull();
 });
 it('creates content for the explicit product and chosen channel without opening a catalog chooser',async()=>{
  vi.mocked(api).mockImplementation(async(path,method)=>{if(path.startsWith('/catalog-options/'))return product('a') as never;if(path==='/content-cards'&&method==='POST')return {id:'new',version:1} as never;if(path==='/content-cards')return [] as never;if(path.includes('attachments'))return {attachments:[]} as never;return {items:[],issues:[]} as never});
  show(<ContentWorkspace/>);const button=await screen.findByRole('button',{name:'Создать карточку'});await waitFor(()=>expect(button).toHaveProperty('disabled',false));fireEvent.click(screen.getByRole('button',{name:'Площадка новой карточки'}));fireEvent.click(screen.getByRole('menuitem',{name:'Ozon'}));fireEvent.click(button);expect(vi.mocked(api).mock.calls.some(([,method])=>method==='POST')).toBe(false);await screen.findByRole('dialog',{name:'Материалы товара'});fireEvent.change(screen.getByLabelText('Описание'),{target:{value:'Подготовленные материалы выбранного товара'}});fireEvent.click(screen.getByRole('button',{name:'Создать черновик'}));
  await waitFor(()=>expect(api).toHaveBeenCalledWith('/content-cards','POST',expect.objectContaining({sku_id:'a',channel:'Ozon'})));await screen.findByRole('dialog',{name:'Материалы товара'});
 });
 it('keeps the marketplace audit on the same product and calculates its own rating',async()=>{
  const card=(id:string,rating:number)=>({ref:id,sku_id:id,provider:'ozon',external_id:id,task_ref:id,name:product(id).name,code:product(id).code,subject:'',photo_url:null,photos:5,description:1000,video:false,units_week:0,issues:[],errors:0,warnings:0,url:'https://example.com/'+id,facts:[],content_rating:{rating,groups:[]}});
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?product('a') as never:{loaded_at:null,items:[card('a',90),card('b',20)],cards:99,clean:99,summary:{},providers:{wb:{cards:0,clean:0,loaded_at:null},ozon:{cards:99,clean:99,loaded_at:null,content_rating:55,low_rating:45}},issues:[],limitation:'Проверка'} as never);
  show(<MarketplaceContentAudit sku="a"/>);await screen.findByRole('heading',{name:'Карточки площадок · 1'});expect(screen.queryByText('Печенье Б')).toBeNull();expect(screen.getByRole('button',{name:'Все площадки · 1'})).toBeTruthy();expect(screen.queryByText('55')).toBeNull();expect(screen.getAllByText('90').length).toBeGreaterThan(0);
 });
 it('limits lot cost options to the product and keeps general invoices out of its workspace',async()=>{
  nav.query='sku=a&lot=receipt-a';
  const basis=(id:string)=>({receipt_id:'receipt-'+id,receipt_version:1,lot:'Партия '+id,order_id:'order-'+id,order_version:1,sku_id:id,sku_code:product(id).code,sku_name:product(id).name,supplier_name:'Поставщик',received:10,defective:0,unit_purchase_cost:'10',existing_cost_id:null});
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?product('a') as never:path==='/lot-costs/options'?[basis('a'),basis('b')] as never:[] as never);
  show(<LotCosts/>);await screen.findByRole('option',{name:'Все · 1'});expect(screen.queryByText('Печенье Б')).toBeNull();expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith('/lot-allocations'))).toBe(false);
 });
 it('identifies the seller account on both audit layouts for matching card numbers',async()=>{
  const cards=['Первый кабинет','Второй кабинет'].map((account,index)=>({ref:'wb:account-'+index+':123',sku_id:'a',provider:'wb',account_id:'account-'+index,account,external_id:'123',task_ref:'a:wb:account-'+index+':123',name:product('a').name,code:product('a').code,subject:'',photo_url:null,photos:5,description:1000,video:false,units_week:0,issues:[],errors:0,warnings:0,url:'https://example.test/123',facts:[],declaration:null}));
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/catalog-options/')?product('a') as never:{loaded_at:null,items:cards,cards:2,clean:2,summary:{},providers:{wb:{cards:2,clean:2,loaded_at:null},ozon:{cards:0,clean:0,loaded_at:null,content_rating:null,low_rating:0}},issues:[],limitation:'Проверка'} as never);
  show(<MarketplaceContentAudit sku="a"/>);await screen.findByText('Первый кабинет · WB 123');expect(screen.getByText('Второй кабинет · WB 123')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Таблица'}));await screen.findByText('A-1 · Первый кабинет · WB 123');expect(screen.getByText('A-1 · Второй кабинет · WB 123')).toBeTruthy();
 });
});
