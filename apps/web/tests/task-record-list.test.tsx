import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {PagedTasksWorkspace,type TaskItem} from '../components/PagedTasksWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const user:User={roles:['head'],permissions:['tasks.read'],role_names:{},demo:true};
const task:TaskItem={id:'t1',title:'Согласовать упаковку',role:'designer',status:'waiting',priority:'high',source:'manual',due_at:'2026-10-09T10:00:00Z',version:3,assignee_id:null,assignee_name:null,can_update:false,object_ref:'',type_code:null,checklist:[],sla_snapshot:{}};
const page={items:[task],next_cursor:null,has_more:false,limit:25,as_of:'2026-10-06T10:00:00Z',consistency:'current_rows',cursor_signed:false};
beforeEach(()=>{vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue(page);});
describe('task records workspace',()=>{
 it('opens the selected real task with its current version and existing actions',async()=>{
  const actions=vi.fn((value:TaskItem)=><button>Действия {value.id}</button>);
  render(<PagedTasksWorkspace user={user} revision={0} renderTask={actions}/>);
  const row=await screen.findByRole('button',{name:task.title});expect(actions).not.toHaveBeenCalled();
  fireEvent.click(row);const dialog=screen.getByRole('dialog',{name:'Карточка задачи'});
  expect(within(dialog).getByText('3')).toBeTruthy();expect(within(dialog).getByRole('button',{name:'Действия t1'})).toBeTruthy();
  expect(vi.mocked(api)).toHaveBeenCalledTimes(1);
 });
 it('changes list to board using the same already loaded records',async()=>{
  render(<PagedTasksWorkspace user={user} revision={0} renderTask={value=><span>{value.title}</span>}/>);
  await screen.findByRole('table');fireEvent.click(screen.getByRole('button',{name:'Доска'}));
  expect(screen.queryByRole('table')).toBeNull();expect(screen.getByRole('heading',{name:/В ожидании/})).toBeTruthy();
  expect(screen.getByRole('heading',{name:/К выполнению/})).toBeTruthy();
  expect(screen.getByRole('heading',{name:/В работе/})).toBeTruthy();
  expect(screen.getAllByText('Нет задач')).toHaveLength(3);
  expect(vi.mocked(api)).toHaveBeenCalledTimes(1);
 });
 it('applies status filters to bounded server reads instead of filtering a loaded subset',async()=>{
  render(<PagedTasksWorkspace user={user} revision={0} renderTask={value=><span>{value.title}</span>}/>);
  await screen.findByRole('table');fireEvent.change(screen.getByRole('combobox',{name:'Статус задачи'}),{target:{value:'waiting'}});
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([url])=>url==='/tasks-page?limit=25&status=waiting')).toBe(true));
  expect(vi.mocked(api).mock.calls.some(([,method])=>method&&method!=='GET')).toBe(false);
 });
});
