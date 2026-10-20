import {useState} from 'react';
import {fireEvent,render,screen,waitFor,within,act} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {CatalogField,type CatalogValue} from '../ui/CatalogField';
import {Recurring} from '../features/tasks/Recurring';
import {Unmatched} from '../features/products/Unmatched';
import {BundleEditor} from '../features/products/ProductEditors';
import {api} from '../lib/api';
const access=vi.hoisted(()=>({permissions:['catalog.read','catalog.write','tasks.read','tasks.write']}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'u',tenant_id:'t',roles:['head'],role_names:{},permissions:access.permissions})}));

vi.mock('../lib/api',()=>({api:vi.fn()}));
const first={id:'first',code:'A-01',name:'Одинаковое название',status:'active' as const};
const distant={id:'sku-1001',code:'B-1001',name:'Одинаковое название',status:'active' as const};
const page=(items:CatalogValue[],next:string|null=null)=>({items,has_more:!!next,next_cursor:next});
const client=()=>new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0},mutations:{retry:false}}});
function mount(node:React.ReactNode){const c=client();return {...render(<QueryClientProvider client={c}>{node}</QueryClientProvider>),client:c}}
function Controlled({initial=null}:{initial?:CatalogValue|null}){const [value,setValue]=useState(initial);return <CatalogField label="Товар" value={value} onChange={setValue}/>}
function base(path:string){if(path.startsWith('/catalog-options/'))return {...distant,id:path.split('/').at(-1)};return path.includes('cursor=next')?page([distant]):page([first],'next')}
beforeEach(()=>{access.permissions=['catalog.read','catalog.write','tasks.read','tasks.write'];vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path)=>base(path));vi.spyOn(window,'confirm').mockReturnValue(false)});
it('does not load a whole catalog or choose an item on open, and retains an offpage selection through search',async()=>{
 mount(<Controlled/>);expect(api).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));await screen.findByRole('button',{name:'Выбрать A-01 · Одинаковое название'});expect(screen.getByText('Товар не выбран')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Далее'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать B-1001 · Одинаковое название'}));await screen.findByText('B-1001');
 fireEvent.click(screen.getByRole('button',{name:'Изменить товар'}));fireEvent.change(screen.getByRole('textbox',{name:'Товар: поиск товара'}),{target:{value:'Другой'}});fireEvent.click(screen.getByRole('button',{name:'Найти'}));await screen.findByRole('button',{name:'Выбрать A-01 · Одинаковое название'});expect(screen.getByText('B-1001')).toBeTruthy();expect(vi.mocked(api).mock.calls.some(([p])=>p==='/catalog-options/sku-1001')).toBe(true);expect(vi.mocked(api).mock.calls.filter(([p])=>p.startsWith('/catalog-page')).every(([p])=>new URLSearchParams(p.split('?')[1]).get('limit')==='10')).toBe(true);expect(vi.mocked(api).mock.calls.every(([,m])=>!m||m==='GET')).toBe(true);
});
it('keeps same-name items distinct and prevents archived, duplicate and self selection',async()=>{
 vi.mocked(api).mockResolvedValue(page([first,distant,{...distant,id:'archived',code:'OLD',status:'archived'}]));mount(<CatalogField label="Товар" value={null} onChange={vi.fn()} exclude={['first']}/>);fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));expect(await screen.findByRole('button',{name:'Выбрать A-01 · Одинаковое название'})).toHaveProperty('disabled',true);expect(screen.getByRole('button',{name:'Выбрать OLD · Одинаковое название'})).toHaveProperty('disabled',true);expect(screen.getByRole('button',{name:'Выбрать B-1001 · Одинаковое название'})).toHaveProperty('disabled',false);
});
it('ignores a late page when a different search has completed',async()=>{
 let finish!:(value:unknown)=>void;vi.mocked(api).mockImplementation(async(path)=>path.includes('q=old')?new Promise(resolve=>{finish=resolve}):page([{...distant,name:path.includes('q=new')?'Новая выдача':'Исходный товар'}]));mount(<Controlled/>);fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));const field=screen.getByRole('textbox',{name:'Товар: поиск товара'});await screen.findByRole('button',{name:'Выбрать B-1001 · Исходный товар'});fireEvent.change(field,{target:{value:'old'}});fireEvent.click(screen.getByRole('button',{name:'Найти'}));await waitFor(()=>expect(finish).toBeTypeOf('function'));fireEvent.change(field,{target:{value:'new'}});fireEvent.click(screen.getByRole('button',{name:'Найти'}));await screen.findByRole('button',{name:'Выбрать B-1001 · Новая выдача'});await act(async()=>finish(page([{...first,name:'Старый ответ'}])));expect(screen.queryByText('Старый ответ')).toBeNull();
});
it('validates an existing offpage id and shows a recoverable access error instead of dropping its value',async()=>{
 const valid=vi.fn();vi.mocked(api).mockRejectedValueOnce(Object.assign(new Error('Нет доступа к выбранному товару'),{status:403})).mockResolvedValue(distant);mount(<CatalogField label="Товар" value={distant} onChange={vi.fn()} onValidityChange={valid}/>);await screen.findByText('Нет доступа к выбранному товару');expect(screen.getByText('B-1001')).toBeTruthy();expect(valid).toHaveBeenLastCalledWith(false);fireEvent.click(screen.getByRole('button',{name:'Повторить'}));await waitFor(()=>expect(valid).toHaveBeenLastCalledWith(true));
});
it('search Enter stays inside the picker, without submitting its enclosing form',async()=>{
 const submit=vi.fn(e=>e.preventDefault());mount(<form onSubmit={submit}><Controlled/></form>);fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));const field=screen.getByRole('textbox',{name:'Товар: поиск товара'});fireEvent.change(field,{target:{value:'Артикул'}});fireEvent.keyDown(field,{key:'Enter'});await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([p])=>p.includes('q='))).toBe(true));expect(submit).not.toHaveBeenCalled();expect(document.querySelectorAll('form')).toHaveLength(1);
});
it('does not expose a picker or fetch after read permission is removed',async()=>{
 access.permissions=[];mount(<Controlled initial={distant}/>);expect(screen.getByText(/Нет права на чтение каталога/)).toBeTruthy();expect(screen.queryByRole('button',{name:'Изменить товар'})).toBeNull();expect(api).not.toHaveBeenCalled();
});
it('auto-opens a bounded search and calls onSelect only after an explicit choice',async()=>{
 const selected=vi.fn(),changed=vi.fn(),row={...first,version:7};vi.mocked(api).mockResolvedValue(page([row]));
 mount(<CatalogField label="Товар" value={null} onChange={changed} onSelect={selected} autoOpen/>);
 const button=await screen.findByRole('button',{name:'Выбрать A-01 · Одинаковое название'});
 expect(selected).not.toHaveBeenCalled();expect(changed).not.toHaveBeenCalled();
 expect(vi.mocked(api).mock.calls.every(([path,method])=>path.includes('limit=10')&&method==='GET')).toBe(true);
 fireEvent.click(button);expect(selected).toHaveBeenCalledExactlyOnceWith(row);expect(changed).toHaveBeenCalledExactlyOnceWith(row);
 expect(screen.queryByRole('button',{name:'Выбрать A-01 · Одинаковое название'})).toBeNull();
});
it('does not auto-select an initial value or call onSelect when clearing it',async()=>{
 const selected=vi.fn(),changed=vi.fn();mount(<CatalogField label="Товар" value={distant} onChange={changed} onSelect={selected}/>);
 await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalled());expect(selected).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'Снять выбор'}));expect(changed).toHaveBeenCalledWith(null);expect(selected).not.toHaveBeenCalled();
});
it('keeps autoOpen inactive for a disabled field',()=>{
 mount(<CatalogField label="Товар" value={null} onChange={vi.fn()} autoOpen disabled/>);
 expect(api).not.toHaveBeenCalled();expect(screen.queryByRole('textbox')).toBeNull();
});
const schedule={id:'repeat',title:'Проверить отдалённый товар',role:'head',role_name:'Руководитель',priority:'normal',every:'week',weekday:0,monthday:null,due_days:0,active:true,next_on:'2026-10-20',described:'Каждую неделю',version:4,steps:[],product:{id:distant.id,name:distant.name},open_task:null};
it('a recurring task preserves an existing SKU outside the first catalog page',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path==='/v2/tasks/schedules'?{items:[schedule],can_write:true}:method==='PUT'?{id:'repeat',version:5}:base(path));mount(<Recurring/>);fireEvent.click(await screen.findByRole('button',{name:'Изменить'}));const dialog=screen.getByRole('dialog');await within(dialog).findByText('B-1001');fireEvent.change(within(dialog).getByLabelText('Что сделать'),{target:{value:'Проверить все документы товара'}});fireEvent.click(within(dialog).getByRole('button',{name:'Сохранить'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/v2/tasks/schedules/repeat','PUT',expect.objectContaining({sku_id:'sku-1001',version:4})));expect(vi.mocked(api).mock.calls.some(([p])=>p.includes('limit=1000'))).toBe(false);
});
it('marketplace suggestions require explicit choice and retain the original offer version after a conflict',async()=>{
 const offer={id:'offer',provider:'wb',name:'Предложение',article:'WB-01',external_sku:'88',version:7,suggestions:[first]};vi.mocked(api).mockImplementation(async(path,method)=>path.startsWith('/v2/products/unmatched?')?{items:[offer],has_more:false}:method==='PATCH'?Promise.reject(Object.assign(new Error('Связь изменилась'),{status:409})):base(path));const mounted=mount(<Unmatched/>);fireEvent.click(await screen.findByRole('button',{name:'Сопоставить'}));const dialog=screen.getByRole('dialog');expect(within(dialog).getByRole('button',{name:'Подтвердить связь'})).toHaveProperty('disabled',true);expect(within(dialog).getByText('Товар не выбран')).toBeTruthy();fireEvent.click(within(dialog).getByRole('button',{name:'Выбрать товар'}));fireEvent.click(await within(dialog).findByRole('button',{name:'Выбрать A-01 · Одинаковое название'}));await waitFor(()=>expect(within(dialog).getByRole('button',{name:'Подтвердить связь'})).toHaveProperty('disabled',false));mounted.client.setQueryData(['unmatched',0],{items:[{...offer,version:99}],has_more:false});fireEvent.change(within(dialog).getByLabelText('Единиц товара в предложении'),{target:{value:'3'}});fireEvent.click(within(dialog).getByRole('button',{name:'Подтвердить связь'}));await within(dialog).findByText('Связь изменилась');expect(api).toHaveBeenCalledWith('/v2/products/unmatched/offer','PATCH',{sku_id:'first',version:7,unit_factor:3,packaging:'single'});expect(within(dialog).getByLabelText('Единиц товара в предложении')).toHaveProperty('value','3');
});
it('a bundle can add an offpage product while preventing self and duplicate components',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>method==='PUT'?{ok:true}:base(path));const product={id:'bundle',version:3} as Parameters<typeof BundleEditor>[0]['product'];mount(<BundleEditor product={product} components={[{component_id:'first',name:'Компонент',quantity:2}]}/>);fireEvent.click(screen.getByRole('button',{name:'Изменить состав'}));fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));expect(await screen.findByRole('button',{name:'Выбрать A-01 · Одинаковое название'})).toHaveProperty('disabled',true);fireEvent.click(screen.getByRole('button',{name:'Далее'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать B-1001 · Одинаковое название'}));await waitFor(()=>expect(screen.getByRole('button',{name:'Добавить'})).toHaveProperty('disabled',false));fireEvent.click(screen.getByRole('button',{name:'Добавить'}));fireEvent.click(screen.getByRole('button',{name:'Сохранить состав'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/v2/products/bundle/bundle','PUT',{version:3,components:[{component_id:'first',quantity:2},{component_id:'sku-1001',quantity:1}]}));
});
