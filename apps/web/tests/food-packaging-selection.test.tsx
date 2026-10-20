import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {FoodSpecsWorkspace} from '../components/FoodSpecsWorkspace';
import {PackagingWorkspace} from '../components/PackagingWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/PagedCatalogPicker',()=>({PagedCatalogPicker:({onChange,disabled}:{onChange:(item:typeof chosen)=>void;disabled?:boolean})=><button disabled={disabled} type="button" onClick={()=>onChange(chosen)}>Выбрать SKU 1001</button>}));
vi.mock('../components/CatalogProductPicker',()=>({CatalogProductPicker:({onChange,disabled}:{onChange:(item:typeof chosen)=>void;disabled?:boolean})=><button disabled={disabled} type="button" onClick={()=>onChange(chosen)}>Выбрать SKU 1001</button>}));
const request=vi.mocked(api),notify=vi.fn();
const user:User={roles:['head'],permissions:['catalog.read','catalog.write','design.read','design.write'],role_names:{},demo:false};
const chosen={id:'sku-1001',code:'SKU1001',name:'Explicit off-page product',version:7,status:'active'};
const spec={version:4,sku_id:chosen.id,sku_status:'active',facts_confirmed:false,allergens:[],missing_fields:[],technical_complete:false,ingredients:'Current ingredients',storage:null,manufacturer_name:null,manufacturer_address:null,source_note:null,energy_kcal:null,protein_g:null,fat_g:null,carbs_g:null,net_weight_g:null,shelf_life_days:null};
const label={id:'label',sku_id:chosen.id,title:'Synthetic label',width_mm:120,height_mm:200,version:3,status:'draft',effective_status:'stale',current:false,source_snapshot:{sku:{version:6,name:'Frozen product'},food:{version:3,technical_complete:false,missing_fields:[]}},history:[]};
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{request.mockReset();notify.mockReset();request.mockImplementation(async(path,method)=>path.startsWith('/catalog-options/')?chosen:path.startsWith('/food-specs/')?spec:method==='POST'||method==='PUT'?label:[]);});
async function choose(){fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU 1001'}));}
describe('Explicit food and packaging selected-source sessions',()=>{
 it('food never takes first provided SKU and preserves spec version CAS for chosen product',async()=>{
  render(<FoodSpecsWorkspace user={user} skus={[]} notify={notify}/>);expect(screen.getByText('Выберите товар для просмотра спецификации.')).toBeTruthy();expect(request).not.toHaveBeenCalled();await choose();await screen.findByDisplayValue('Current ingredients');fireEvent.change(screen.getByLabelText('Состав'),{target:{value:'Updated facts'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить спецификацию'}));await screen.findByDisplayValue('Current ingredients');expect(request.mock.calls.find(call=>call[1]==='PUT')).toMatchObject(['/food-specs/sku-1001','PUT',{version:4,ingredients:'Updated facts'}]);expect(request.mock.calls.some(call=>call[0]==='/catalog')).toBe(false);
 });
 it('food CAS failure keeps draft and does not auto-resubmit or notify',async()=>{
  request.mockImplementation(async(path,method)=>{if(method==='PUT')throw new Error('Спецификация изменилась. Обновите данные');return spec;});render(<FoodSpecsWorkspace user={user} notify={notify}/>);await choose();await screen.findByDisplayValue('Current ingredients');fireEvent.change(screen.getByLabelText('Состав'),{target:{value:'Unsent draft'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить спецификацию'}));await screen.findByRole('alert');expect(screen.getByDisplayValue('Unsent draft')).toBeTruthy();expect(request.mock.calls.filter(call=>call[1]==='PUT')).toHaveLength(1);expect(notify).not.toHaveBeenCalled();
 });
 it('same-valued new user clears food selection and ignores late GET/PUT results',async()=>{
  const late=deferred<typeof spec>();request.mockImplementation(path=>path.startsWith('/food-specs/')?late.promise:Promise.resolve([]));const view=render(<FoodSpecsWorkspace user={user} notify={notify}/>);await choose();view.rerender(<FoodSpecsWorkspace user={{...user}} notify={notify}/>);await act(async()=>late.resolve({...spec,ingredients:'Private old food'}));expect(screen.queryByDisplayValue('Private old food')).toBeNull();expect(screen.getByText('Выберите товар для просмотра спецификации.')).toBeTruthy();expect(notify).not.toHaveBeenCalled();
 });
 it('late food save cannot notify equivalent new account session',async()=>{
  const late=deferred<typeof spec>();request.mockImplementation((_path,method)=>method==='PUT'?late.promise:Promise.resolve(spec));const view=render(<FoodSpecsWorkspace user={user} notify={notify}/>);await choose();await screen.findByDisplayValue('Current ingredients');fireEvent.click(screen.getByRole('button',{name:'Сохранить спецификацию'}));view.rerender(<FoodSpecsWorkspace user={{...user}} notify={notify}/>);await act(async()=>late.resolve({...spec,ingredients:'Private save'}));expect(notify).not.toHaveBeenCalled();expect(screen.queryByDisplayValue('Private save')).toBeNull();
 });
 it('packaging explicit selection gets fresh minimal SKU and food versions, never full catalog',async()=>{
  render(<PackagingWorkspace user={user} notify={notify}/>);expect((screen.getByRole('button',{name:'Создать черновик'}) as HTMLButtonElement).disabled).toBe(true);await choose();fireEvent.click(screen.getByRole('button',{name:'Создать черновик'}));await waitFor(()=>expect(notify).toHaveBeenCalledWith('Черновик этикетки создан'));expect(request.mock.calls.find(call=>call[1]==='POST')).toEqual(['/packaging','POST',{sku_id:chosen.id,title:'Этикетка товара',width_mm:120,height_mm:200,sku_version:7,food_version:4}]);expect(request.mock.calls.some(call=>call[0]==='/catalog')).toBe(false);expect(notify).toHaveBeenCalledWith('Черновик этикетки создан');
 });
 it('source changed rejection preserves selection and does not automatically POST again',async()=>{
  request.mockImplementation(async(path,method)=>{if(method==='POST')throw new Error('Товар или спецификация изменились. Обновите источники.');return path.startsWith('/catalog-options/')?chosen:path.startsWith('/food-specs/')?spec:[];});render(<PackagingWorkspace user={user} notify={notify}/>);await choose();fireEvent.click(screen.getByRole('button',{name:'Создать черновик'}));await screen.findByRole('alert');expect(request.mock.calls.filter(call=>call[1]==='POST')).toHaveLength(1);expect(notify).not.toHaveBeenCalled();expect((screen.getByRole('button',{name:'Создать черновик'}) as HTMLButtonElement).disabled).toBe(false);
 });
 it('same-valued user change during exact SKU lookup prevents old food lookup and mutation',async()=>{
  const late=deferred<typeof chosen>();request.mockImplementation(path=>path.startsWith('/catalog-options/')?late.promise:Promise.resolve([]));const view=render(<PackagingWorkspace user={user} notify={notify}/>);await choose();fireEvent.click(screen.getByRole('button',{name:'Создать черновик'}));view.rerender(<PackagingWorkspace user={{...user}} notify={notify}/>);await act(async()=>late.resolve(chosen));expect(request.mock.calls.some(call=>call[0].startsWith('/food-specs/')||call[1]==='POST')).toBe(false);expect(notify).not.toHaveBeenCalled();expect((screen.getByRole('button',{name:'Создать черновик'}) as HTMLButtonElement).disabled).toBe(true);
 });
 it('late packaging PUT and list responses never restore data or notify another session',async()=>{
  const late=deferred<typeof label>();request.mockImplementation((path,method)=>method==='PUT'?late.promise:Promise.resolve(path==='/packaging'?[label]:path.startsWith('/catalog-options/')?chosen:spec));const view=render(<PackagingWorkspace user={user} notify={notify}/>);await screen.findByText('Synthetic label');fireEvent.click(screen.getByRole('button',{name:'Пересобрать текущую версию'}));await waitFor(()=>expect(request.mock.calls.find(call=>call[1]==='PUT')?.[2]).toMatchObject({version:3,sku_version:7,food_version:4}));view.rerender(<PackagingWorkspace user={{...user,permissions:[]}} notify={notify}/>);await act(async()=>late.resolve(label));expect(screen.getByText('Нет доступа к макетам упаковки.')).toBeTruthy();expect(screen.queryByText('Synthetic label')).toBeNull();expect(notify).not.toHaveBeenCalled();
 });
 it('archived SKU source prevents creation and read-only roles never mutate',async()=>{
  request.mockImplementation(async(path)=>path.startsWith('/catalog-options/')?{...chosen,status:'archived'}:[]);render(<PackagingWorkspace user={user} notify={notify}/>);await choose();fireEvent.click(screen.getByRole('button',{name:'Создать черновик'}));await screen.findByText('Архивный товар нельзя использовать для нового макета');expect(request.mock.calls.some(call=>call[1]==='POST')).toBe(false);expect(request.mock.calls.some(call=>call[0].startsWith('/food-specs/'))).toBe(false);
 });
});
