import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {TeamTaskMessenger} from '../components/TeamTaskMessenger';
import {DiscussionThread} from '../components/DiscussionThread';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const user:User={roles:['head'],permissions:['tasks.read','tasks.write','approvals.read','approvals.create','approvals.decide'],role_names:{},demo:false};
const task={id:'t1',title:'Проверить поставку',role:'buyer',status:'open',priority:'normal',source:'manual',due_at:'2026-10-11T10:00:00Z',version:2,assignee_id:null,assignee_name:null,can_update:true,object_ref:'',type_code:null,checklist:[],sla_snapshot:{}};
const approval={id:'a1',title:'Утвердить договор',description:'Условия поставки',route:['head'],pending_roles:['head'],status:'pending',version:4,object_version:3,can_decide:true,object_current:true,policy_current:true,decisions:[],snapshot:{reference:'Договор № 1'}};
const empty={items:[],has_more:false,next_before:null};
beforeEach(()=>{vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async path=>path.startsWith('/tasks-page?')?{items:[task],has_more:false,next_cursor:null}:path==='/approvals'?[approval]:empty);});
const view=()=>render(<TeamTaskMessenger user={user} revision={0} renderTask={item=><p>Карточка задачи: {item.title}</p>} notify={()=>{}} onChange={async()=>{}}/>);
describe('team task messenger',()=>{
 it('orders undated tasks after dated tasks and approvals and labels their deadline',async()=>{
  vi.mocked(api).mockImplementation(async path=>path.startsWith('/tasks-page?')?{items:[{...task,id:'none',title:'План без даты',due_at:null},task],has_more:false,next_cursor:null}:path==='/approvals'?[{...approval,created_at:'2026-10-12T10:00:00Z'}]:empty);
  view();await screen.findByRole('button',{name:'Задача: План без даты'});
  const cards=screen.getAllByRole('button',{name:/^(Задача|Согласование):/});
  expect(cards.map(card=>card.getAttribute('aria-label'))).toEqual(['Задача: Проверить поставку','Согласование: Утвердить договор','Задача: План без даты']);
  expect(cards.at(-1)?.textContent).toContain('Без срока');
 });
 it('joins task and approval cards with contextual discussion',async()=>{
  view();fireEvent.click(await screen.findByRole('button',{name:/Задача: Проверить поставку/}));
  expect(screen.getByText('Карточка задачи: Проверить поставку')).toBeTruthy();await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path==='/discussions/task/t1')).toBe(true));
  fireEvent.click(screen.getByRole('button',{name:/Согласование: Утвердить договор/}));
  expect(screen.getByRole('button',{name:'Утвердить шаг'})).toBeTruthy();await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path==='/discussions/approval/a1')).toBe(true));
 });
 it('passes the selected approval version and role to the existing decision API',async()=>{
  view();fireEvent.click(await screen.findByRole('button',{name:/Согласование: Утвердить договор/}));
  fireEvent.change(screen.getByRole('textbox',{name:'Комментарий к решению'}),{target:{value:'Подтверждаю'}});
  fireEvent.click(screen.getByRole('button',{name:'Утвердить шаг'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls).toContainEqual(['/approvals/a1/decision','POST',{version:4,decision:'approve',comment:'Подтверждаю',role:'head'}]));
 });
 it('retries an uncertain message with the same idempotency key',async()=>{
  let count=0;vi.mocked(api).mockImplementation(async (_path,method,body)=>{if(method==='POST'){if(count++===0)throw Error('Сеть недоступна');return {id:'m1',actor_label:'Руководитель',created_at:'2026-10-10T10:00:00Z',...(body as object)};}return empty;});
  render(<DiscussionThread user={user} kind="task" identity="t1"/>);await screen.findByText('Обсудите детали, задайте вопрос или сообщите о результате.');
  fireEvent.change(screen.getByRole('textbox',{name:'Сообщение команде'}),{target:{value:'Проверим сроки'}});fireEvent.click(screen.getByRole('button',{name:'Отправить'}));
  await screen.findByText('Сеть недоступна');fireEvent.click(screen.getByRole('button',{name:'Повторить отправку'}));
  await screen.findByText('Проверим сроки');const posts=vi.mocked(api).mock.calls.filter(([,method])=>method==='POST');expect(posts).toHaveLength(2);expect(posts[0][2]).toEqual(posts[1][2]);
 });
 it('opens a notification target that is outside the first task page',async()=>{
  vi.mocked(api).mockImplementation(async path=>path==='/discussions/objects/task/older'?{...task,id:'older',title:'Ранее созданная задача'}:path.startsWith('/tasks-page?')?{items:[],has_more:false,next_cursor:null}:path==='/approvals'?[]:empty);
  render(<TeamTaskMessenger user={user} revision={0} initialTarget={{kind:'task',id:'older'}} renderTask={item=><p>{item.title}</p>} notify={()=>{}} onChange={async()=>{}}/>);
  await screen.findByRole('heading',{name:'Ранее созданная задача'});expect(screen.getByRole('region',{name:'Обсуждение команды'})).toBeTruthy();
 });
});
