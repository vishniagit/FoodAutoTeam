import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {CreateTaskDialog,AssignmentDialog,type AssignmentTask} from '../components/TaskDialogs';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const mocked=vi.mocked(api),user:User={roles:['head'],permissions:['tasks.write','team.read','team.write'],role_names:{},demo:false};
const employee={id:'person',name:'Закупщик',roles:['buyer'],active:true,version:7,is_self:false,selectable:true};
const task:AssignmentTask={id:'task',title:'Проверить поставку',role:'buyer',version:4,assignee_id:null};
function pending(){let resolve!:(value:unknown)=>void;const promise=new Promise<unknown>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{mocked.mockReset();mocked.mockImplementation(async path=>path.startsWith('/employee-options?')?{items:[employee],next_cursor:null,has_more:false}:path.startsWith('/employee-options/')?employee:{});});
describe('Task dialogs use explicit paged assignment and task CAS',()=>{
 it('creates the role queue even while employee choices are loading and uses no full directory',async()=>{
  const choices=pending();mocked.mockImplementation(async path=>path.startsWith('/employee-options?')?choices.promise:{});const saved=vi.fn();
  render(<CreateTaskDialog user={user} online initialRole="buyer" onClose={vi.fn()} onSaved={saved}/>);
  fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'  Проверить поставку  '}});fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));
  await waitFor(()=>expect(saved).toHaveBeenCalledOnce());expect(mocked).toHaveBeenCalledWith('/tasks','POST',{title:'Проверить поставку',role:'buyer',priority:'normal',due_days:2,assignee_id:null});expect(mocked.mock.calls.some(([path])=>path==='/employees')).toBe(false);
  await act(async()=>choices.resolve({items:[],has_more:false,next_cursor:null}));
 });
 it('clears the explicit employee when the role changes',async()=>{
  render(<CreateTaskDialog user={user} online initialRole="buyer" onClose={vi.fn()} onSaved={vi.fn()}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Выбрать исполнителя Закупщик'}));await screen.findByText('Текущая версия 7; активен.');
  fireEvent.change(screen.getByLabelText('Ответственная роль'),{target:{value:'designer'}});expect(screen.getByText('Задача попадёт в очередь роли. Исполнитель не выбран.')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'Создать макет'}});fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));
  await waitFor(()=>expect(mocked).toHaveBeenCalledWith('/tasks','POST',expect.objectContaining({role:'designer',assignee_id:null})));
 });
 it('uses exact task version and does not assign a suggested employee automatically',async()=>{
  const saved=vi.fn();render(<AssignmentDialog user={user} online task={task} onClose={vi.fn()} onSaved={saved}/>);await screen.findByRole('button',{name:'Выбрать исполнителя Закупщик'});
  expect(screen.getByRole('button',{name:'Сохранить исполнителя'})).toHaveProperty('disabled',true);expect(mocked.mock.calls.some(([,method])=>method==='PUT')).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Выбрать исполнителя Закупщик'}));fireEvent.click(screen.getByRole('button',{name:'Сохранить исполнителя'}));
  await waitFor(()=>expect(saved).toHaveBeenCalledOnce());expect(mocked).toHaveBeenCalledWith('/tasks/task/assignment','PUT',{version:4,employee_id:'person'});
 });
 it('retains the original CAS version after conflict and requires explicit retry',async()=>{
  mocked.mockImplementation(async(path,method)=>method==='PUT'?Promise.reject(new Error('Версия задачи изменилась')):path.startsWith('/employee-options?')?{items:[employee],has_more:false,next_cursor:null}:employee);
  render(<AssignmentDialog user={user} online task={task} onClose={vi.fn()} onSaved={vi.fn()}/>);fireEvent.click(await screen.findByRole('button',{name:'Выбрать исполнителя Закупщик'}));fireEvent.click(screen.getByRole('button',{name:'Сохранить исполнителя'}));
  await screen.findByRole('alert');expect(screen.getByRole('alert').textContent).toContain('Версия задачи изменилась');fireEvent.click(screen.getByRole('button',{name:'Сохранить исполнителя'}));await waitFor(()=>expect(mocked.mock.calls.filter(([,method])=>method==='PUT')).toHaveLength(2));expect(mocked.mock.calls.filter(([,method])=>method==='PUT').every(([, ,body])=>(body as {version:number}).version===4)).toBe(true);
 });
 it('cannot clear an assignment without team.write or save offline',async()=>{
  const self={...user,roles:['buyer'],permissions:['tasks.write','team.read']};render(<AssignmentDialog user={self} online={false} task={{...task,assignee_id:'person'}} onClose={vi.fn()} onSaved={vi.fn()}/>);
  await screen.findByText('Текущая версия 7; активен.');expect(screen.getByRole('button',{name:'Сохранить исполнителя'})).toHaveProperty('disabled',true);expect(screen.getByRole('button',{name:'Снять выбор исполнителя'})).toHaveProperty('disabled',true);
 });
 it('ignores old-user create completion even with identical role permissions',async()=>{
  const request=pending(),saved=vi.fn();mocked.mockImplementation(async(path,method)=>method==='POST'?request.promise:path.startsWith('/employee-options?')?{items:[],has_more:false,next_cursor:null}:{});
  const view=render(<CreateTaskDialog user={user} online initialRole="buyer" onClose={vi.fn()} onSaved={saved}/>);fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'Проверить поставку'}});fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));
  view.rerender(<CreateTaskDialog user={{...user}} online initialRole="buyer" onClose={vi.fn()} onSaved={saved}/>);await act(async()=>request.resolve({}));expect(saved).not.toHaveBeenCalled();expect(screen.getByLabelText('Что нужно сделать')).toHaveProperty('value','');
 });
 it('ignores completion after switching task and resets to the new task version',async()=>{
  const request=pending(),saved=vi.fn();mocked.mockImplementation(async(path,method)=>method==='PUT'?request.promise:path.startsWith('/employee-options?')?{items:[employee],has_more:false,next_cursor:null}:employee);
  const view=render(<AssignmentDialog user={user} online task={task} onClose={vi.fn()} onSaved={saved}/>);fireEvent.click(await screen.findByRole('button',{name:'Выбрать исполнителя Закупщик'}));fireEvent.click(screen.getByRole('button',{name:'Сохранить исполнителя'}));
  view.rerender(<AssignmentDialog user={user} online task={{...task,id:'other',version:9}} onClose={vi.fn()} onSaved={saved}/>);await act(async()=>request.resolve({}));expect(saved).not.toHaveBeenCalled();expect(screen.getByText(/Версия задачи: 9/)).toBeTruthy();expect(screen.getByRole('button',{name:'Сохранить исполнителя'})).toHaveProperty('disabled',true);
 });
 it('traps focus and closes with Escape only when no write is pending',async()=>{
  const close=vi.fn();render(<CreateTaskDialog user={user} online initialRole="buyer" onClose={close} onSaved={vi.fn()}/>);const dialog=screen.getByRole('dialog');fireEvent.keyDown(dialog,{key:'Tab'});expect(document.activeElement).toBe(screen.getByRole('button',{name:'Закрыть'}));fireEvent.keyDown(dialog,{key:'Escape'});expect(close).toHaveBeenCalledOnce();
  await screen.findByRole('button',{name:'Выбрать исполнителя Закупщик'});
 });
});
