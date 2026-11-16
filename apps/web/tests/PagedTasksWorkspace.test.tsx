import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {PagedTasksWorkspace,type TaskItem} from '../components/PagedTasksWorkspace';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockedApi=vi.mocked(api);
const head:User={roles:['head'],permissions:['tasks.read','tasks.write'],role_names:{},demo:false};
const designer:User={...head,roles:['designer'],permissions:['tasks.read']};
const task=(id:string,status='open'):TaskItem=>({id,title:'Задача '+id,role:'designer',status,priority:'normal',source:'manual',due_at:'2026-10-07T00:00:00Z',version:1,object_ref:'',type_code:null,checklist:[],sla_snapshot:{},assignee_id:null,assignee_name:null,can_update:false});
const page=(items:TaskItem[],cursor:string|null=null)=>({items,next_cursor:cursor,has_more:cursor!==null,limit:25,as_of:'2026-10-06T00:00:00Z',consistency:'created_at_upper_bound_current_rows_not_snapshot',cursor_signed:false});
const renderTask=(item:TaskItem)=><article>{item.title}</article>;
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{mockedApi.mockReset();});
describe('Серверные страницы задач',()=>{
 it('показывает задачи без срока после задач со сроком, включая новые страницы и карточку',async()=>{
  mockedApi.mockResolvedValueOnce(page([{...task('none'),due_at:null},task('first')],'next')).mockResolvedValueOnce(page([task('second')]));
  render(<PagedTasksWorkspace user={head} revision={1} renderTask={renderTask}/>);
  await screen.findByText('Без срока');
  fireEvent.click(screen.getByRole('button',{name:'Загрузить ещё'}));await screen.findByText('Задача second');
  expect(screen.getAllByRole('row').slice(1).map(row=>row.textContent)).toEqual([expect.stringContaining('Задача first'),expect.stringContaining('Задача second'),expect.stringContaining('Задача none')]);
  fireEvent.click(screen.getByRole('button',{name:'Задача none'}));
  expect(screen.getByRole('dialog').textContent).toContain('Без срока');
 });
 it('добавляет следующую страницу без повторов и передаёт cursor безопасно',async()=>{
  mockedApi.mockResolvedValueOnce(page(Array.from({length:25},(_,id)=>task(String(id))),'a+/=')).mockResolvedValueOnce(page([task('24'),task('25')]));
  render(<PagedTasksWorkspace user={head} revision={1} renderTask={renderTask}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Загрузить ещё'}));await screen.findByText('Задача 25');
  expect(screen.getAllByText('Задача 24')).toHaveLength(1);expect(screen.getByText(/Загружено задач: 26/)).toBeTruthy();
  expect(mockedApi).toHaveBeenNthCalledWith(2,'/tasks-page?limit=25&cursor=a%2B%2F%3D');expect(screen.queryByRole('button',{name:'Загрузить ещё'})).toBeNull();
 });
 it('смена статуса очищает страницы и игнорирует прежний loadmore',async()=>{
  const old=deferred<unknown>();mockedApi.mockResolvedValueOnce(page([task('old')],'oldcursor')).mockReturnValueOnce(old.promise).mockResolvedValueOnce(page([task('new','waiting')]));
  render(<PagedTasksWorkspace user={head} revision={1} renderTask={renderTask}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Загрузить ещё'}));fireEvent.change(screen.getByLabelText('Статус задачи'),{target:{value:'waiting'}});
  expect(screen.queryByText('Задача old')).toBeNull();await screen.findByText('Задача new');
  await act(async()=>{old.resolve(page([task('private')],'oldnext'));});
  expect(screen.queryByText('Задача private')).toBeNull();expect(screen.getByText('Задача new')).toBeTruthy();expect(mockedApi).toHaveBeenLastCalledWith('/tasks-page?limit=25&status=waiting');
 });
 it('новый пользователь и revision сбрасывают данные, cursor и старый initial request',async()=>{
  const initial=deferred<unknown>();mockedApi.mockReturnValueOnce(initial.promise).mockResolvedValueOnce(page([task('designer')],'d')).mockResolvedValueOnce(page([task('changed')]));
  const view=render(<PagedTasksWorkspace user={head} revision={1} renderTask={renderTask}/>);
  view.rerender(<PagedTasksWorkspace user={designer} revision={1} renderTask={renderTask}/>);await screen.findByText('Задача designer');
  expect(screen.queryByRole('option',{name:'Финансист'})).toBeNull();await act(async()=>{initial.resolve(page([task('head-private')]));});expect(screen.queryByText('Задача head-private')).toBeNull();
  view.rerender(<PagedTasksWorkspace user={designer} revision={2} renderTask={renderTask}/>);expect(screen.queryByText('Задача designer')).toBeNull();await screen.findByText('Задача changed');expect(screen.queryByRole('button',{name:'Загрузить ещё'})).toBeNull();
 });
 it('ошибка cursor сохраняет первую страницу и позволяет начать без cursor',async()=>{
  mockedApi.mockResolvedValueOnce(page([task('old')],'expired')).mockRejectedValueOnce(new Error('422: Устаревший курсор')).mockResolvedValueOnce(page([task('fresh')]));
  render(<PagedTasksWorkspace user={head} revision={1} renderTask={renderTask}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Загрузить ещё'}));await screen.findByRole('alert');expect(screen.getByText('Задача old')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Начать список заново'}));await screen.findByText('Задача fresh');expect(screen.queryByRole('alert')).toBeNull();expect(mockedApi).toHaveBeenLastCalledWith('/tasks-page?limit=25');
 });
 it('применяет literal поиск и source на сервере, показывает пустой ответ без старых задач',async()=>{
  mockedApi.mockResolvedValueOnce(page([task('old')])).mockResolvedValueOnce(page([]));
  render(<PagedTasksWorkspace user={head} revision={1} renderTask={renderTask}/>);await screen.findByText('Задача old');
  fireEvent.change(screen.getByLabelText('Найти задачу'),{target:{value:'100%_ товар'}});fireEvent.change(screen.getByLabelText('Источник (точный код)'),{target:{value:'manual'}});fireEvent.click(screen.getByRole('button',{name:'Применить поиск'}));
  await screen.findByText('По выбранным фильтрам задач нет.');expect(screen.queryByText('Задача old')).toBeNull();
  const requested=new URL(String(mockedApi.mock.calls[1][0]),'http://local');expect(requested.searchParams.get('q')).toBe('100%_ товар');expect(requested.searchParams.get('source')).toBe('manual');expect(requested.searchParams.has('cursor')).toBe(false);
 });
 it('не запрашивает список без tasks.read, после initial error даёт повторить запрос',async()=>{
  mockedApi.mockRejectedValueOnce(new Error('Нет соединения')).mockResolvedValueOnce(page([task('retry')]));
  const view=render(<PagedTasksWorkspace user={{...designer,permissions:[]}} revision={1} renderTask={renderTask}/>);expect(mockedApi).not.toHaveBeenCalled();
  view.rerender(<PagedTasksWorkspace user={designer} revision={1} renderTask={renderTask}/>);await screen.findByRole('alert');fireEvent.click(screen.getByRole('button',{name:'Повторить загрузку'}));await waitFor(()=>expect(screen.getByText('Задача retry')).toBeTruthy());
 });
});
