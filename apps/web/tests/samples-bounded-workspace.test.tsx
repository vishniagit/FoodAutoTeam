import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {SamplesWorkspace} from '../components/SamplesWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/AttachmentsWorkspace',()=>({AttachmentsWorkspace:({onChange}:{onChange:()=>Promise<void>})=><button onClick={()=>void onChange()}>Добавить тестовое вложение</button>}));
const request=vi.mocked(api);
const user:User={roles:['head'],permissions:['samples.read','samples.write','team.read','team.write','catalog.read','procurement.read'],role_names:{},demo:false};
const row={id:'sample',supplier_name:'Поставщик',sku_name:'Товар',sku_code:'SKU',assignee_id:null,assignee_name:null,quantity:1,due_on:'2030-01-01',tracking:'',status:'requested',version:1,can_work:true,can_decide:true};
const exact={...row,version:17,criteria:['Проверить упаковку'],note:'Подробная заметка',decision_reason:'',evaluation:{},source_state:'available',history_state:'available',history_count:51};
const page=<T,>(items:T[],next:string|null=null)=>({items,has_more:!!next,next_cursor:next,state:'available'});
const entry=(version:number)=>({version,action:'requested',actor:'Автор '+version,at:'2030-01-01T00:00:00Z'});
function deferred(){let resolve!:(value:unknown)=>void;const promise=new Promise<unknown>(done=>{resolve=done;});return {promise,resolve};}
function source(path:string){
 if(path.startsWith('/samples-page?'))return page([row]);
 if(path.includes('/history-page?'))return page(path.includes('cursor=')?[entry(26)]:Array.from({length:25},(_,index)=>entry(51-index)),path.includes('cursor=')?null:'history-next');
 if(path==='/sample-details/sample')return exact;
 if(path.startsWith('/employee-options?'))return page([]);
 if(path.startsWith('/catalog-page?'))return page([{id:'sku1001',code:'SKU1001',name:'Вне страницы',status:'active',version:7}]);
 if(path.startsWith('/catalog-options/'))return {id:'sku1001',code:'SKU1001',name:'Вне страницы',status:'active',version:7};
 if(path.startsWith('/supplier-options?'))return page([{id:'supplier1001',name:'Выбранный поставщик',status:'active',version:9,lead_days:1,moq:1,pack_size:1}]);
 if(path.startsWith('/supplier-options/'))return {id:'supplier1001',name:'Выбранный поставщик',status:'active',version:9,lead_days:1,moq:1,pack_size:1};
 return {};
}
function view(actor=user,notify=vi.fn(),onChange=vi.fn(async()=>{})){return render(<SamplesWorkspace user={actor} notify={notify} onChange={onChange}/>);}
beforeEach(()=>{vi.resetAllMocks();request.mockImplementation(async path=>source(path));});afterEach(cleanup);

describe('Bounded sample reads and exact actions',()=>{
 it('reads metadata25, appends bounded nextpage with dedup and never loads legacy collection',async()=>{
  request.mockImplementation(async path=>path.startsWith('/samples-page?')?page(path.includes('cursor=')?[row,{...row,id:'offpage',sku_code:'SKU1001'}]:[row],path.includes('cursor=')?null:'next'):source(path));view();
  fireEvent.click(await screen.findByRole('button',{name:'Загрузить ещё 25 образцов'}));await screen.findByText('SKU1001 · Товар');
  expect(screen.getAllByRole('button',{name:'Чек-лист и история'})).toHaveLength(2);
  expect(request.mock.calls.some(([path])=>path==='/samples')).toBe(false);
  expect(request.mock.calls.filter(([path])=>path.startsWith('/samples-page?')).every(([path])=>new URLSearchParams(path.split('?')[1]).get('limit')==='25')).toBe(true);
 });
 it('superseded filter read cannot repopulate rows or old errors',async()=>{
  const old=deferred();request.mockImplementation(async path=>path.startsWith('/samples-page?')&&!path.includes('status=')?old.promise:path.startsWith('/samples-page?')?page([{...row,id:'current',sku_code:'ТЕКУЩИЙ',status:'received'}]):source(path));view();
  fireEvent.change(screen.getByLabelText('Этап образца'),{target:{value:'received'}});await screen.findByText('ТЕКУЩИЙ · Товар');
  await act(async()=>old.resolve(page([{...row,sku_code:'СТАРЫЙ'}])));expect(screen.queryByText('СТАРЫЙ · Товар')).toBeNull();
 });
 it('literal search changes cursor scope without writes or an extra old query',async()=>{
  view();await screen.findByRole('button',{name:'Чек-лист и история'});fireEvent.change(screen.getByLabelText('Товар, поставщик или образец'),{target:{value:'Юлия%_'}});fireEvent.click(screen.getByRole('button',{name:'Найти образцы'}));
  await waitFor(()=>expect(request.mock.calls.filter(([path])=>path.startsWith('/samples-page?'))).toHaveLength(2));
  const last=request.mock.calls.filter(([path])=>path.startsWith('/samples-page?')).at(-1)![0];expect(new URLSearchParams(last.split('?')[1]).get('q')).toBe('Юлия%_');
  expect(request.mock.calls.some(([,method])=>method&&method!=='GET')).toBe(false);
 });
 it('does not declare empty while a failed initial read awaits manual retry',async()=>{
  let attempts=0;request.mockImplementation(async path=>{if(path.startsWith('/samples-page?')&&++attempts===1)throw Error('Список недоступен');return source(path);});view();await screen.findByRole('alert');expect(screen.queryByText(/Запросов образцов пока нет/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Обновить образцы'}));await screen.findByText('SKU · Товар');expect(attempts).toBe(2);
 });
 it('loads exact current version before operational CAS and never upgrades open draft silently',async()=>{
  request.mockImplementation(async(path,method)=>{if(method==='PATCH')throw Object.assign(Error('Версия изменилась'),{status:409});return source(path);});view();fireEvent.click(await screen.findByRole('button',{name:'Отметить отправку'}));
  fireEvent.change(await screen.findByLabelText('Трек или реквизиты отслеживания'),{target:{value:'TRACK-1'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findAllByText('Версия изменилась');
  expect(request.mock.calls.find(([,method])=>method==='PATCH')?.[2]).toEqual({version:17,action:'shipped',tracking:'TRACK-1'});expect(request.mock.calls.filter(([path])=>path==='/sample-details/sample')).toHaveLength(1);
 });
 it('changed exact stage requires refresh instead of submitting a different action',async()=>{
  request.mockImplementation(async path=>path==='/sample-details/sample'?{...exact,status:'received'}:source(path));view();fireEvent.click(await screen.findByRole('button',{name:'Отметить отправку'}));await screen.findByText('Этап образца изменился. Обновите список перед действием.');expect(screen.queryByRole('dialog')).toBeNull();expect(request.mock.calls.some(([,method])=>method==='PATCH')).toBe(false);
 });
 it('reads bounded version-fenced history only after exact detail and appends on explicit navigation',async()=>{
  view();await screen.findByRole('button',{name:'Чек-лист и история'});expect(request.mock.calls.some(([path])=>path.includes('/history-page'))).toBe(false);fireEvent.click(screen.getByRole('button',{name:'Чек-лист и история'}));
  await screen.findByText('Подробная заметка');await screen.findByText(/Автор 51/);fireEvent.click(screen.getByRole('button',{name:'Загрузить ещё 25 событий'}));await screen.findByText(/Автор 26/);
  const paths=request.mock.calls.filter(([path])=>path.includes('/history-page')).map(([path])=>new URLSearchParams(path.split('?')[1]));expect(paths).toHaveLength(2);expect(paths.every(p=>p.get('version')==='17'&&p.get('limit')==='25')).toBe(true);expect(paths[1].get('cursor')).toBe('history-next');
 });
 it('history cap is unknown and performs no history fetch or fake empty claim',async()=>{
  request.mockImplementation(async path=>path==='/sample-details/sample'?{...exact,history_state:'source_limit_exceeded',history_count:null}:source(path));view();fireEvent.click(await screen.findByRole('button',{name:'Чек-лист и история'}));await screen.findByText(/Количество событий неизвестно/);expect(screen.queryByText('Зарегистрированных событий пока нет.')).toBeNull();expect(request.mock.calls.some(([path])=>path.includes('/history-page'))).toBe(false);
 });
 it('same-valued new User and mutable permissions discard late exact detail',async()=>{
  const old=deferred(),actor={...user,permissions:[...user.permissions]};request.mockImplementation(async path=>path==='/sample-details/sample'?old.promise:source(path));const rendered=view(actor);fireEvent.click(await screen.findByRole('button',{name:'Чек-лист и история'}));rendered.rerender(<SamplesWorkspace user={{...actor}} notify={vi.fn()} onChange={vi.fn(async()=>{})}/>);await act(async()=>old.resolve(exact));expect(screen.queryByText('Подробная заметка')).toBeNull();
  const late=deferred();request.mockImplementation(async path=>path==='/sample-details/sample'?late.promise:source(path));const nextActor={...user,permissions:[...user.permissions]};rendered.rerender(<SamplesWorkspace user={nextActor} notify={vi.fn()} onChange={vi.fn(async()=>{})}/>);fireEvent.click(await screen.findByRole('button',{name:'Чек-лист и история'}));nextActor.permissions=[];await act(async()=>late.resolve(exact));expect(screen.queryByText('Подробная заметка')).toBeNull();
 });
 it('closing detail cancels late history and attachment refresh cannot cross a detail version',async()=>{
  const old=deferred();request.mockImplementation(async path=>path.includes('/history-page')?old.promise:source(path));view();fireEvent.click(await screen.findByRole('button',{name:'Чек-лист и история'}));await screen.findByText('Подробная заметка');fireEvent.click(screen.getByRole('button',{name:'Закрыть окно'}));await act(async()=>old.resolve(page([entry(999)])));expect(screen.queryByText(/Автор 999/)).toBeNull();
 });
 it('attachment refresh loads exact source then new version history, no whole collection',async()=>{
  let exactReads=0;request.mockImplementation(async path=>path==='/sample-details/sample'?{...exact,version:++exactReads===1?17:18}:source(path));view();fireEvent.click(await screen.findByRole('button',{name:'Чек-лист и история'}));await screen.findByText(/Автор 51/);fireEvent.click(screen.getByRole('button',{name:'Добавить тестовое вложение'}));
  await waitFor(()=>expect(request.mock.calls.some(([path])=>path.includes('/history-page?version=18'))).toBe(true));expect(request.mock.calls.some(([path])=>path==='/samples')).toBe(false);
 });
 it('frozen uncertain creation retries exact payload/key despite programmatic draft changes',async()=>{
  let writes=0;request.mockImplementation(async(path,method)=>{if(method==='POST'&&++writes===1)throw new TypeError('Ответ потерян');return source(path);});view();fireEvent.click(await screen.findByRole('button',{name:'Запросить образец'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU1001 · Вне страницы'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать поставщика Выбранный поставщик'}));fireEvent.change(screen.getByLabelText('Плановый срок'),{target:{value:'2030-01-01'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByText(/Данные и ключ зафиксированы/);
  expect((screen.getByLabelText('Количество') as HTMLInputElement).closest('fieldset')?.disabled).toBe(true);fireEvent.change(screen.getByLabelText('Количество'),{target:{value:'99'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await waitFor(()=>expect(writes).toBe(2));const bodies=request.mock.calls.filter(([,method])=>method==='POST').map(([, ,body])=>body);expect(bodies[0]).toEqual(bodies[1]);expect(bodies[1]).toMatchObject({quantity:1,request_key:expect.any(String)});expect(document.querySelectorAll('form form')).toHaveLength(0);
 });
});
