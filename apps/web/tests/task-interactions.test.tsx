import {beforeEach,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Tasks} from '../features/tasks/Tasks';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({query:'view=open',push:vi.fn()}));
const session=vi.hoisted(()=>({roles:['head'],permissions:['tasks.read','tasks.write']}));
vi.mock('next/navigation',()=>({useRouter:()=>({push:nav.push,replace:nav.push}),useSearchParams:()=>new URLSearchParams(nav.query)}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const first={id:'t1',title:'Проверить остатки',status:'open',status_name:'Открыта',priority:'normal',role:'buyer',role_name:'Закупщик',source:'manual',source_name:'Вручную',automatic:false,due_at:'2026-10-13T12:00:00Z',created_at:'2026-10-10T09:00:00Z',bucket:'overdue',overdue_days:1,product:null,href:null,link_label:null,assignee_name:'Анна',version:7,can_update:true,next:'in_progress'};
const second={...first,id:'t2',title:'Ответить поставщику',due_at:'2026-10-20T12:00:00Z',bucket:'later',priority:'high',version:4};
const queue={items:[first,second],closed:false,more:false,closed_days:30,buckets:{overdue:1,today:0,week:0,later:1},roles:[],sources:[]};
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});const tree=()=> <QueryClientProvider client={client}><Tasks/></QueryClientProvider>;const result=render(tree());return {...result,refresh:()=>result.rerender(tree())};}
beforeEach(()=>{nav.query='view=open&layout=list';nav.push.mockReset().mockImplementation((url:string)=>{nav.query=url.split('?')[1]??'';});session.permissions=['tasks.read','tasks.write'];vi.mocked(api).mockReset().mockImplementation(async(path)=>{if(String(path).split('?')[0]==='/v2/tasks')return queue;if(String(path).startsWith('/discussions/'))return {items:[]};if(path==='/v2/tasks/t1')return {...first,assignees:[],history:[],related:[],object_ref:null,checklist:[],checklist_fixed:false,context:{facts:[{label:'Остаток',value:'3 шт.'}],quote:null,title:null,lines:[]}};return {};});});
const openTask=(title:string)=>{const menu=screen.getByRole('button',{name:'Действия: '+title});fireEvent.click(menu);fireEvent.click(within(menu.closest('details')!).getByRole('menuitem',{name:'Открыть'}));};
it('places undated tasks last in the queue without overdue styling',async()=>{
 const undated={...first,id:'none',title:'План без даты',due_at:null,priority:'high'};
 vi.mocked(api).mockResolvedValue({...queue,items:[undated,first,second]});
 const view=mount();const region=await screen.findByRole('region',{name:'Очередь задач'});
 const rows=()=>within(region).getAllByRole('listitem');
 expect(rows().at(-1)?.textContent).toContain('План без даты');
 expect(rows().at(-1)?.textContent).toContain('Без срока');
 expect(rows().at(-1)?.querySelector('[data-overdue="true"]')).toBeNull();
 expect(within(rows().at(-1)!).getByText('Без срока').getAttribute('datetime')).toBeNull();
 fireEvent.change(screen.getByLabelText('Порядок'),{target:{value:'priority'}});view.refresh();
 expect(rows().at(-1)?.textContent).toContain('План без даты');
});
it('loads details only when a task is opened and preserves selection between cards and list',async()=>{
 mount();const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(vi.mocked(api)).not.toHaveBeenCalledWith('/v2/tasks/t1');
 fireEvent.click(within(region).getByRole('checkbox',{name:'Выбрать: Проверить остатки'}));
 fireEvent.click(screen.getByRole('button',{name:'Список'}));
 expect(region.getAttribute('data-layout')).toBe('list');
 expect((within(region).getByRole('checkbox',{name:'Выбрать: Проверить остатки'}) as HTMLInputElement).checked).toBe(true);
 openTask('Проверить остатки');await screen.findByText('3 шт.');
 expect(vi.mocked(api).mock.calls.every(call=>call[1]!=='PATCH')).toBe(true);
});
it('filters status, searches assignees and sorts priority through URL state',async()=>{
 const view=mount();await screen.findByRole('region',{name:'Очередь задач'});
 expect(screen.getByRole('link',{name:'Экспорт CSV'}).getAttribute('href')).toBe('/api/v2/tasks/export?view=open');
 fireEvent.change(screen.getByLabelText('Порядок'),{target:{value:'priority'}});view.refresh();
 expect(within(screen.getByRole('region',{name:'Очередь задач'})).getAllByRole('listitem')[0].textContent).toContain('Ответить поставщику');
 fireEvent.change(screen.getByLabelText('Статус'),{target:{value:'waiting'}});view.refresh();
 expect(screen.getByText('Задач с такими условиями нет')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Сбросить фильтры'}));view.refresh();
 fireEvent.change(screen.getByLabelText('Поиск'),{target:{value:'Анна'}});fireEvent.keyDown(screen.getByLabelText('Поиск'),{key:'Enter'});view.refresh();
 expect(await screen.findByText(/^Найдено: 2/)).toBeTruthy();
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
it('keeps task details available without granting editing controls',async()=>{
 session.permissions=['tasks.read'];mount();const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(within(region).queryByRole('checkbox')).toBeNull();expect(screen.queryByRole('button',{name:'Создать задачу'})).toBeNull();expect(within(region).queryByRole('button',{name:'Взять в работу'})).toBeNull();
 const menu=within(region).getByRole('button',{name:'Действия: Проверить остатки'}).closest('details')!;expect(within(menu).getAllByRole('menuitem').map(item=>item.textContent)).toEqual(['Открыть']);
 openTask('Проверить остатки');await screen.findByText('3 шт.');
});
it('provides a useful exit from an empty closed queue and clears closed-only status',async()=>{
 nav.query='view=closed&status=done';vi.mocked(api).mockResolvedValue({...queue,items:[],closed:true});const view=mount();
 await screen.findByText('Задач с такими условиями нет');fireEvent.click(screen.getByRole('button',{name:'Все открытые задачи'}));
 expect(nav.push).toHaveBeenLastCalledWith('/tasks?view=open');view.refresh();expect(((await screen.findByLabelText('Статус')) as HTMLSelectElement).value).toBe('');
});
it('defaults to kanban, switches to list and back and searches immediately across statuses and assignees',async()=>{
 nav.query='';const progress={...second,id:'t3',title:'Согласовать дизайн',status:'in_progress',status_name:'В работе',assignee_name:'Мария',next:'waiting'};
 vi.mocked(api).mockResolvedValue({...queue,items:[first,second,progress]});mount();
 const region=await screen.findByRole('region',{name:'Очередь задач'});
 expect(region.getAttribute('data-layout')).toBe('board');fireEvent.click(screen.getByRole('button',{name:'Список'}));expect(region.getAttribute('data-layout')).toBe('list');fireEvent.click(screen.getByRole('button',{name:'Доска'}));expect(region.getAttribute('data-layout')).toBe('board');expect(within(region).getAllByRole('listitem')).toHaveLength(3);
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
 vi.mocked(api).mockResolvedValue({...queue,items});mount();const region=await screen.findByRole('region',{name:'Очередь задач'});fireEvent.click(screen.getByRole('button',{name:'Доска'}));
 expect(within(within(region).getByRole('region',{name:'В работе'})).getByText('Задача в работе')).toBeTruthy();
 expect(within(region).getAllByRole('listitem')).toHaveLength(51);
 fireEvent.click(screen.getByRole('button',{name:'Показать ещё задачи · осталось 5'}));expect(within(region).getAllByRole('listitem')).toHaveLength(56);
});

it('drags an editable card only to an allowed column and saves its current version',async()=>{
 nav.query='';let items=[first,second];vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PATCH'){items=items.map(t=>t.id==='t1'?{...t,status:'in_progress',status_name:'В работе',version:8}:t);return {};}return {...queue,items};});
 mount();const board=await screen.findByRole('region',{name:'Доска по статусам'});const card=within(board).getByText(first.title).closest('li')!;
 expect(card.getAttribute('draggable')).toBe('true');
 const dataTransfer={setData:vi.fn(),getData:()=>first.id,effectAllowed:'',dropEffect:''};fireEvent.dragStart(card,{dataTransfer});
 const target=within(board).getByRole('region',{name:'В работе'});expect(target.getAttribute('data-drop-allowed')).toBe('true');
 const waiting=within(board).getByRole('region',{name:'На согласовании'});expect(waiting.getAttribute('data-drop-allowed')).toBe('false');fireEvent.drop(waiting,{dataTransfer});expect(vi.mocked(api).mock.calls.filter(c=>c[1]==='PATCH')).toHaveLength(0);
 fireEvent.dragStart(card,{dataTransfer});fireEvent.dragOver(target,{dataTransfer});fireEvent.drop(target,{dataTransfer});
 await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalledWith('/tasks/t1','PATCH',{version:7,status:'in_progress'}));
 await waitFor(()=>expect(within(target).getByText(first.title)).toBeTruthy());expect(within(board).getByRole('region',{name:'К выполнению'}).textContent).not.toContain(first.title);
});
it('supports keyboard and mobile status selection and protects approval permission',async()=>{
 nav.query='';const waiting={...first,status:'waiting',status_name:'На согласовании',next:null};vi.mocked(api).mockResolvedValue({...queue,items:[waiting]});mount();
 const menu=await screen.findByRole('button',{name:'Действия: '+first.title});fireEvent.click(menu);expect(screen.queryByRole('menuitem',{name:'Завершена'})).toBeNull();
 expect(screen.getByRole('menuitem',{name:'В работе'})).toBeTruthy();fireEvent.click(within(menu.closest('details')!).getByRole('menuitem',{name:'В работе'}));
 await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalledWith('/tasks/t1','PATCH',{version:7,status:'in_progress'}));
});
it('does not enable dragging or status selection for read-only users',async()=>{
 nav.query='';session.permissions=['tasks.read'];mount();const board=await screen.findByRole('region',{name:'Доска по статусам'});expect(within(board).getByText(first.title).closest('li')?.getAttribute('draggable')).toBe('false');expect(within(board).queryByRole('combobox')).toBeNull();
});
it('keeps the card in place and shows the server error after a rejected move',async()=>{
 nav.query='';vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PATCH')throw new Error('Задача изменилась. Обновите страницу');return queue;});mount();
 const menu=await screen.findByRole('button',{name:'Действия: '+first.title});fireEvent.click(menu);fireEvent.click(within(menu.closest('details')!).getByRole('menuitem',{name:'В работе'}));
 await screen.findByText('Задача изменилась. Обновите страницу');expect(within(screen.getByRole('region',{name:'К выполнению'})).getByText(first.title)).toBeTruthy();
});
it('loads completed cards into the final kanban column',async()=>{
 nav.query='';const done={...second,id:'done',title:'Готовая задача',status:'done',status_name:'Завершена',closed_at:new Date().toISOString(),can_update:false,next:null};
 vi.mocked(api).mockImplementation(async(path)=>String(path).includes('closed=true')?{...queue,items:[done],closed:true}:queue);mount();
 await screen.findByText('Готовая задача');expect(within(screen.getByRole('region',{name:'Завершена'})).getByText('Готовая задача')).toBeTruthy();
});
it('shows only the last seven days in Done and expands older completed tasks explicitly',async()=>{
 nav.query='';const recent={...second,id:'recent',title:'Недавно завершена',status:'done',status_name:'Завершена',closed_at:new Date().toISOString(),can_update:false},old={...recent,id:'old',title:'Давно завершена',closed_at:'2000-01-01T00:00:00Z'};
 vi.mocked(api).mockImplementation(async path=>String(path).includes('closed=true')?{...queue,items:[recent,old],total:2,closed:true}:queue);mount();await screen.findByText('Недавно завершена');expect(screen.queryByText('Давно завершена')).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Показать все 2'}));await screen.findByText('Давно завершена');fireEvent.click(screen.getByRole('button',{name:'Только за 7 дней'}));expect(screen.queryByText('Давно завершена')).toBeNull();
});
it('offers one load-more action when both hidden cards and server pages remain',async()=>{
 nav.query='';vi.mocked(api).mockImplementation(async path=>String(path).includes('closed=true')?{...queue,items:[],more:true}:({...queue,total:100,more:true,items:Array.from({length:55},(_,index)=>({...first,id:'t-'+index,title:'Задача '+index}))}));mount();await screen.findByText('Задача 0');expect(screen.getAllByRole('button',{name:/^Показать ещё задачи/})).toHaveLength(1);expect(screen.getByText('100 открытых')).toBeTruthy();expect(screen.queryByText(/Загрузить ещё задачи/)).toBeNull();
});
it('uses readable source and Ozon names without rewriting stored tasks on read',async()=>{
 nav.query='';vi.mocked(api).mockResolvedValue({...queue,items:[{...first,title:'Проверить OZON',source_name:'Нет в наличии (прежняя версия)'}]});mount();await screen.findByText('Проверить Ozon');expect(screen.getByText('Нет в наличии')).toBeTruthy();expect(screen.queryByText(/прежняя версия/)).toBeNull();expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});
it('waits for refreshed columns before allowing another move',async()=>{
 nav.query='';let patched=false;let release!:()=>void;const refreshed=new Promise<void>(resolve=>{release=resolve;});
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PATCH'){patched=true;return {};}if(String(path).includes('closed=true'))return {...queue,items:[]};if(patched){await refreshed;return {...queue,items:[{...first,status:'in_progress',status_name:'В работе',version:8}]};}return {...queue,items:[first]};});
 mount();const menu=await screen.findByRole('button',{name:'Действия: '+first.title});fireEvent.click(menu);fireEvent.click(within(menu.closest('details')!).getByRole('menuitem',{name:'В работе'}));
 await waitFor(()=>expect(patched).toBe(true));expect(menu.getAttribute('aria-disabled')).toBe('true');release();
 await waitFor(()=>expect(screen.getByRole('button',{name:'Действия: '+first.title}).getAttribute('aria-disabled')).toBeNull());
 expect(within(screen.getByRole('region',{name:'В работе'})).getByText(first.title)).toBeTruthy();
});

it('synchronizes live search to the address before another workspace tab is clicked',async()=>{
 nav.query='scope=team&layout=list&view=open';mount();await screen.findByRole('region',{name:'Очередь задач'});
 fireEvent.change(screen.getByLabelText('Поиск'),{target:{value:'проверить остатки'}});
 const url=new URL(window.location.href);expect(url.pathname).toBe('/tasks');expect(url.searchParams.get('q')).toBe('проверить остатки');expect(url.searchParams.get('scope')).toBe('team');expect(url.searchParams.get('layout')).toBe('list');
});
