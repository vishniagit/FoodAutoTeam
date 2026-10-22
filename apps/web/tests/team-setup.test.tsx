import {fireEvent,render,screen} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {TeamSetup} from '../features/team/TeamSetup';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({id:'local:synthetic-owner',tenant_id:'demo',roles:['admin'],permissions:['team.write'],demo:false}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('setup=1')}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const status={can_invite:true,has_profile:false,eligible_people:0,unassigned:4,roles:[{key:'admin',name:'Администратор'},{key:'buyer',name:'Закупщик'}],queues:[{role:'buyer',name:'Закупщик',count:4,owners:0}],items:[]};
const invite={id:'synthetic-member',version:1,account_version:2,login:'member',setup_path:'/login#setup=synthetic-invitation&login=member',expires_at:'2026-10-25T12:00:00Z'};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><TeamSetup/></QueryClientProvider>)}
beforeEach(()=>{session.id='local:synthetic-owner';session.demo=false;vi.mocked(api).mockReset().mockImplementation(async path=>path==='/v2/team/setup'?status:{});vi.spyOn(window,'confirm').mockReturnValue(true)});

it('explains the public identity restriction instead of exposing invitation controls',async()=>{
 session.id='demo:head';session.demo=true;
 vi.mocked(api).mockResolvedValue({...status,can_invite:false});mount();await screen.findByRole('link',{name:'Личный вход'});
 expect(screen.queryByRole('button',{name:'Создать приглашение'})).toBeNull();expect(screen.queryByLabelText('Логин сотрудника')).toBeNull();
});
it('preserves both drafts when switching steps and sends exactly the selected roles',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>method==='POST'?invite:status);mount();
 await screen.findByLabelText('Ваше имя');fireEvent.change(screen.getByLabelText('Ваше имя'),{target:{value:'Synthetic owner'}});
 fireEvent.click(screen.getByRole('button',{name:'Пригласить сотрудника'}));
 fireEvent.change(screen.getByLabelText('Имя сотрудника'),{target:{value:'Synthetic member'}});fireEvent.change(screen.getByLabelText('Логин сотрудника'),{target:{value:'member'}});
 fireEvent.click(screen.getByRole('checkbox',{name:'Закупщик'}));
 fireEvent.click(screen.getByRole('button',{name:'Мой рабочий профиль'}));expect((screen.getByLabelText('Ваше имя') as HTMLInputElement).value).toBe('Synthetic owner');
 expect((screen.getByRole('checkbox',{name:'Администратор'}) as HTMLInputElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Пригласить сотрудника'}));expect((screen.getByLabelText('Имя сотрудника') as HTMLInputElement).value).toBe('Synthetic member');
 fireEvent.click(screen.getByRole('button',{name:'Создать приглашение'}));
 await screen.findByRole('heading',{name:'Приглашение для member'});
 const calls=vi.mocked(api).mock.calls.filter(([,method])=>method==='POST');expect(calls).toHaveLength(1);expect(calls[0][2]).toMatchObject({name:'Synthetic member',login:'member',roles:['buyer']});
 const secret=screen.getByLabelText('Ссылка установки пароля');expect(secret.closest('[data-sensitive]')).toBeTruthy();
 expect((secret as HTMLTextAreaElement).value).toContain('#setup=synthetic-invitation&login=member');
 fireEvent.click(screen.getByRole('button',{name:'Скрыть ссылку'}));expect(screen.queryByLabelText('Ссылка установки пароля')).toBeNull();
});
it('uses both versions when renewing a pending invitation and keeps errors visible',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>method==='POST'?invite:{...status,has_profile:true,items:[{id:invite.id,version:3,account_version:4,name:'Synthetic pending',active:true,personal:true,pending:true,eligible:false,roles:['buyer'],login:'member'}]});
 mount();await screen.findByText('Входы сотрудников · 1');fireEvent.click(screen.getByText('Входы сотрудников · 1'));
 fireEvent.click(screen.getByRole('button',{name:'Новая ссылка'}));await screen.findByText('Новая ссылка готова. Предыдущая больше не действует.');
 expect(vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/invitation'))?.[2]).toEqual({version:3,account_version:4});
});
it('creates the owner profile with the retained admin role and reports assignments',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>method==='POST'?{assigned:4}:status);mount();await screen.findByLabelText('Ваше имя');
 fireEvent.change(screen.getByLabelText('Ваше имя'),{target:{value:'Synthetic owner'}});fireEvent.click(screen.getByRole('checkbox',{name:'Закупщик'}));
 fireEvent.click(screen.getByRole('button',{name:'Добавить профиль и назначить задачи'}));await screen.findByText('Рабочий профиль добавлен. Назначено задач: 4.');
 expect(vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/self'))?.[2]).toEqual({name:'Synthetic owner',roles:['admin','buyer']});
});
