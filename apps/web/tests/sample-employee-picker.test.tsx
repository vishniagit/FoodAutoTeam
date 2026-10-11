import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {SamplesWorkspace} from '../components/SamplesWorkspace';
import {api} from '../lib/api';
import type {User,SKU} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/AttachmentsWorkspace',()=>({AttachmentsWorkspace:()=>null}));
const mocked=vi.mocked(api),user:User={roles:['head'],permissions:['samples.read','samples.write','team.read','team.write','catalog.read','suppliers.read'],role_names:{},demo:false};
const sku:SKU={id:'sku',code:'SKU-1',name:'Тестовый товар',category:'test',brand:'test',ean:null,stock:1,price:'1',channels:[],status:'active',version:3};
const person={id:'old-person',name:'Закупщик вне страницы',roles:['buyer'],active:true,version:8,is_self:false,selectable:true};
const sample={id:'sample',supplier_name:'Тестовый поставщик',sku_name:sku.name,sku_code:sku.code,assignee_id:'old-person',assignee_name:person.name,quantity:1,due_on:'2030-01-01',criteria:['Проверить упаковку'],note:'',tracking:'',status:'requested',version:6,can_work:true,can_decide:false,decision_reason:'',evaluation:{},history:[]};
function deferred(){let resolve!:(value:unknown)=>void;const promise=new Promise<unknown>(done=>{resolve=done;});return {promise,resolve};}
function source(path:string){return path.startsWith('/samples-page?')?{items:[sample],has_more:false,next_cursor:null}:path==='/sample-details/sample'?sample:path==='/suppliers'?[{id:'supplier',name:'Тестовый поставщик',status:'active'}]:path.startsWith('/catalog-page?')?{items:[sku],has_more:false,next_cursor:null}:path.startsWith('/catalog-options/')?sku:path.startsWith('/supplier-options?')?{items:[{id:'supplier',name:'Тестовый поставщик',status:'active',version:1,lead_days:1,moq:1,pack_size:1}],has_more:false,next_cursor:null}:path.startsWith('/supplier-options/')?{id:'supplier',name:'Тестовый поставщик',status:'active',version:1,lead_days:1,moq:1,pack_size:1}:path.startsWith('/employee-options?')?{items:[],has_more:false,next_cursor:null}:path.startsWith('/employee-options/')?person:{};}
function view(actor=user,notify=vi.fn(),onChange=vi.fn(async()=>{})){return render(<SamplesWorkspace user={actor} notify={notify} onChange={onChange}/>);}
beforeEach(()=>{mocked.mockReset();mocked.mockImplementation(async path=>source(path));});
describe('Samples use scoped employee choices and preserve existing assignment',()=>{
 it('preserves an off-page assigned employee and original sample CAS without a full employee read',async()=>{
  view();fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));await screen.findByText('Текущая версия 8; активен.');expect(screen.getByText('Показано 0 участников на странице. Это не размер всей команды.')).toBeTruthy();
  fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));await waitFor(()=>expect(mocked).toHaveBeenCalledWith('/samples/sample/assignment','PUT',{version:6,assignee_id:'old-person'}));expect(mocked.mock.calls.some(([path])=>path==='/employees')).toBe(false);expect(document.querySelectorAll('form form')).toHaveLength(0);
 });
 it('removes assignment only after explicit queue selection',async()=>{
  view();fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));await screen.findByText('Текущая версия 8; активен.');fireEvent.click(await screen.findByRole('button',{name:'Снять выбор исполнителя'}));fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));await waitFor(()=>expect(mocked).toHaveBeenCalledWith('/samples/sample/assignment','PUT',{version:6,assignee_id:null}));
 });
 it('allows a new request in the role queue while paged choices load and keeps its retry key',async()=>{
  const choices=deferred();let first=true;mocked.mockImplementation(async(path,method)=>path.startsWith('/catalog-page?')?{items:[sku],has_more:false,next_cursor:null}:path.startsWith('/catalog-options/')?sku:path.startsWith('/supplier-options?')?{items:[{id:'supplier',name:'Тестовый поставщик',status:'active',version:1,lead_days:1,moq:1,pack_size:1}],has_more:false,next_cursor:null}:path.startsWith('/supplier-options/')?{id:'supplier',name:'Тестовый поставщик',status:'active',version:1,lead_days:1,moq:1,pack_size:1}:path.startsWith('/employee-options?')?choices.promise:method==='POST'?(first?(first=false,Promise.reject(new TypeError('Не получен ответ сети'))):{}):source(path));
  view();fireEvent.click(await screen.findByRole('button',{name:'Запросить образец'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU-1 · Тестовый товар'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать поставщика Тестовый поставщик'}));fireEvent.change(screen.getByLabelText('Плановый срок'),{target:{value:'2030-01-01'}});fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));await screen.findAllByRole('alert');fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));
  await waitFor(()=>expect(mocked.mock.calls.filter(([path,method])=>path==='/samples'&&method==='POST')).toHaveLength(2));const bodies=mocked.mock.calls.filter(([path,method])=>path==='/samples'&&method==='POST').map(([, ,body])=>body as {assignee_id:null;request_key:string});expect(bodies[0].assignee_id).toBeNull();expect(bodies[0].request_key).toBe(bodies[1].request_key);await act(async()=>choices.resolve({items:[],has_more:false,next_cursor:null}));
 });
 it('ignores old-user write completion and does not refresh or notify the new session',async()=>{
  const request=deferred(),notify=vi.fn(),changed=vi.fn(async()=>{});mocked.mockImplementation(async(path,method)=>method==='PUT'?request.promise:source(path));const page=view(user,notify,changed);fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));
  page.rerender(<SamplesWorkspace user={{...user}} notify={notify} onChange={changed}/>);await act(async()=>request.resolve({}));expect(notify).not.toHaveBeenCalled();expect(changed).not.toHaveBeenCalled();expect(screen.queryByRole('dialog')).toBeNull();
 });
 it('suppresses late callbacks when permissions are revoked on the same user object',async()=>{
  const actor={...user,permissions:[...user.permissions]},request=deferred(),notify=vi.fn();mocked.mockImplementation(async(path,method)=>method==='PUT'?request.promise:source(path));view(actor,notify);fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));actor.permissions=[];await act(async()=>request.resolve({}));expect(notify).not.toHaveBeenCalled();expect(mocked.mock.calls.filter(([path])=>path.startsWith('/samples-page?'))).toHaveLength(1);
 });
 it('keeps a newly opened editor when an older write returns after closing the old editor',async()=>{
  const request=deferred(),notify=vi.fn();mocked.mockImplementation(async(path,method)=>method==='PUT'?request.promise:source(path));view(user,notify);fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));fireEvent.click(await screen.findByRole('button',{name:'Закрыть окно'}));fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));await act(async()=>request.resolve({}));expect(screen.getByRole('dialog',{name:'Изменить ответственного'})).toBeTruthy();expect(notify).not.toHaveBeenCalled();
 });
 it('distinguishes committed writes from failures while refreshing related data',async()=>{
  view(user,vi.fn(),vi.fn(async()=>{throw new Error('Не обновился обзор');}));fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));fireEvent.click(await screen.findByRole('button',{name:'Сохранить'}));expect((await screen.findByRole('alert')).textContent).toContain('Изменение сохранено. Не удалось обновить связанные данные');expect(screen.queryByRole('dialog')).toBeNull();expect(mocked.mock.calls.filter(([,method])=>method==='PUT')).toHaveLength(1);
 });
 it('does not read sample sources without samples.read',async()=>{
  view({...user,permissions:[]});expect(screen.getByText('Нет доступа к образцам товаров.')).toBeTruthy();await act(async()=>{});expect(mocked).not.toHaveBeenCalled();
 });
 it('preserves inactive selected profiles for review without choosing an eligible replacement automatically',async()=>{
  mocked.mockImplementation(async path=>path.startsWith('/employee-options/')?{...person,active:false,selectable:false}:source(path));view();fireEvent.click(await screen.findByRole('button',{name:'Ответственный'}));const dialog=await screen.findByRole('dialog');await within(dialog).findByText('Текущая версия 8; неактивен.');expect(within(dialog).getByText('Исполнитель сейчас недоступен для этой роли. Обновите назначение.')).toBeTruthy();expect(mocked.mock.calls.some(([,method])=>method==='PUT')).toBe(false);
 });
});
