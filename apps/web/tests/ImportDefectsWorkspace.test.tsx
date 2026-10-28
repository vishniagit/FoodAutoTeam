import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {ImportDefectsWorkspace} from '../components/ImportDefectsWorkspace';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const user:User={roles:['head'],permissions:['quality.read','catalog.write','team.write'],role_names:{},demo:false};
const options={kinds:[{code:'invalid_ean',title:'Неверный EAN'}],roles:[{code:'head',name:'Руководитель'},{code:'product_manager',name:'ПМ'}],employees:[{id:'head-active',name:'Руководитель активный',roles:['head']},{id:'pm-active',name:'ПМ активный',roles:['product_manager']}],employees_limit:100,employees_has_more:false,can_assign_other:true};
const report={scope:'tenant_all_records',as_of:'2026-10-06T06:00:00Z',source_basis:'explicit_current_xlsx_preview_registration',states:[{status:'open',count:9}],types:[{kind:'invalid_ean',count:9}],owners:[{owner_role:'head',count:9}],total:9};
const row=(id='defect-a',version=3)=>({id,version,row_number:2,kind:'invalid_ean',status:'open',owner_role:'head',assignee_id:null,task_id:'task',source_sha256:'a'.repeat(64),created_at:'2026-10-01T06:00:00Z',updated_at:'2026-10-02T06:00:00Z',details:{fields:['ean'],systems:['wb'],candidate_count:0},can_decide:true,can_assign:true});
const page=(items=[row()],next_cursor:string|null=null)=>({items,next_cursor,has_more:!!next_cursor,limit:25,as_of:'2026-10-06T06:00:00Z'});
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/options')?options:path.endsWith('/report')?report:page());});
describe('XLSX defect queue',()=>{
 it('offers all twelve supported kinds including manual checks beyond the tenth entry',async()=>{
  const kinds=Array.from({length:12},(_,index)=>({code:`kind-${index}`,title:`Тип ${index}`}));
  vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/options')?{...options,kinds}:path.endsWith('/report')?report:page());
  render(<ImportDefectsWorkspace user={user}/>);
  const select=await screen.findByLabelText('Тип дефекта');
  await waitFor(()=>expect(within(select).getByRole('option',{name:'Тип 11'})).toBeTruthy());
  fireEvent.change(select,{target:{value:'kind-11'}});
  await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalledWith('/import-defects?limit=25&status=open&kind=kind-11'));
 });

 it('gates fetching and hides financial/raw row fields even for an unredacted response',async()=>{
  const view=render(<ImportDefectsWorkspace user={{...user,permissions:[]}}/>);expect(vi.mocked(api)).not.toHaveBeenCalled();expect(screen.getByText(/требуется доступ к качеству/)).toBeTruthy();
  vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/options')?options:path.endsWith('/report')?report:page([{...row(),details:{...row().details,...{raw:'PRIVATE FILE',cost:'12345.67'}}}]));
  view.rerender(<ImportDefectsWorkspace user={{...user,permissions:['quality.read']}}/>);await screen.findByRole('article',{name:'Дефект строки 2'});expect(screen.queryByRole('button',{name:'Решить дефект строки 2'})).toBeNull();expect(screen.queryByText(/PRIVATE FILE|12345.67/)).toBeNull();expect(screen.getByText(/По всей организации|Отчёт по всей организации/)).toBeTruthy();
 });
 it('blocks blank reasons locally then sends the exact row version without silently fixing the source',async()=>{
  vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PATCH')throw new Error('Версия изменена');return path.endsWith('/options')?options:path.endsWith('/report')?report:page();});render(<ImportDefectsWorkspace user={user}/>);await screen.findByRole('article');fireEvent.click(screen.getByRole('button',{name:'Решить дефект строки 2'}));expect(screen.getByRole('alert').textContent).toContain('не менее 3 символов');expect(vi.mocked(api).mock.calls.some(call=>call[1]==='PATCH')).toBe(false);
  fireEvent.change(screen.getByLabelText('Причина для строки 2'),{target:{value:'Проверено вручную'}});fireEvent.click(screen.getByRole('button',{name:'Решить дефект строки 2'}));await screen.findByText(/Версия изменена/);expect(vi.mocked(api)).toHaveBeenCalledWith('/import-defects/defect-a/decision','PATCH',{version:3,status:'resolved',reason:'Проверено вручную'});expect(screen.getByRole('alert').textContent).toContain('Обновите очередь');
 });
 it('only offers matching active employee options and clears assignment when role changes',async()=>{
  render(<ImportDefectsWorkspace user={user}/>);await screen.findByRole('article');const assignee=screen.getByLabelText('Исполнитель строки 2');expect(within(assignee).queryByRole('option',{name:'ПМ активный'})).toBeNull();fireEvent.change(assignee,{target:{value:'head-active'}});fireEvent.change(screen.getByLabelText('Роль для строки 2'),{target:{value:'product_manager'}});expect((assignee as HTMLSelectElement).value).toBe('');expect(within(assignee).queryByRole('option',{name:'Руководитель активный'})).toBeNull();fireEvent.change(assignee,{target:{value:'pm-active'}});fireEvent.change(screen.getByLabelText('Причина для строки 2'),{target:{value:'Передано владельцу'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить назначение строки 2'}));await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalledWith('/import-defects/defect-a/assignment','PATCH',{version:3,owner_role:'product_manager',assignee_id:'pm-active',reason:'Передано владельцу'}));
 });
 it('encodes cursor navigation and replaces pages rather than accumulating rows',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/options')?options:path.endsWith('/report')?report:path.includes('cursor=')?page([{...row('next'),row_number:5}]):page([row()],'next+/='));render(<ImportDefectsWorkspace user={user}/>);await screen.findByRole('article',{name:'Дефект строки 2'});fireEvent.click(screen.getByRole('button',{name:'Следующие дефекты'}));await screen.findByRole('article',{name:'Дефект строки 5'});expect(screen.queryByRole('article',{name:'Дефект строки 2'})).toBeNull();expect(vi.mocked(api)).toHaveBeenCalledWith('/import-defects?limit=25&status=open&cursor=next%2B%2F%3D');fireEvent.click(screen.getByRole('button',{name:'Предыдущие дефекты'}));await screen.findByRole('article',{name:'Дефект строки 2'});
 });
 it('ignores late old filters and identities and does not label a pending page empty',async()=>{
  const late=deferred<ReturnType<typeof page>>();vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/options')?options:path.endsWith('/report')?report:path.includes('status=dismissed')?page([{...row('dismissed'),row_number:7,status:'dismissed'}]):late.promise);const view=render(<ImportDefectsWorkspace user={user}/>);await screen.findByRole('status',{name:'Загрузка дефектов'});expect(screen.queryByText(/по выбранным фильтрам дефектов нет/)).toBeNull();fireEvent.change(screen.getByLabelText('Статус дефекта'),{target:{value:'dismissed'}});await screen.findByRole('article',{name:'Дефект строки 7'});await act(async()=>late.resolve(page()));expect(screen.queryByRole('article',{name:'Дефект строки 2'})).toBeNull();view.rerender(<ImportDefectsWorkspace user={{...user,permissions:[]}}/>);expect(screen.queryByRole('article')).toBeNull();
 });
 it('does not refresh the new identity after a late decision or expose foreign-role controls',async()=>{
  const late=deferred<object>(),changed=vi.fn();vi.mocked(api).mockImplementation(async(path,method)=>method==='PATCH'?late.promise:path.endsWith('/options')?{...options,can_assign_other:false}:path.endsWith('/report')?report:page());const view=render(<ImportDefectsWorkspace user={{...user,permissions:['quality.read','catalog.write']}} onChange={changed}/>);await screen.findByRole('article');expect(within(screen.getByLabelText('Роль для строки 2')).queryByRole('option',{name:'ПМ'})).toBeNull();fireEvent.change(screen.getByLabelText('Причина для строки 2'),{target:{value:'Отклонён дубль'}});fireEvent.click(screen.getByRole('button',{name:'Отклонить дефект строки 2'}));view.rerender(<ImportDefectsWorkspace user={{...user,permissions:[]}} onChange={changed}/>);await act(async()=>late.resolve({}));expect(changed).not.toHaveBeenCalled();
 });
 it('loads bounded immutable reason history and ignores its late old-row response',async()=>{
  const old=deferred<{items:object[]}>();vi.mocked(api).mockImplementation(async(path)=>path.includes('/decisions')?old.promise:path.endsWith('/options')?options:path.endsWith('/report')?report:page());
  render(<ImportDefectsWorkspace user={user}/>);await screen.findByRole('article');fireEvent.click(screen.getByRole('button',{name:'Показать решения строки 2'}));expect(vi.mocked(api)).toHaveBeenCalledWith('/import-defects/defect-a/decisions?limit=50');
  fireEvent.change(screen.getByLabelText('Тип дефекта'),{target:{value:'invalid_ean'}});await screen.findByRole('article');await act(async()=>old.resolve({items:[{version:1,action:'created',to_status:'open',owner_role:'head',reason:'OLD HISTORY',created_at:'2026-10-01T06:00:00Z'}]}));expect(screen.queryByText(/OLD HISTORY/)).toBeNull();
 });

 it('honors server task ownership and terminal-state restrictions in addition to catalog rights',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/options')?options:path.endsWith('/report')?report:page([{...row(),can_decide:false,can_assign:false},{...row('closed'),row_number:3,status:'resolved'}]));
  render(<ImportDefectsWorkspace user={user}/>);await screen.findByRole('article',{name:'Дефект строки 2'});expect(screen.queryByRole('button',{name:'Решить дефект строки 2'})).toBeNull();expect(screen.queryByRole('button',{name:'Сохранить назначение строки 2'})).toBeNull();expect(screen.queryByRole('button',{name:'Решить дефект строки 3'})).toBeNull();expect(screen.queryByLabelText('Причина для строки 3')).toBeNull();
 });

});
