import {beforeEach,expect,it,vi} from 'vitest';
import {render,screen,within,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {MyDay,type Day} from '../features/workspace/MyDay';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({permissions:['tasks.read','tasks.write','catalog.read','finance.read','procurement.read','integrations.read','approvals.read'],roles:['head'],role_names:{head:'Руководитель'}}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const task={id:'team',title:'Задача другого сотрудника',due_at:'2099-01-01T12:00:00Z',status:'open',source:'manual'};
const personal={...task,id:'mine',title:'Подготовить запуск'};
const day:Day={tasks:[task],signals:[],decisions:[],approvals:[],kpis:[],integrations:[],generated_at:'2026-10-20T08:00:00Z'};
function mount(data:Day,attention={total:0,kinds:[] as {key:string;count:number}[]}){
 vi.mocked(api).mockImplementation(async(path)=>{
  if(path==='/v2/me/day')return data;
  if(path.startsWith('/v2/tasks?'))return {items:[personal],total:12};
  if(path.startsWith('/v2/products/attention'))return attention;
  if(path.startsWith('/v2/me/metrics'))return {since:'2026-09-20',until:'2026-10-19'};
  throw new Error('Unexpected read: '+path);
 });
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 return render(<QueryClientProvider client={client}><MyDay/></QueryClientProvider>);
}
beforeEach(()=>{vi.mocked(api).mockReset();session.permissions=['tasks.read','tasks.write','catalog.read','finance.read','procurement.read','integrations.read','approvals.read'];localStorage.clear()});
it('loads the personal queue separately and replaces the old dashboard with Today',async()=>{
 mount(day);await screen.findByText(personal.title);
 expect(screen.getByRole('heading',{name:'Сегодня, 20 октября'})).toBeTruthy();
 expect(screen.queryByText(task.title)).toBeNull();
 expect(vi.mocked(api).mock.calls.some(([path])=>path==='/v2/tasks?scope=mine&limit=5&sort=due')).toBe(true);
 expect(screen.getByRole('link',{name:'Все задачи'}).getAttribute('href')).toBe('/tasks?scope=mine');
 expect(screen.queryByRole('button',{name:/Вид страницы/})).toBeNull();
 expect(screen.queryByRole('navigation',{name:'Разделы рабочего пространства'})).toBeNull();
 expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});
it('groups decisions by type into at most five rows, each a single link',async()=>{
 const signal={...task,source:'v2.s6'};
 const result=mount({...day,tasks:[signal],signals:[signal],approvals:[{id:'a',title:'Запрос'}],decisions:[{...task,status:'waiting'}],kpis:[{label:'Заканчиваются',value:'28',href:'/supply'}],integrations:[{id:'wb',provider:'wb',kind:'sales',status:'error',last_success_at:null}]},{total:0,kinds:[{key:'cost',count:52}]});
 await screen.findByRole('link',{name:/Указать себестоимость/});
 const section=screen.getByRole('heading',{name:'Нужно решить'}).closest('section')!;
 expect(section.querySelectorAll('li')).toHaveLength(5);
 for(const row of section.querySelectorAll('li'))expect(within(row).getAllByRole('link')).toHaveLength(1);
 expect(screen.queryByRole('link',{name:'Задачи'})).toBeNull();
 expect(screen.getByText('Меньше 21 дня: 28')).toBeTruthy();
 expect(screen.getByText('Товаров без себестоимости: 52')).toBeTruthy();
 expect(result.container.querySelectorAll('[data-ui=today-decisions] li')).toHaveLength(5);
 expect(screen.getByRole('link',{name:/Проверить запас товаров/}).getAttribute('href')).toBe('/supply');
});
it('keeps source signals in a grouped action instead of repeating their full titles',async()=>{
 mount({...day,signals:[{...task,source:'v2.s6'},{...task,id:'second',source:'v2.s6'}]});
 await screen.findByText('Ответить на отзывы');
 expect(screen.getByText('Открытых задач: 2')).toBeTruthy();
 expect(screen.getByRole('link',{name:/Ответить на отзывы/}).getAttribute('href')).toBe('/tasks?scope=team&source=v2.s6');
 expect(screen.queryByText(task.title)).toBeNull();
});
it('does not load or link restricted financial and integration screens',async()=>{
 session.permissions=['tasks.read'];mount(day);await screen.findByText(personal.title);
 // The AI status probe is open to every role; nothing financial or integration-related is loaded.
 await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalledTimes(3));
 expect(vi.mocked(api).mock.calls.map(([url])=>url).filter(url=>url!=='/v2/ai/status')).toHaveLength(2);
 expect(screen.queryByRole('link',{name:'Подробнее'})).toBeNull();
 expect(screen.queryByText('Маржа')).toBeNull();
});
it('names stock signals and correctly declines the data counters',async()=>{
 mount({...day,signals:[{...task,source:'v2.s16'}],integrations:[{id:'ready',provider:'ozon',kind:'sales',status:'ready',last_success_at:null},{id:'error',provider:'wb',kind:'sales',status:'error',last_success_at:null}]});
 await screen.findByText('Запланировать поставку Ozon');
 expect(screen.getByText('1 загрузка · 1 ошибка')).toBeTruthy();
 expect(screen.getByRole('link',{name:/Запланировать поставку Ozon/}).getAttribute('href')).toBe('/tasks?scope=team&source=v2.s16');
});
it('distinguishes financial import signals using their real source identifiers',async()=>{
 mount({...day,signals:[{...task,id:'costs',source:'marketplace_costs'},{...task,id:'finance',source:'marketplace_finance'}]});
 await screen.findByText('Подтвердить затраты и выручку');
 expect(screen.getByRole('link',{name:/Проверить финансовые операции/}).getAttribute('href')).toBe('/tasks?scope=team&source=marketplace_finance');
 expect(screen.queryByText('Проверить задачи по сигналам')).toBeNull();
});
it('keeps the AI day summary to one line after the work list until it is first generated',async()=>{
 vi.mocked(api).mockImplementation(async(path)=>{
  if(path==='/v2/me/day')return day;
  if(path.startsWith('/v2/tasks?'))return {items:[personal],total:12};
  if(path.startsWith('/v2/products/attention'))return {total:0,kinds:[]};
  if(path.startsWith('/v2/me/metrics'))return {since:'2026-09-20',until:'2026-10-19'};
  if(path==='/v2/ai/status')return {provider_ready:true,configurable:false,tasks:[{code:'day_summary',label:'Сводка дня',enabled:true,can_request:true}]};
  if(path.startsWith('/v2/ai/jobs/latest'))return {job:null};
  throw new Error('Unexpected read: '+path);
 });
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={client}><MyDay/></QueryClientProvider>);
 const ask=await screen.findByRole('button',{name:'Собрать'});
 expect(screen.queryByRole('button',{name:'Собрать сводку'})).toBeNull();
 const tasks=screen.getByRole('heading',{name:/Мои задачи/});
 expect(tasks.compareDocumentPosition(ask)&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});
