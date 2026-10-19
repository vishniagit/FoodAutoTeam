import {fireEvent,render,screen,waitFor,within,act} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {EditProduct,BundleEditor} from '../features/products/ProductEditors';
import {Fill} from '../features/products/Fill';
import {api} from '../lib/api';
import type {Product} from '../features/products/types';
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['catalog.read','catalog.write'],role_names:{}})}));

vi.mock('../lib/api',()=>({api:vi.fn()}));
const product={id:'sku',version:3,name:'Продукт команды',code:'SKU-17',brand:'Food',category:'Завтраки',ean:null,is_bundle:false} as Product;
function mount(child:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});const view=render(<QueryClientProvider client={client}>{child}</QueryClientProvider>);return {...view,client,update:(node:React.ReactNode)=>view.rerender(<QueryClientProvider client={client}>{node}</QueryClientProvider>)}}
beforeEach(()=>{vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue({ok:true});vi.spyOn(window,'confirm').mockReturnValue(false)});
it('keeps the product version observed when its editor opened',async()=>{
 const view=mount(<EditProduct product={product}/>);fireEvent.click(screen.getByRole('button',{name:'Редактировать данные'}));fireEvent.change(screen.getByLabelText('Название'),{target:{value:'Моё название товара'}});view.update(<EditProduct product={{...product,version:99,name:'Изменено другим сотрудником'}}/>);fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/v2/products/sku/data','PATCH',expect.objectContaining({version:3,name:'Моё название товара'})));
});
it('keeps a fill draft on its original version when the server refetches newer data',async()=>{
 const item={id:'sku',code:'SKU-17',name:'Продукт команды',version:3,ean:'',category:'Завтраки',brand:'',missing:['brand'],suggest:{brand:{value:'Food',why:'Карточка поставщика'}}};vi.mocked(api).mockImplementation(async(path)=>path==='/v2/products/fill'?{items:[item],categories:[],brands:[]}:{ok:true});const view=mount(<Fill/>);const input=await screen.findByLabelText(/^Бренд/);fireEvent.change(input,{target:{value:'Мой бренд'}});await act(async()=>view.client.setQueryData(['products-fill'],{items:[{...item,version:99}],categories:[],brands:[]}));const row=screen.getByRole('link',{name:'Продукт команды'}).closest('li')!;fireEvent.click(within(row).getByRole('button',{name:'Сохранить'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/v2/products/sku/fill','PATCH',expect.objectContaining({version:3,brand:'Мой бренд'}),expect.objectContaining({signal:expect.any(AbortSignal)})));
});

it('keeps a bundle draft and its original version when product data refreshes',async()=>{
 const view=mount(<BundleEditor product={{...product,is_bundle:true}} components={[{component_id:'part',name:'Компонент',quantity:2}]}/>);fireEvent.click(screen.getByRole('button',{name:'Изменить состав'}));const dialog=screen.getByRole('dialog');fireEvent.change(within(dialog).getByLabelText('Количество: Компонент'),{target:{value:'3'}});view.update(<BundleEditor product={{...product,version:99,is_bundle:true}} components={[{component_id:'part',name:'Компонент',quantity:8}]}/>);expect(within(dialog).getByLabelText('Количество: Компонент')).toHaveProperty('value','3');fireEvent.click(within(dialog).getByRole('button',{name:'Сохранить состав'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/v2/products/sku/bundle','PUT',{version:3,components:[{component_id:'part',quantity:3}]}));
});
it('stops a bulk fill after its workspace unmounts, without sending the next product',async()=>{
 const item={id:'sku',code:'SKU-17',name:'Первый товар',version:3,ean:'',category:'Завтраки',brand:'',missing:['brand'],suggest:{brand:{value:'Food',why:'Карточка поставщика'}}};let finish!:(data:unknown)=>void;
 vi.mocked(api).mockImplementation(async(path,method)=>method==='PATCH'?new Promise(resolve=>{finish=resolve}):{items:[item,{...item,id:'second',name:'Второй товар'}],categories:[],brands:[]});const view=mount(<Fill/>);fireEvent.click(await screen.findByRole('button',{name:'Сохранить заполненное · 2'}));await waitFor(()=>expect(finish).toBeTypeOf('function'));view.unmount();await act(async()=>finish({ok:true}));expect(vi.mocked(api).mock.calls.filter(([,method])=>method==='PATCH')).toHaveLength(1);
});
it('a partial bulk result preserves the failed draft and its original version',async()=>{
 const item={id:'first',code:'A',name:'Первый товар',version:3,ean:'',category:'Завтраки',brand:'',missing:['brand'],suggest:{brand:{value:'Food',why:'Источник'}}},second={...item,id:'second',code:'B',name:'Второй товар'};let items=[item,second];
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PATCH'){if(path.includes('/first/')){items=[{...second,version:99}];return {ok:true}}throw Object.assign(new Error('Другая версия товара'),{status:409})}return {items,categories:[],brands:[]}});mount(<Fill/>);await screen.findByRole('link',{name:'Второй товар'});const row=screen.getByRole('link',{name:'Второй товар'}).closest('li')!;fireEvent.change(within(row).getByLabelText('Бренд'),{target:{value:'Мой бренд'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить заполненное · 2'}));await screen.findByText('Сохранено: 1 из 2. Ошибки показаны у товаров; их правки сохранены.');expect(within(row).getByLabelText('Бренд')).toHaveProperty('value','Мой бренд');expect(within(row).getByText('Другая версия товара')).toBeTruthy();expect(vi.mocked(api).mock.calls.filter(([,method])=>method==='PATCH').at(-1)?.[2]).toEqual({version:3,brand:'Мой бренд'});
});
it('a dismissed product close retains the draft after a background product update',()=>{
 const view=mount(<EditProduct product={product}/>);fireEvent.click(screen.getByRole('button',{name:'Редактировать данные'}));fireEvent.change(screen.getByLabelText('Название'),{target:{value:'Черновик названия'}});view.update(<EditProduct product={{...product,version:99}}/>);fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(window.confirm).toHaveBeenCalled();expect(screen.getByLabelText('Название')).toHaveProperty('value','Черновик названия');
});

it('retains an open draft when the product becomes archived, while blocking further saves',()=>{
 const view=mount(<EditProduct product={product}/>);fireEvent.click(screen.getByRole('button',{name:'Редактировать данные'}));fireEvent.change(screen.getByLabelText('Название'),{target:{value:'Мой черновик'}});view.update(<EditProduct product={{...product,version:99,status:'archived'}}/>);expect(screen.getByLabelText('Название')).toHaveProperty('value','Мой черновик');expect(screen.getByRole('button',{name:'Сохранить'})).toHaveProperty('disabled',true);expect(screen.getByText(/Товар переведён в архив/)).toBeTruthy();
});
