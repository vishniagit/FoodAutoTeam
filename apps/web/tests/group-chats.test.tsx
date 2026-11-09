import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {GroupChats} from '../features/chats/Chats';
import {ChatThread} from '../features/chats/ChatThread';
import {GroupForm,TaskFromMessage} from '../features/chats/ChatForms';
import {mergeMessages,type Chat,type ChatMessage} from '../features/chats/types';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({query:'',push:vi.fn()}));
const session=vi.hoisted(()=>({user:{id:'head-user',tenant_id:'demo',roles:['head'],role_names:{head:'Руководитель',designer:'Дизайнер'},permissions:['tasks.read','tasks.write','team.read']}}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(nav.query),useRouter:()=>({push:nav.push})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session.user}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api);
const chat:Chat={id:'group-a',title:'Запуск гранолы',owner_id:'head',archived:false,version:1,last_event_seq:1,joined:true,muted:false,unread_count:0,last_read_seq:0,last_message:null,can_manage:true,can_send:true,can_join:false,members:[{id:'head',name:'Руководитель',roles:['head'],active:true},{id:'designer',name:'Мария',roles:['designer'],active:true}]};
const message:ChatMessage={id:'m1',chat_id:chat.id,seq:1,event_seq:1,version:1,deleted:false,mine:true,text:'Проверить упаковку',author:'Руководитель',created_at:'2026-11-04T12:00:00Z',edited:false,request_key:'message-key',reply:null,files:[],tasks:[]};
const history={items:[message],before_seq:1,has_more:false,cursor:1,at_latest:true};
function mount(node:React.ReactNode,client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})){
 const view=render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);return {...view,client,replace:(next:React.ReactNode)=>view.rerender(<QueryClientProvider client={client}>{next}</QueryClientProvider>)};
}
function thread(){return <ChatThread chat={chat} modalOpen={false} changed={vi.fn()} onAction={vi.fn()} onJump={vi.fn()} onDenied={vi.fn()}/>}
function fixture(path:string){if(path==='/v2/chats/identity')return {available:true,employee_id:'head',name:'Руководитель',leader:true,can_create:true};if(path.startsWith('/v2/chats?'))return {items:[chat],has_more:false};if(path.includes('/people'))return {items:chat.members,has_more:false};if(path.endsWith('/messages'))return history;if(path.includes('/updates?'))return {items:[],cursor:1,settings_changed:false,has_more:false,task_states:[]};if(path.endsWith('/read'))return {ok:true};if(path==='/v2/chats/group-a')return chat;return {};}
beforeEach(()=>{sessionStorage.clear();nav.query='';nav.push.mockReset();session.user={...session.user,id:'head-user',roles:['head']};request.mockReset().mockImplementation(async path=>fixture(path));});
afterEach(()=>{cleanup();vi.useRealTimers();vi.restoreAllMocks()});

it('requires a personal employee binding before showing chat data',async()=>{
 request.mockResolvedValue({available:false,can_create:false,reason:'Нужен личный вход'});mount(<GroupChats/>);await screen.findByText('Нужен личный вход');expect(screen.queryByRole('button',{name:'Новая группа'})).toBeNull();expect(request.mock.calls).toHaveLength(1);
});

it('creates a group with an explicit participant list and a stable request key',async()=>{
 request.mockImplementation(async(path,method)=>method==='POST'?{id:'new-group'}:fixture(path));const done=vi.fn();mount(<GroupForm employeeId="head" done={done}/>);fireEvent.change(screen.getByLabelText('Название группы'),{target:{value:'Первая партия'}});fireEvent.click(await screen.findByRole('checkbox',{name:'Мария'}));fireEvent.click(screen.getByRole('button',{name:'Создать группу'}));await waitFor(()=>expect(done).toHaveBeenCalledWith('new-group'));expect(request).toHaveBeenCalledWith('/v2/chats','POST',expect.objectContaining({title:'Первая партия',member_ids:['head','designer'],request_key:expect.any(String)}));
});

it('restores the composer draft after leaving and reopening the group',async()=>{
 const view=mount(thread());const input=await screen.findByRole('textbox',{name:'Сообщение в группу'});fireEvent.change(input,{target:{value:'Черновик на завтра'}});await waitFor(()=>expect(Object.values(sessionStorage).join('')).toContain('Черновик на завтра'));view.unmount();mount(thread());await waitFor(()=>expect((screen.getByRole('textbox',{name:'Сообщение в группу'}) as HTMLTextAreaElement).value).toBe('Черновик на завтра'));
});

it('retries the identical send after a lost response without clearing entered text',async()=>{
 let sent=0;request.mockImplementation(async(path,method)=>{if(path.endsWith('/messages')&&method==='POST'){if(++sent===1)throw Object.assign(Error('Ответ потерян'),{status:503});return message}return fixture(path)});
 mount(thread());fireEvent.change(await screen.findByRole('textbox',{name:'Сообщение в группу'}),{target:{value:'Проверить упаковку'}});fireEvent.click(screen.getByRole('button',{name:'Отправить'}));await screen.findByRole('button',{name:'Повторить отправку'});expect((screen.getByRole('textbox',{name:'Сообщение в группу'}) as HTMLTextAreaElement).value).toBe('Проверить упаковку');fireEvent.click(screen.getByRole('button',{name:'Повторить отправку'}));await waitFor(()=>expect(sent).toBe(2));const calls=request.mock.calls.filter(([p,m])=>p.endsWith('/messages')&&m==='POST');expect(calls[0][2]).toEqual(calls[1][2]);
});

it('keeps edited messages and task cards when older responses arrive later',()=>{
 const current={...message,event_seq:5,version:2,text:'Новая версия',tasks:[{id:'task',title:'Задача',status:'open',href:null}]};expect(mergeMessages([current],[message])[0]).toEqual(current);
});

it('creates a task for a different-role participant with the original version',async()=>{
 request.mockResolvedValue({task_id:'task',href:null});mount(<TaskFromMessage chat={chat} message={message} done={vi.fn()}/>);fireEvent.change(screen.getByLabelText('Исполнитель задачи'),{target:{value:'designer'}});fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));await screen.findByText('Задача создана. Её статус будет виден в переписке.');expect(request).toHaveBeenCalledWith('/v2/chats/group-a/messages/m1/tasks','POST',expect.objectContaining({message_version:1,assignee_id:'designer',role:'designer',title:'Проверить упаковку',file_ids:[]}));expect(screen.queryByRole('link',{name:'Открыть задачу'})).toBeNull();
});

it('keeps task fields while explicitly accepting a newer source message',async()=>{
 let attempts=0;request.mockImplementation(async(path,method)=>{if(method==='POST'){if(++attempts===1)throw Object.assign(Error('Источник изменился'),{status:409});return {task_id:'task'}}return {...history,items:[{...message,version:2,event_seq:2,text:'Проверить ещё состав'}]}});
 mount(<TaskFromMessage chat={chat} message={message} done={vi.fn()}/>);fireEvent.change(screen.getByLabelText('Название задачи'),{target:{value:'Мой точный заголовок'}});fireEvent.change(screen.getByLabelText('Исполнитель задачи'),{target:{value:'designer'}});fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));fireEvent.click(await screen.findByRole('button',{name:'Проверить новую версию сообщения'}));fireEvent.click(await screen.findByRole('button',{name:'Использовать новую версию, сохранив поля задачи'}));expect((screen.getByLabelText('Название задачи') as HTMLInputElement).value).toBe('Мой точный заголовок');fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));await waitFor(()=>expect(attempts).toBe(2));expect(request).toHaveBeenLastCalledWith('/v2/chats/group-a/messages/m1/tasks','POST',expect.objectContaining({message_version:2,title:'Мой точный заголовок'}));
});

it('hides stale chat content immediately after access is revoked',async()=>{
 nav.query='chat=group-a';request.mockImplementation(async path=>path==='/v2/chats/group-a'?Promise.reject(Object.assign(Error('Доступ закрыт'),{status:404})):fixture(path));mount(<GroupChats/>);await screen.findByText('Доступ к группе изменился. Переписка и её файлы закрыты.');expect(screen.queryByRole('textbox',{name:'Сообщение в группу'})).toBeNull();
});

it('closes a private task preview and removes its draft when metadata access is revoked',async()=>{
 nav.query='chat=group-a';const view=mount(<GroupChats/>);await screen.findByText('Проверить упаковку');
 fireEvent.change(screen.getByRole('textbox',{name:'Сообщение в группу'}),{target:{value:'Личный черновик'}});
 await waitFor(()=>expect(Object.values(sessionStorage).join('')).toContain('Личный черновик'));
 fireEvent.click(screen.getByRole('button',{name:'Действия сообщения 1'}));fireEvent.click(screen.getByRole('menuitem',{name:'Создать задачу'}));
 await screen.findByRole('dialog',{name:'Задача из сообщения'});
 request.mockImplementation(async path=>path==='/v2/chats/group-a'?Promise.reject(Object.assign(Error('Доступ закрыт'),{status:403})):fixture(path));
 await act(async()=>{await view.client.invalidateQueries({queryKey:['chat-detail']})});
 await waitFor(()=>expect(screen.queryByRole('dialog',{name:'Задача из сообщения'})).toBeNull());
 expect(Object.values(sessionStorage).join('')).not.toContain('Личный черновик');
 expect(screen.queryByRole('log')).toBeNull();
});

it('does not show send controls in an archived group',async()=>{
 mount(<ChatThread chat={{...chat,archived:true,can_send:false}} modalOpen={false} changed={vi.fn()} onAction={vi.fn()} onJump={vi.fn()} onDenied={vi.fn()}/>);await screen.findByText('Группа в архиве. История сохранена.');expect(screen.queryByRole('button',{name:'Отправить'})).toBeNull();
});

it('does not reuse private chat queries after the account changes',async()=>{
 nav.query='chat=group-a';const view=mount(<GroupChats/>);await screen.findByText('Проверить упаковку');session.user={...session.user,id:'another-user'};request.mockImplementation(async()=>({available:false,reason:'Нужен личный вход'}));view.replace(<GroupChats/>);expect(screen.queryByText('Проверить упаковку')).toBeNull();await screen.findByText('Нужен личный вход');
});
