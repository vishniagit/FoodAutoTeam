import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {ProcessMapsWorkspace} from '../components/ProcessMapsWorkspace';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockedApi=vi.mocked(api);
const head:User={roles:['head'],permissions:['tasks.read','automation.write'],role_names:{},demo:false};
const viewer:User={...head,roles:['viewer'],permissions:['tasks.read']};
const headRow=(id:string,number=2)=>({id,title:'Карта '+id,version:number,current_version:number});
const version=(number:number,name='Шаг версии '+number)=>({number,source_note:'Источник '+number,source_sha256:'a'.repeat(64),source_xml:'<definitions><!-- <script>private()</script> --></definitions>',created_at:'2026-10-06T00:00:00Z',lane_roles:{},mappings:[],normalized:{processes:[{id:'p',name:'Тестовый процесс'}],nodes:[{id:'step',name,kind:'userTask',process_id:'p',scope_id:'p'}],edges:[],lanes:[],issues:[]}});
const detail=(id:string,number=2)=>({map:headRow(id,number),version:version(number)});
const difference=(id:string)=>({before:1,after:2,source_changed:true,lane_roles_changed:false,mappings_changed:false,structure:{nodes:{added:[id],removed:[],changed:[]}}});
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{mockedApi.mockReset();});
afterEach(()=>{vi.unstubAllGlobals();});
function mockReads(){mockedApi.mockImplementation(path=>Promise.resolve(path==='/process-maps'?{items:[headRow('a'),headRow('b')]}:path==='/task-types'?{rows:[]}:path==='/prompts'?[]:path.includes('/versions/')?version(2):detail(path.endsWith('/b')?'b':'a')));}
describe('Карты BPMN',()=>{
 it('не переносит XML из позднего чтения файла в сеанс другого пользователя',async()=>{
  const readers:{result:ArrayBuffer|null;onload:(()=>void)|null;onerror:(()=>void)|null}[]=[];
  class PendingReader{result:ArrayBuffer|null=null;onload:(()=>void)|null=null;onerror:(()=>void)|null=null;constructor(){readers.push(this);}readAsArrayBuffer(){}}
  vi.stubGlobal('FileReader',PendingReader);mockedApi.mockResolvedValue({items:[]});
  const view=render(<ProcessMapsWorkspace user={head}/>);await screen.findByText('Импортируйте карту компании.');fireEvent.change(screen.getByLabelText('Файл BPMN / XML, UTF-8 до 2 МиБ'),{target:{files:[new File(['<definitions>private</definitions>'],'private.bpmn')]}});
  expect(screen.getByRole('button',{name:'Чтение файла…'})).toHaveProperty('disabled',true);
  view.rerender(<ProcessMapsWorkspace user={{...head,roles:['admin']}}/>);
  await act(async()=>{const pending=readers[0];pending.result=new TextEncoder().encode('<definitions>private</definitions>').buffer;pending.onload?.();});
  expect(screen.getByLabelText('XML новой карты')).toHaveProperty('value','');expect(screen.getByRole('button',{name:'Сохранить черновик карты'})).toHaveProperty('disabled',false);
 });
 it('показывает readonly историю без importcontrols и не запрашивает данные без tasks.read',async()=>{
  mockReads();const view=render(<ProcessMapsWorkspace user={viewer}/>);await screen.findByLabelText('Карта процесса');expect(screen.queryByText('Импортировать новую карту')).toBeNull();
  fireEvent.change(screen.getByLabelText('Карта процесса'),{target:{value:'a'}});await screen.findByText('Карта a',{selector:'h3'});expect(screen.queryByText('Добавить версию и ручные связи')).toBeNull();
  const calls=mockedApi.mock.calls.length;view.rerender(<ProcessMapsWorkspace user={{...viewer,permissions:[]}}/>);expect(screen.getByText('Нет доступа к картам процессов.')).toBeTruthy();expect(mockedApi.mock.calls.length).toBe(calls);
 });
 it('смена карты не показывает поздний исходник предыдущей карты, XML остаётся текстом',async()=>{
  const old=deferred<unknown>();mockedApi.mockImplementation(path=>path==='/process-maps'?Promise.resolve({items:[headRow('a'),headRow('b')]}):path==='/process-maps/a'?Promise.resolve(detail('a')):path==='/process-maps/b'?Promise.resolve(detail('b')):path==='/process-maps/a/versions/2'?old.promise:Promise.resolve(version(2,'Шаг новой карты')));
  render(<ProcessMapsWorkspace user={viewer}/>);fireEvent.change(await screen.findByLabelText('Карта процесса'),{target:{value:'a'}});await waitFor(()=>expect(mockedApi).toHaveBeenCalledWith('/process-maps/a/versions/2'));
  fireEvent.change(screen.getByLabelText('Карта процесса'),{target:{value:'b'}});await screen.findByText('Шаг новой карты');await act(async()=>{old.resolve(version(2,'Приватный шаг старой карты'));});expect(screen.queryByText('Приватный шаг старой карты')).toBeNull();
  expect(screen.getByLabelText('XML версии 2')).toHaveProperty('value',version(2).source_xml);expect(document.querySelector('script')).toBeNull();
 });
 it('смена номера версии и параметров diff отбрасывает предыдущие ответы',async()=>{
  const oldVersion=deferred<unknown>(),oldDiff=deferred<unknown>();mockedApi.mockImplementation(path=>path==='/process-maps'?Promise.resolve({items:[headRow('a')]}):path==='/process-maps/a'?Promise.resolve(detail('a')):path.endsWith('/versions/2')?oldVersion.promise:path.endsWith('/versions/1')?Promise.resolve(version(1,'Шаг первой версии')):path.endsWith('before=1&after=2')?oldDiff.promise:Promise.resolve(difference('Актуальный diff')));
  render(<ProcessMapsWorkspace user={viewer}/>);fireEvent.change(await screen.findByLabelText('Карта процесса'),{target:{value:'a'}});await screen.findByLabelText('Номер версии');
  fireEvent.change(screen.getByLabelText('Номер версии'),{target:{value:'1'}});fireEvent.click(screen.getByRole('button',{name:'Открыть версию'}));await screen.findByText('Шаг первой версии');await act(async()=>{oldVersion.resolve(version(2,'Старый поздний шаг'));});expect(screen.queryByText('Старый поздний шаг')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Сравнить версии'}));await waitFor(()=>expect(mockedApi).toHaveBeenCalledWith('/process-maps/a/diff?before=1&after=2'));
  fireEvent.change(screen.getByLabelText('Сравнить с версией'),{target:{value:'2'}});fireEvent.click(screen.getByRole('button',{name:'Сравнить версии'}));await screen.findByText(/Актуальный diff/);await act(async()=>{oldDiff.resolve(difference('Поздний diff'));});expect(screen.queryByText(/Поздний diff/)).toBeNull();
 });
 it('повтор импорта сохраняет idempotency key, смена пользователя очищает XML и игнорирует lateaction',async()=>{
  const pending=deferred<unknown>();mockedApi.mockImplementation((path,method)=>method==='POST'?Promise.reject(new Error('Сеть недоступна')):Promise.resolve({items:[]}));const view=render(<ProcessMapsWorkspace user={head}/>);await screen.findByText('Импортируйте карту компании.');
  fireEvent.change(screen.getByLabelText('Название карты'),{target:{value:'Приватная карта'}});fireEvent.change(screen.getByLabelText('Источник карты'),{target:{value:'Ручной источник'}});fireEvent.change(screen.getByLabelText('XML новой карты'),{target:{value:'<definitions>private</definitions>'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик карты'}));await screen.findByRole('alert');fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик карты'}));await waitFor(()=>expect(mockedApi.mock.calls.filter(call=>call[1]==='POST')).toHaveLength(2));
  const writes=mockedApi.mock.calls.filter(call=>call[1]==='POST');expect((writes[0][2] as {idempotency_key:string}).idempotency_key).toBe((writes[1][2] as {idempotency_key:string}).idempotency_key);
  await waitFor(()=>expect(screen.getByRole('button',{name:'Сохранить черновик карты'})).toHaveProperty('disabled',false));mockedApi.mockImplementation((path,method)=>method==='POST'?pending.promise:Promise.resolve({items:[]}));fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик карты'}));
  view.rerender(<ProcessMapsWorkspace user={viewer}/>);await act(async()=>{pending.resolve(detail('private'));});expect(screen.queryByLabelText('XML новой карты')).toBeNull();expect(screen.queryByText('Карта private')).toBeNull();
 });
 it('при CAS конфликте обновляет текущую версию, сохраняя доступ к истории',async()=>{
  let refreshed=false;mockedApi.mockImplementation((path,method)=>{if(method==='POST'){refreshed=true;return Promise.reject(new Error('Карта изменилась; обновите страницу'));}return Promise.resolve(path==='/process-maps'?{items:[headRow('a',1)]}:path==='/task-types'?{rows:[]}:path==='/prompts'?[]:path.includes('/versions/')?version(Number(path.split('/').at(-1))):detail('a',refreshed?2:1));});
  render(<ProcessMapsWorkspace user={head}/>);fireEvent.change(await screen.findByLabelText('Карта процесса'),{target:{value:'a'}});await screen.findByLabelText('Основание новой версии');fireEvent.change(screen.getByLabelText('Основание новой версии'),{target:{value:'Ручная корректировка'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить новую версию'}));
  await screen.findByText('Текущая версия: 2. Статус: черновик.');expect(screen.getByText(/Карта изменилась. Загружена текущая версия/)).toBeTruthy();fireEvent.change(screen.getByLabelText('Номер версии'),{target:{value:'1'}});fireEvent.click(screen.getByRole('button',{name:'Открыть версию'}));await screen.findByLabelText('XML версии 1');
 });
});
