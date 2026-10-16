import {beforeEach,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Tasks} from '../features/tasks/Tasks';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({query:'view=open',push:vi.fn()}));
const session=vi.hoisted(()=>({roles:['head'],permissions:['tasks.read','tasks.write']}));
vi.mock('next/navigation',()=>({useRouter:()=>({push:nav.push}),useSearchParams:()=>new URLSearchParams(nav.query)}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const first={id:'t1',title:'Проверить остатки',status:'open',status_name:'Открыта',priority:'normal',role:'buyer',role_name:'Закупщик',source:'manual',source_name:'Вручную',automatic:false,due_at:'2026-10-13T12:00:00Z',created_at:'2026-10-10T09:00:00Z',bucket:'overdue',overdue_days:1,product:null,href:null,link_label:null,assignee_name:'Анна',version:7,can_update:true,next:'in_progress'};
const second={...first,id:'t2',title:'Ответить поставщику',due_at:'2026-10-20T12:00:00Z',bucket:'later',priority:'high',version:4};
const queue={items:[first,second],closed:false,more:false,closed_days:30,buckets:{overdue:1,today:0,week:0,later:1},roles:[],sources:[]};
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});const tree=()=> <QueryClientProvider client={client}><Tasks/></QueryClientProvider>;const result=render(tree());return {...result,refresh:()=>result.rerender(tree())};}
beforeEach(()=>{nav.query='view=open';nav.push.mockReset().mockImplementation((url:string)=>{nav.query=url.split('?')[1]??'';});session.permissions=['tasks.read','tasks.write'];vi.mocked(api).mockReset().mockImplementation(async(path)=>{if(path==='/v2/tasks')return queue;if(path==='/v2/tasks/t1')return {...first,context:{facts:[{label:'Остаток',value:'3 шт.'}],quote:null,title:null,lines:[]}};return {};});});
it('loads context only when expanded and preserves selection between cards and list',async()=>{
 mount();const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(vi.mocked(api)).not.toHaveBeenCalledWith('/v2/tasks/t1');
 fireEvent.click(within(region).getByRole('checkbox',{name:'Выбрать: Проверить остатки'}));
 fireEvent.click(screen.getByRole('button',{name:'Список'}));
 expect(region.getAttribute('data-layout')).toBe('list');
 expect((within(region).getByRole('checkbox',{name:'Выбрать: Проверить остатки'}) as HTMLInputElement).checked).toBe(true);
 const details=within(region).getAllByRole('button',{name:'Детали'})[0];fireEvent.click(details);
 await screen.findByText('3 шт.');expect(details.getAttribute('aria-expanded')).toBe('true');
 expect(vi.mocked(api).mock.calls.every(call=>call[1]!=='PATCH')).toBe(true);
 fireEvent.click(details);expect(screen.queryByText('3 шт.')).toBeNull();
});
it('filters status, searches assignees and sorts priority through URL state',async()=>{
 const view=mount();await screen.findByRole('region',{name:'Очередь задач'});
 fireEvent.change(screen.getByLabelText('Порядок'),{target:{value:'priority'}});view.refresh();
 expect(within(screen.getByRole('region',{name:'Очередь задач'})).getAllByRole('listitem')[0].textContent).toContain('Ответить поставщику');
 fireEvent.change(screen.getByLabelText('Статус'),{target:{value:'waiting'}});view.refresh();
 expect(screen.getByText('Задач с такими условиями нет')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Сбросить фильтры'}));view.refresh();
 fireEvent.change(screen.getByLabelText('Поиск'),{target:{value:'Анна'}});fireEvent.keyDown(screen.getByLabelText('Поиск'),{key:'Enter'});view.refresh();
 expect(screen.getByText('Найдено: 2')).toBeTruthy();
});
it('locks bulk changes, submits versions and reports partial failure',async()=>{
 let release!:()=>void;const pending=new Promise<void>(resolve=>{release=resolve;});
 vi.mocked(api).mockImplementation(async(path,method,body)=>{if(method==='PATCH'){expect(body).toEqual({version:path==='/tasks/t1'?7:4,status:'in_progress'});await pending;if(path==='/tasks/t2')throw new Error('Conflict');return {};}return queue;});
 mount();await screen.findByRole('region',{name:'Очередь задач'});fireEvent.click(screen.getByLabelText('Выбрать все на экране'));
 const run=screen.getAllByRole('button',{name:'Взять в работу'})[0];fireEvent.click(run);fireEvent.click(run);
 expect((run as HTMLButtonElement).disabled).toBe(true);expect(vi.mocked(api).mock.calls.filter(c=>c[1]==='PATCH')).toHaveLength(1);
 release();await screen.findByText('Изменено задач: 1, не удалось: 1 — проверьте актуальный статус и повторите');
 await waitFor(()=>expect(vi.mocked(api).mock.calls.filter(c=>c[1]==='PATCH')).toHaveLength(2));
});
it('keeps preview available without granting editing controls',async()=>{
 session.permissions=['tasks.read'];mount();const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(within(region).queryByRole('checkbox')).toBeNull();expect(screen.queryByRole('button',{name:'Создать задачу'})).toBeNull();expect(within(region).queryByRole('button',{name:'Взять в работу'})).toBeNull();
 fireEvent.click(within(region).getAllByRole('button',{name:'Детали'})[0]);await screen.findByText('3 шт.');
});
it('provides a useful exit from an empty closed queue and clears closed-only status',async()=>{
 nav.query='view=closed&status=done';vi.mocked(api).mockResolvedValue({...queue,items:[],closed:true});const view=mount();
 await screen.findByText('Задач с такими условиями нет');fireEvent.click(screen.getByRole('button',{name:'Все открытые задачи'}));
 expect(nav.push).toHaveBeenLastCalledWith('/tasks?view=open');view.refresh();expect(((await screen.findByLabelText('Статус')) as HTMLSelectElement).value).toBe('');
});
it('opens the full board and searches immediately across statuses and assignees',async()=>{
 nav.query='';const progress={...second,id:'t3',title:'Согласовать дизайн',status:'in_progress',status_name:'В работе',assignee_name:'Мария',next:'waiting'};
 vi.mocked(api).mockResolvedValue({...queue,items:[first,second,progress]});mount();
 const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(region.getAttribute('data-layout')).toBe('board');expect(within(region).getAllByRole('listitem')).toHaveLength(3);
 expect(within(within(region).getByRole('region',{name:'В работе'})).getByText('Согласовать дизайн')).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Поиск'),{target:{value:'Мария'}});expect(within(region).getAllByRole('listitem')).toHaveLength(1);expect(within(region).queryByText('Проверить остатки')).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Очистить поиск: Поиск'}));expect(within(region).getAllByRole('listitem')).toHaveLength(3);
 expect(vi.mocked(api).mock.calls.some(call=>call[1]==='PATCH')).toBe(false);
});
it('combines live search with the selected urgency and resets both',async()=>{
 nav.query='view=overdue';const view=mount();const region=await screen.findByRole('region',{name:'Очередь задач'});expect(within(region).getAllByRole('listitem')).toHaveLength(1);
 fireEvent.change(screen.getByLabelText('Поиск'),{target:{value:'Ответить'}});expect(screen.getByText('Задач с такими условиями нет')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Сбросить фильтры'}));view.refresh();expect((screen.getByLabelText('Поиск') as HTMLInputElement).value).toBe('');expect(within(screen.getByRole('region',{name:'Очередь задач'})).getAllByRole('listitem')).toHaveLength(2);
});
it('shows exact dates, ownership and checklist progress without loading each task detail',async()=>{
 vi.mocked(api).mockResolvedValue({...queue,items:[{...first,progress:{done:1,total:3,next:'Согласовать количество'}}]});mount();
 const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(within(region).getByText('Срок выполнения')).toBeTruthy();expect(within(region).getByText('Ответственный')).toBeTruthy();expect(within(region).getByText('Анна')).toBeTruthy();
 expect(within(region).getByText('Согласовать количество')).toBeTruthy();
 const progress=within(region).getByRole('progressbar',{name:'Выполнение: Проверить остатки'});
 expect(progress.getAttribute('aria-valuenow')).toBe('1');expect(progress.getAttribute('aria-valuemax')).toBe('3');
 expect(vi.mocked(api).mock.calls.filter(call=>String(call[0]).startsWith('/v2/tasks/'))).toHaveLength(0);
});
it('keeps later workflow columns visible when the first fifty tasks are open',async()=>{
 const items=[...Array.from({length:55},(_,i)=>({...first,id:'open-'+i,title:'Проверка '+i})),{...second,id:'progress',status:'in_progress',title:'Задача в работе',status_name:'В работе'}];
 vi.mocked(api).mockResolvedValue({...queue,items});mount();const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(within(within(region).getByRole('region',{name:'В работе'})).getByText('Задача в работе')).toBeTruthy();
 expect(within(region).getAllByRole('listitem')).toHaveLength(51);
 fireEvent.click(screen.getByRole('button',{name:'Показать ещё задачи · осталось 5'}));expect(within(region).getAllByRole('listitem')).toHaveLength(56);
});
