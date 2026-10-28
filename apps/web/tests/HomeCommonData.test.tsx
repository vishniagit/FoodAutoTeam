import {useEffect} from 'react';
import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import Home from '../components/Workspace';
import {useWorkspaceCommonData} from '../lib/useWorkspaceCommonData';
import {ScopedWorkspaceRequests} from '../lib/scopedWorkspaceRequests';
import type {User,SKU} from '../lib/types';
function navigateTo(name:string){fireEvent.change(screen.getByRole('textbox',{name:'Поиск раздела'}),{target:{value:name}});fireEvent.click(screen.getByRole('button',{name}));}
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/RoleDashboardWorkspace',()=>({RoleDashboardWorkspace:()=> <div>Обзор готов</div>}));
vi.mock('../components/DashboardHistoryWorkspace',()=>({DashboardHistoryWorkspace:()=>null}));
vi.mock('../components/DesignerWorkspace',()=>({DesignerWorkspace:()=> <div>Студия готова без полного каталога</div>}));
vi.mock('../components/DataWorkspace',()=>({DataWorkspace:({skus}:{skus:SKU[]})=> <div>Первый товар справочника: {skus[0]?.id||'EMPTY'}</div>}));
const {taskFixture}=vi.hoisted(()=>({taskFixture:{row:null as null|{id:string;title:string;role:string;status:string;priority:string;source:string;due_at:string;version:number;assignee_id:string|null;assignee_name:string|null;can_update:boolean}}}));
vi.mock('../components/TeamTaskMessenger',()=>({TeamTaskMessenger:({renderTask}:{renderTask:(row:NonNullable<typeof taskFixture.row>)=>React.ReactNode})=> <div>Задачи готовы{taskFixture.row&&renderTask(taskFixture.row)}</div>}));
const user:User={roles:['head'],permissions:['catalog.read','catalog.write','tasks.read','tasks.write','team.read','team.write','design.read','quality.read','notifications.read','automation.write'],role_names:{},demo:false};
const sku={id:'real-sku',code:'SKU-A',name:'Товар',category:'Еда',brand:'Brand',ean:null,price:'1.00',stock:1,channels:[],status:'draft',version:2};
const employee={id:'employee',name:'Активный руководитель',roles:['head'],active:true,is_self:true};
function deferred<T>(){let resolve!:(value:T)=>void,reject!:(reason:Error)=>void;const promise=new Promise<T>((done,fail)=>{resolve=done;reject=fail;});return {promise,resolve,reject};}
beforeEach(()=>{vi.spyOn(window,'scrollTo').mockImplementation(()=>{});taskFixture.row=null;vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/notifications-page')?{items:[]}:path==='/employees'?[employee]:path==='/catalog'?[sku]:[]);});
describe('scoped common data in Home',()=>{
 it('opens operational attributes with explicit bounded product choice and no inherited full catalog',async()=>{
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?user:path==='/sku-attributes/keys'?{items:[],sources:[],limitations:[]}:path.startsWith('/catalog-page')?{items:[sku],has_more:false,next_cursor:null}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Операционные атрибуты товара');await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.some(([path,method])=>['/catalog','/employees','/team','/tasks'].includes(path)||['POST','PUT','PATCH'].includes(method??'')||path.includes('/attributes/'))).toBe(false);
 });
 it.each([['Покупатели','reviews'],['Контент','content-cards'],['Идеи','ideas']])('opens %s with bounded rows and filtered SQL totals',async(name,kind)=>{
  const reader={...user,permissions:[...user.permissions,'reviews.read','content.read','ideas.read']};
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?reader:path.startsWith('/growth-read/'+kind+'/summary')?{total:0,by_status:{},unknown_status_count:0,as_of:'2026-10-06T05:00:00Z'}:path.startsWith('/catalog-page')||path.startsWith('/'+kind+'-page')||path.startsWith('/notifications-page')?{items:[],has_more:false,next_cursor:null}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo(name);await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith('/'+kind+'-page?'))).toBe(true));
  expect(vi.mocked(api).mock.calls.some(([path,method])=>['/catalog','/employees','/team','/reviews','/content-cards','/ideas'].includes(path)||['POST','PUT','PATCH'].includes(method??''))).toBe(false);
 });
 it('mounts observed task history using bounded reads without legacy full tasks or mutations',async()=>{
  const stamp='2026-10-06T04:00:00Z';
  const bounded={items:[],has_more:false,next_cursor:null,as_of:stamp};
  const totals={observed_status_events:0,observed_done_events:0,observed_cancelled_events:0,manual_status_events:0,domain_condition_status_events:0,rule_status_events:0,done_duration:{known_events:0,unknown_events:0,average_seconds:null,from_creation_events:0,from_reopen_events:0,basis:'observed_interval_to_done',missing_reason:'no_known_observed_intervals'},scope:{since:'2026-09-06T04:00:00Z',until:stamp},as_of:stamp,tracking_start_policy:'facts_only_no_backfill',saved_hours:null,company_accepted:false};
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/task-transitions/summary?')?totals:path.startsWith('/task-transitions')?bounded:path.startsWith('/notifications-page')?bounded:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('История переходов задач');await screen.findByText('Сводка наблюдаемых событий');await screen.findByText(/Средняя длительность не определена:/);
  expect(vi.mocked(api).mock.calls.some(([path,method])=>['/tasks','/catalog','/employees','/team'].includes(path)||['POST','PUT','PATCH'].includes(method??''))).toBe(false);
  expect(vi.mocked(api).mock.calls.some(([path])=>path==='/task-transitions/tasks?limit=25')).toBe(true);
 });

 it('opens forecast schedule with explicit bounded product selection and no implicit configuration or worker run',async()=>{
  const reader={...user,permissions:[...user.permissions,'procurement.read']};
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?reader:path.startsWith('/catalog-page')?{items:[sku],has_more:false,next_cursor:null}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Расписание проверки прогноза');await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.some(([path,method])=>['/catalog','/employees','/team','/tasks'].includes(path)||path.startsWith('/forecast-quality/')||method==='POST'||method==='PUT')).toBe(false);
 });

 it('mounts bounded effort pages and SQL totals without legacy full tasks baselines or report',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/effort/summary')?{scope:'tenant',actual_minutes:'0.00',comparable_tasks:0,comparable_actual_minutes:'0.00',comparable_baseline_minutes:'0.00',difference_minutes:null,measured_tasks:0,operations:0,saved_labour_hours:null}:path.startsWith('/effort/')||path.startsWith('/notifications-page')?{items:[],next_cursor:null,has_more:false}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Замеры трудозатрат');await screen.findByText('Сводка выбранного периода');
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith('/effort/tasks-page?limit=25'))).toBe(true));
  expect(vi.mocked(api).mock.calls.some(([path,method])=>['/catalog','/employees','/team','/tasks','/effort/baselines','/effort/report'].includes(path)||method==='POST')).toBe(false);
 });

 it('opens monthly adoption without implicit month, business writes, or full common resources',async()=>{
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Месячное внедрение');
  await screen.findByText('Месячные анкеты ролей');
  expect(vi.mocked(api).mock.calls.some(([path,method])=>['/catalog','/employees','/team','/tasks'].includes(path)||path.startsWith('/monthly-adoption')||method==='POST')).toBe(false);
 });
 it('opens forecast quality with bounded explicit product selection and no automatic check',async()=>{
  const buyer={...user,permissions:[...user.permissions,'procurement.read']};
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?buyer:path.startsWith('/catalog-page')?{items:[sku],has_more:false,next_cursor:null}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Качество прогноза');await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.some(([path,method])=>['/catalog','/employees','/team','/tasks'].includes(path)||path.startsWith('/forecast-quality/')||method==='POST')).toBe(false);
 });
 it('mounts supplier directory and quote history without legacy full datasets',async()=>{
  const reader={...user,permissions:[...user.permissions,'suppliers.read']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?reader:path.startsWith('/supplier-directory-page')||path.startsWith('/supplier-quotes-page')||path.startsWith('/notifications-page')?{items:[],has_more:false,next_cursor:null,as_of:'2026-10-06T02:00:00Z'}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Поставщики');
  await screen.findByText('Справочник поставщиков');fireEvent.click(screen.getByRole('button',{name:'Предложения и TCO'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(call=>call[0].startsWith('/supplier-quotes-page?limit=25'))).toBe(true));
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/suppliers','/supplier-quotes','/employees'].includes(call[0])||call[1]==='POST')).toBe(false);
 });
 it('mounts procurement pages and quality claims without legacy full catalog orders lots or issues',async()=>{
  const reader={...user,permissions:[...user.permissions,'procurement.read']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?reader:path.startsWith('/purchase-orders-page')||path.startsWith('/inventory/lots-page')||path.startsWith('/inventory/issues-page')||path.startsWith('/tasks-page')||path.startsWith('/notifications-page')?{items:[],has_more:false,next_cursor:null,as_of:'2026-10-06T02:00:00Z'}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Закупки и приёмка');
  await screen.findByText('Материалы претензий по качеству');
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(call=>call[0].startsWith('/purchase-orders-page?limit=25'))).toBe(true));
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/suppliers','/purchase-orders','/receipts','/inventory/issues'].includes(call[0])||call[1]==='POST')).toBe(false);
 });
 it.each(['Планирование закупок','Решения по прогнозам'])('opens %s with bounded explicit SKU selection without a heavy catalog or automatic forecast',async(name)=>{
  const buyer={...user,permissions:[...user.permissions,'procurement.read','procurement.order.write']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?buyer:path.startsWith('/catalog-page')?{items:[sku],next_cursor:null,has_more:false}:path.startsWith('/notifications-page')?{items:[]}:path.startsWith('/supplier-options?')||path.startsWith('/forecast-decisions-page?')?{items:[],has_more:false,next_cursor:null,as_of:'2026-10-06T02:00:00Z'}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo(name);
  await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team','/planning/preview'].includes(call[0])||call[1]==='POST')).toBe(false);
  expect(vi.mocked(api).mock.calls.filter(call=>call[0].startsWith('/catalog-page')).every(call=>new URLSearchParams(call[0].split('?')[1]).get('limit')==='25')).toBe(true);
 });
 it('opens catalog quality history without loading full common datasets or making a capture',async()=>{
  const analyst={...user,permissions:[...user.permissions,'quality.read']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?analyst:path.startsWith('/catalog-quality/history')?{items:[],next_cursor:null,has_more:false}:path.startsWith('/catalog-quality/weeks')?{timezone:'UTC',weeks:[]}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('История качества справочника');
  await screen.findByText('Сохранённых снимков нет.');
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team','/catalog-quality/preview'].includes(call[0])||call[1]==='POST')).toBe(false);
 });
 it('opens extended export with bounded explicit selection and no automatic export',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/catalog-page')?{items:[sku],next_cursor:null,has_more:false}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Расширенная выгрузка · XLSX');
  await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team'].includes(call[0])||call[0].startsWith('/catalog-export/')||call[1]==='POST')).toBe(false);
 });
 it('mounts supply risk with bounded orders and no automatic calculation or full sources',async()=>{
  const buyer={...user,permissions:[...user.permissions,'procurement.read']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?buyer:path.startsWith('/supply-risk/orders')?{items:[],next_cursor:null,has_more:false,as_of:'2026-03-01T00:00:00Z'}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Риск задержки поставки');
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(call=>call[0].startsWith('/supply-risk/orders?limit=25'))).toBe(true));
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team','/orders'].includes(call[0])||call[1]==='POST')).toBe(false);
 });
 it('mounts price economics with its own bounded selector and no automatic financial calculation',async()=>{
  const analyst={...user,permissions:[...user.permissions,'finance.read']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?analyst:path.startsWith('/catalog-page')?{items:[sku],next_cursor:null,has_more:false}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Экономика цены');
  await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team'].includes(call[0])||call[0].startsWith('/price-economics/'))).toBe(false);
 });
 it('opens both packaging forms without full catalog or automatic source selection',async()=>{
  const designer={...user,permissions:[...user.permissions,'design.write']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?designer:path.startsWith('/catalog-page')?{items:[sku],next_cursor:null,has_more:false}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Макеты упаковки');
  await waitFor(()=>expect(screen.getAllByRole('button',{name:'Выбрать товар'})).toHaveLength(2));
  expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith('/catalog-page'))).toBe(false);
  fireEvent.click(screen.getAllByRole('button',{name:'Выбрать товар'})[0]);await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.filter(([path])=>path.startsWith('/catalog-page')).every(([path])=>path.includes('limit=10'))).toBe(true);
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team'].includes(call[0]))).toBe(false);
  expect(vi.mocked(api).mock.calls.some(call=>call[0].startsWith('/food-specs/')||call[0].startsWith('/catalog-options/')||call[0]==='/packaging-preview')).toBe(false);
 });
 it('opens specifications with bounded explicit product selection without loading common catalog',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/catalog-page')?{items:[sku],next_cursor:null,has_more:false}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Характеристики товара');
  await screen.findByRole('button',{name:'Выбрать SKU-A · Товар'});
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team'].includes(call[0]))).toBe(false);
  expect(vi.mocked(api).mock.calls.some(call=>call[0].startsWith('/food-specs/'))).toBe(false);
 });
 it('opens overview without heavy datasets and page navigation never refetches me',async()=>{
  render(<Home/>);await screen.findByText('Обзор готов');await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalledWith('/notifications-page?limit=1&unread=true&resolved=false'));
  expect(vi.mocked(api).mock.calls.some(call=>['/team','/catalog','/employees','/automation','/notifications'].includes(call[0]))).toBe(false);
  navigateTo('Студия дизайнера');await screen.findByText('Студия готова без полного каталога');
  expect(vi.mocked(api).mock.calls.filter(call=>call[0]==='/catalog')).toHaveLength(0);expect(vi.mocked(api).mock.calls.filter(call=>call[0]==='/me')).toHaveLength(1);expect(vi.mocked(api).mock.calls.some(call=>['/team','/employees','/automation'].includes(call[0]))).toBe(false);
 });
 it('does not mount forms with an empty SKU list while loading and lets a failed source retry',async()=>{
  const catalog=deferred<unknown>();vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/notifications-page')?{items:[]}:path==='/catalog'?catalog.promise:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Качество данных');await screen.findByText('Загрузка товаров…');expect(screen.queryByText(/Первый товар справочника/)).toBeNull();await act(async()=>catalog.resolve([sku]));await screen.findByText('Первый товар справочника: real-sku');
 });
 it('opens bounded assignment from tasks with an inert background and restores it on close',async()=>{
  taskFixture.row={id:'task',title:'Проверить поставку',role:'head',status:'open',priority:'normal',source:'manual',due_at:'2026-10-08T10:00:00Z',version:4,assignee_id:null,assignee_name:null,can_update:true};
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/notifications-page')?{items:[]}:path.startsWith('/employee-options?')?{items:[],has_more:false,next_cursor:null}:[]);
  const view=render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Командная работа');await screen.findByText('Задачи готовы');fireEvent.click(screen.getByRole('button',{name:'Выбрать исполнителя'}));expect(screen.getByRole('dialog',{name:'Назначение исполнителя'})).toBeTruthy();expect(view.container.querySelector('aside')?.hasAttribute('inert')).toBe(true);expect(view.container.querySelector('.main-area')?.hasAttribute('inert')).toBe(true);fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(view.container.querySelector('aside')?.hasAttribute('inert')).toBe(false);expect(vi.mocked(api).mock.calls.some(([path])=>path==='/employees')).toBe(false);
 });
 it.each([['Шаблоны задач','/task-types'],['CRM','/crm/deals-page?limit=25'],['Образцы товаров','/samples-page?limit=25']])('opens %s without a full employee common resource',async(name,endpoint)=>{
  const actor={...user,permissions:[...user.permissions,'crm.read','crm.write','samples.read','samples.write','suppliers.read']};
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?actor:path.startsWith('/notifications-page')?{items:[]}:path==='/catalog'?[sku]:path==='/task-types'?{rows:[]}:path==='/crm/deals-report'?{total:0,open_amount:'0',won_amount:'0',stages:[],unknown_stage_count:0,as_of:'2026-10-06T02:00:00Z',scope:'tenant_all'}:(path.startsWith('/crm/deals-page')||path.startsWith('/samples-page'))?{items:[],has_more:false,next_cursor:null,as_of:'2026-10-06T02:00:00Z'}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo(name);await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith(endpoint))).toBe(true));expect(vi.mocked(api).mock.calls.some(([path])=>path==='/employees')).toBe(false);
 });
 it('opens the paged team directory and its global report without legacy full-array common data',async()=>{
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/notifications-page')?{items:[]}:path.startsWith('/employees-page?')?{items:[],has_more:false,next_cursor:null,as_of:'2026-10-06T02:00:00Z'}:path==='/employees-page/report'?{total:1002,active:1000,inactive:2,unlinked_active:0,invalid_role_profiles:0,open_tasks_visible:9,scope:'tenant_all_employee_profiles',roles:[],as_of:'2026-10-06T02:00:00Z'}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Команда');await screen.findByText('Общая сводка организации');await screen.findByText('1002');expect(vi.mocked(api).mock.calls.some(([path])=>['/employees','/team','/catalog'].includes(path))).toBe(false);
 });
 it('opens manual process UAT with bounded sources without loading common datasets or making writes',async()=>{
  vi.mocked(api).mockImplementation(async path=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/notifications-page')?{items:[]}:path.startsWith('/process-uat/')?{items:[],has_more:false,next_cursor:null,as_of:'2026-10-06T02:00:00Z'}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Ролевые проверки процессов');await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith('/process-uat/maps?'))).toBe(true));expect(vi.mocked(api).mock.calls.some(([path,method])=>['/employees','/team','/catalog'].includes(path)||method==='POST')).toBe(false);
 });
 it('loads bounded employee choices in the task dialog and allows an explicit role queue while choices load',async()=>{
  const employees=deferred<unknown>();vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/notifications-page')?{items:[]}:path.startsWith('/employee-options?')?employees.promise:[]);
  render(<Home/>);await screen.findByText('Обзор готов');fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));const dialog=screen.getByRole('dialog');expect(within(dialog).getByRole('status',{name:'Загрузка страницы исполнителей'})).toBeTruthy();expect((within(dialog).getByRole('button',{name:'Создать задачу'}) as HTMLButtonElement).disabled).toBe(false);
  expect(within(dialog).getByText('Задача попадёт в очередь роли. Исполнитель не выбран.')).toBeTruthy();
  await act(async()=>employees.resolve({items:[{...employee,version:1,selectable:true}],has_more:false,next_cursor:null}));await within(dialog).findByRole('button',{name:'Выбрать исполнителя Активный руководитель · это вы'});expect(vi.mocked(api).mock.calls.some(call=>call[0]==='/employees')).toBe(false);
 });
 it('recovers a required dataset error without fetching unrelated resources',async()=>{
  let failed=true;vi.mocked(api).mockImplementation(async(path)=>{if(path==='/health')return {demo:false};if(path==='/me')return user;if(path.startsWith('/notifications-page'))return {items:[]};if(path==='/catalog'){if(failed)throw new Error('Каталог временно недоступен');return [sku];}return [];});
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Качество данных');await screen.findByRole('alert');expect(screen.queryByText(/Первый товар справочника/)).toBeNull();failed=false;fireEvent.click(screen.getByRole('button',{name:'Повторить загрузку справочника'}));await screen.findByText('Первый товар справочника: real-sku');expect(vi.mocked(api).mock.calls.some(call=>['/team','/employees','/automation'].includes(call[0]))).toBe(false);
 });
 it('keeps independent source leases while rejecting old identities and replaced lane results',()=>{
  const reads=new ScopedWorkspaceRequests<User>();reads.activate(user);const catalog=reads.begin(user,'skus')!,employees=reads.begin(user,'employees')!;expect(reads.current(catalog)).toBe(true);expect(reads.current(employees)).toBe(true);const newer=reads.begin(user,'skus')!;expect(reads.current(catalog)).toBe(false);expect(reads.current(employees)).toBe(true);reads.activate({...user});expect(reads.current(newer)).toBe(false);expect(reads.begin(user,'employees')).toBeNull();
 });
 it('rejects an old role dataset after session replacement even if the new role needs the same resource',async()=>{
  const old=deferred<unknown>();vi.mocked(api).mockImplementation(async(path)=>path==='/catalog'?old.promise:path.startsWith('/notifications-page')?{items:[]}:[]);
  function Harness({actor}:{actor:User}){const data=useWorkspaceCommonData(actor,'quality',false);return <div>{data.ready('skus')?data.skus.map(row=>row.code).join(','):'loading'}</div>;}
  const view=render(<Harness actor={user}/>);vi.mocked(api).mockImplementation(async(path)=>path==='/catalog'?[{...sku,code:'NEW-ROLE'}]:{items:[]});view.rerender(<Harness actor={{...user,roles:['designer']}}/>);await screen.findByText('NEW-ROLE');await act(async()=>old.resolve([{...sku,code:'PRIVATE-OLD'}]));expect(screen.queryByText('PRIVATE-OLD')).toBeNull();
 });
 it('allows explicit legacy employee reads independently of SKU resources without automatic employee requirements',async()=>{
  const catalog=deferred<unknown>(),employees=deferred<unknown>();vi.mocked(api).mockImplementation(async(path)=>path==='/catalog'?catalog.promise:path==='/employees'?employees.promise:{items:[]});
  function Harness(){const data=useWorkspaceCommonData(user,'quality',false);const request=data.request;useEffect(()=>{void request(user,'employees');},[request]);return <div>{data.ready('skus')&&data.ready('employees')?data.skus.length+' choices · '+data.skus.at(-1)?.code+' · '+data.employees[0]?.name:'loading'}</div>;}
  render(<Harness/>);await act(async()=>employees.resolve([employee]));expect(screen.getByText('loading')).toBeTruthy();await act(async()=>catalog.resolve(Array.from({length:1001},(_,i)=>({...sku,id:'sku-'+i,code:'SKU-'+i}))));await screen.findByText('1001 choices · SKU-1000 · Активный руководитель');expect(vi.mocked(api).mock.calls.filter(call=>call[0]==='/employees')).toHaveLength(1);
 });
 it('invalidates active choice data and rejects in-flight responses after in-place permission changes',async()=>{
  const old=deferred<unknown>();const actor={...user,permissions:[...user.permissions]};vi.mocked(api).mockImplementation(async(path)=>path==='/catalog'?old.promise:{items:[]});
  function Harness({actor}:{actor:User}){const data=useWorkspaceCommonData(actor,'quality',false);return <div>{data.ready('skus')?data.skus.map(row=>row.code).join(','):'loading'}</div>;}
  const view=render(<Harness actor={actor}/>);actor.permissions=['tasks.read'];view.rerender(<Harness actor={actor}/>);await act(async()=>old.resolve([{...sku,code:'OLD-PRIVILEGED'}]));expect(screen.queryByText('OLD-PRIVILEGED')).toBeNull();
 });

 it('invalidates an inactive pending catalog after a committed mutation and fetches fresh choices on return',async()=>{
  const old=deferred<unknown>();let count=0;vi.mocked(api).mockImplementation(async(path)=>path==='/catalog'?(++count===1?old.promise:[{...sku,code:'FRESH'}]):{items:[]});
  function Harness({page}:{page:string}){const data=useWorkspaceCommonData(user,page,false);return <><button onClick={()=>void data.load(user)}>Committed mutation</button><div>{data.ready('skus')?data.skus.map(row=>row.code).join(','):'loading'}</div></>;}
  const view=render(<Harness page="quality"/>);await waitFor(()=>expect(count).toBe(1));view.rerender(<Harness page="catalog"/>);fireEvent.click(screen.getByRole('button',{name:'Committed mutation'}));await act(async()=>old.resolve([{...sku,code:'STALE'}]));expect(screen.queryByText('STALE')).toBeNull();view.rerender(<Harness page="quality"/>);await screen.findByText('FRESH');expect(count).toBe(2);
 });
 it('rejects the old users committed-mutation refresh after an identity replacement',async()=>{
  let oldLoad:(()=>Promise<boolean>)|undefined;const next={...user,roles:['designer']};vi.mocked(api).mockImplementation(async(path)=>path==='/catalog'?[{...sku,code:'CURRENT'}]:{items:[]});
  function Harness({actor}:{actor:User}){const data=useWorkspaceCommonData(actor,'quality',false);if(actor===user)oldLoad=()=>data.load(user);return <div>{data.ready('skus')?data.skus.map(row=>row.code).join(','):'loading'}</div>;}
  const view=render(<Harness actor={user}/>);await screen.findByText('CURRENT');view.rerender(<Harness actor={next}/>);await screen.findByText('CURRENT');const before=vi.mocked(api).mock.calls.length;await act(async()=>expect(await oldLoad?.()).toBe(false));expect(vi.mocked(api).mock.calls.length).toBe(before);expect(screen.getByText('CURRENT')).toBeTruthy();
 });

 it('only confirms the latest overlapping refresh and suppresses superseded errors',async()=>{
  const old=deferred<unknown>(),latest=deferred<unknown>();let count=0;vi.mocked(api).mockImplementation(async(path)=>path==='/catalog'?(++count===1?[sku]:count===2?old.promise:latest.promise):{items:[]});let load:(()=>Promise<boolean>)|undefined;
  function Harness(){const data=useWorkspaceCommonData(user,'quality',false);load=()=>data.load(user);return <div>{data.skus.map(row=>row.code).join(',')}</div>;}
  render(<Harness/>);await screen.findByText('SKU-A');let earlier!:Promise<boolean>,newer!:Promise<boolean>;await act(async()=>{earlier=load!();newer=load!();});await act(async()=>latest.resolve([{...sku,code:'LATEST'}]));await expect(newer).resolves.toBe(true);await act(async()=>old.reject(new Error('Superseded source failure')));await expect(earlier).resolves.toBe(false);expect(screen.getByText('LATEST')).toBeTruthy();expect(screen.queryByText('OLD')).toBeNull();
 });

 it('reloads the bounded catalog from the global refresh button without loading full catalog choices',async()=>{
  let pages=0;vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?user:path.startsWith('/catalog-page')?{items:[{...sku,name:'Каталог '+ ++pages}],next_cursor:null,has_more:false,as_of:'2026-10-06T00:00:00Z'}:path.startsWith('/notifications-page')?{items:[]}:[]);
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Каталог товаров');await screen.findByText('Каталог 1');fireEvent.click(screen.getByRole('button',{name:'Обновить данные'}));await screen.findByText('Каталог 2');expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/team','/employees','/automation'].includes(call[0]))).toBe(false);expect(vi.mocked(api).mock.calls.filter(call=>call[0]==='/me')).toHaveLength(1);
 });


 it.each([
  ['Личная очередь уведомлений','Личная очередь по задачам'],
  ['Автоматические отчёты','Автоматические снимки показателей'],
  ['Планы отгрузок и приёмка','Внутренние планы поставок'],
  ['Условия поставщиков по товарам','Поставщики конкретного товара'],
  ['Сопоставление статей','Версии финансового маппинга'],
  ['Вопросы и диалоги покупателей','Поиск и регистрация обращений'],
  ['Запуск товара из идеи','Заявка на запуск товара'],
  ['Планы оплаты заказов','Платёжные планы закупки'],
  ['Сверка выплат и поступлений','Ожидаемые выплаты и поступления'],
 ])('mounts %s without full source arrays or automatic writes',async(name,heading)=>{
  const authorized={...user,permissions:[...user.permissions,'ideas.read','procurement.read','procurement.order.write','finance.read','finance.write','suppliers.read','reviews.read']};
  vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?authorized:{items:[],has_more:false,next_cursor:null,as_of:'2026-10-06T06:00:00Z'});
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo(name);
  await screen.findByRole('heading',{name:heading,level:2});
  expect(vi.mocked(api).mock.calls.some(call=>['/catalog','/employees','/team','/purchase-orders','/finance/cash','/ideas'].includes(call[0])||['POST','PUT','PATCH','DELETE'].includes(call[1]??''))).toBe(false);
  expect(screen.getByRole('heading',{name,level:1})).toBeTruthy();
 });
 it('shows payment plans to finance readers without procurement access',async()=>{
  const financial={...user,permissions:['finance.read']};vi.mocked(api).mockImplementation(async(path)=>path==='/health'?{demo:false}:path==='/me'?financial:{items:[],has_more:false,next_cursor:null});
  render(<Home/>);await screen.findByText('Обзор готов');navigateTo('Планы оплаты заказов');await screen.findByRole('heading',{name:'Платёжные планы закупки'});
  expect(vi.mocked(api).mock.calls.some(call=>call[0].startsWith('/purchase-orders-page')||call[0]==='/catalog')).toBe(false);
 });
});
