import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import Home from '../components/Workspace';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/RoleDashboardWorkspace',()=>({RoleDashboardWorkspace:()=> <p>Обзор готов</p>}));
vi.mock('../components/DashboardHistoryWorkspace',()=>({DashboardHistoryWorkspace:()=>null}));
describe('assignment from a selected task record',()=>{
 it('opens assignment from the inline messenger card',async()=>{
  vi.spyOn(window,'scrollTo').mockImplementation(()=>{});
  const user={roles:['head'],permissions:['tasks.read','tasks.write','team.read','team.write'],role_names:{},demo:false};
  const task={id:'task1',title:'Проверить поставку',role:'head',status:'open',priority:'normal',source:'manual',due_at:'2026-10-09T10:00:00Z',version:4,assignee_id:null,assignee_name:null,can_update:true,object_ref:'',type_code:null,checklist:[],sla_snapshot:{}};
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/tasks-page?')?{items:[task],has_more:false,next_cursor:null,as_of:'2026-10-06T10:00:00Z'}:path.startsWith('/discussions/task/')?{items:[],has_more:false,next_before:null}:path.startsWith('/employee-options?')?{items:[],has_more:false,next_cursor:null}:{});
  render(<Home/>);await screen.findByText('Обзор готов');fireEvent.click(screen.getByRole('button',{name:'Командная работа'}));
  fireEvent.click(await screen.findByRole('button',{name:/Проверить поставку/}));
  const record=screen.getByRole('region',{name:'Карточка командной работы'});expect(document.querySelector<HTMLElement>('.shell')?.inert).not.toBe(true);
  fireEvent.click(within(record).getByRole('button',{name:'Выбрать исполнителя'}));
  const assignment=await screen.findByRole('dialog',{name:'Назначение исполнителя'});
  expect(screen.queryByRole('dialog',{name:'Карточка задачи'})).toBeNull();expect(document.querySelector<HTMLElement>('.shell')?.inert).toBe(true);
  expect(within(assignment).getByRole('textbox',{name:'Поиск исполнителя'})).toBeTruthy();
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith('/employee-options?'))).toBe(true));
  expect(vi.mocked(api).mock.calls.some(([,method])=>method&&method!=='GET')).toBe(false);
 });
});
