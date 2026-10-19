import {fireEvent,render,screen,within,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Recurring} from '../features/tasks/Recurring';
import {api} from '../lib/api';
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['tasks.write','catalog.read']})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const schedule={id:'repeat',title:'Сверить остатки',role:'buyer',role_name:'Закупщик',priority:'normal',every:'week',weekday:0,monthday:null,due_days:0,active:true,next_on:null,described:'Каждый понедельник',version:7,steps:[],product:null,open_task:null};
beforeEach(()=>{vi.mocked(api).mockReset().mockResolvedValue({items:[schedule],can_write:true})});
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Recurring/></QueryClientProvider>)}
it('does not label an active schedule without a calculated run as stopped',async()=>{mount();await screen.findByText('Следующий запуск ещё не рассчитан');expect(screen.queryByText('Остановлена')).toBeNull()});
it('explains oversized checklists and never silently truncates them',async()=>{mount();fireEvent.click(await screen.findByRole('button',{name:'Изменить'}));const d=screen.getByRole('dialog');fireEvent.change(within(d).getByLabelText(/Шаги, по одному/),{target:{value:Array.from({length:31},(_,i)=>'Шаг '+i).join('\n')}});await within(d).findByText(/Не больше 30 шагов/);expect(within(d).getByRole('button',{name:'Сохранить'}).matches(':disabled')).toBe(true);fireEvent.submit(within(d).getByLabelText('Что сделать').closest('form')!);expect(vi.mocked(api).mock.calls.some(([,method])=>method==='PUT')).toBe(false);fireEvent.change(within(d).getByLabelText(/Шаги, по одному/),{target:{value:'Сверить остатки'}});await waitFor(()=>expect(within(d).getByRole('button',{name:'Сохранить'}).matches(':disabled')).toBe(false));fireEvent.click(within(d).getByRole('button',{name:'Сохранить'}));await vi.waitFor(()=>expect(vi.mocked(api).mock.calls.find(([,method])=>method==='PUT')?.[2]).toMatchObject({version:7,steps:['Сверить остатки']}))});
