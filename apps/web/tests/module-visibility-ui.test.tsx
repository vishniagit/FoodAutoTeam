import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {focusManager} from '@tanstack/react-query';
import {AppShell} from '../features/workspace/AppShell';
import {Modules} from '../features/settings/Modules';
import {api} from '../lib/api';
import {routes} from '../lib/nav';
import type {ModuleSettings} from '../lib/moduleVisibility';
import type {InboxItem} from '../features/workspace/notificationInbox';
const location=vi.hoisted(()=>({path:'/settings/modules',query:''}));
vi.mock('next/navigation',()=>({usePathname:()=>location.path,useSearchParams:()=>new URLSearchParams(location.query),useRouter:()=>({replace:vi.fn(),push:vi.fn()})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
let state:ModuleSettings,permissions:string[],failure:number|undefined,notifications:InboxItem[];
beforeEach(()=>{
 state={version:0,hidden_modules:[]};failure=undefined;notifications=[];location.path='/settings/modules';location.query='';
 permissions=[...new Set(routes.flatMap(route=>route.permission?[route.permission]:route.anyPermissions??[]))];
 focusManager.setFocused(false);
 vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path==='/me')return {id:'person',tenant_id:'tenant',roles:['head'],permissions,role_names:{head:'Руководитель'},demo:false};
  if(path==='/notifications/inbox/summary')return {unread_count:notifications.filter(item=>item.unread).length};
  if(path.startsWith('/notifications/inbox?'))return {items:notifications,next_cursor:null,has_more:false,as_of:'2026-10-26T12:00:00Z'};
  if(path==='/v2/settings/modules'){
   if(method==='PUT'){
    if(failure)throw Object.assign(new Error('Не удалось сохранить настройки'),{status:failure});
    const value=body as ModuleSettings;if(value.version!==state.version)throw Object.assign(new Error('Настройки изменились'),{status:409});
    state={version:state.version+1,hidden_modules:[...value.hidden_modules]};
   }
   return {...state,hidden_modules:[...state.hidden_modules]};
  }
  return {items:[]};
 });
});
async function editor(){render(<AppShell><Modules/></AppShell>);await screen.findByRole('heading',{name:'Модули'});fireEvent.click(screen.getByText('Финансы',{selector:'summary'}));}

it('saves global settings explicitly and preserves child choices through parent hiding',async()=>{
 await editor();const parent=screen.getByRole('switch',{name:'Раздел: Финансы'}),child=screen.getByRole('switch',{name:'Модуль: Расчётный центр'});
 fireEvent.click(child);fireEvent.click(parent);expect(child).toHaveProperty('disabled',true);fireEvent.click(parent);expect(child).toHaveProperty('checked',false);
 expect(state.version).toBe(0);fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByText('Настройки сохранены');
 expect(state.hidden_modules).toEqual(['page:/finance/calculations']);
 fireEvent.click(parent);fireEvent.click(screen.getByRole('button',{name:'Отменить изменения'}));expect(parent).toHaveProperty('checked',true);expect(child).toHaveProperty('checked',false);
 fireEvent.click(screen.getByText('Настройки',{selector:'summary'}));expect(screen.getByRole('switch',{name:'Модуль: Модули'})).toHaveProperty('disabled',true);
});

it('preserves the draft on a failed save and requires reconciliation after a conflict',async()=>{
 await editor();const parent=screen.getByRole('switch',{name:'Раздел: Финансы'});fireEvent.click(parent);failure=503;
 fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByText('Не удалось сохранить настройки');expect(parent).toHaveProperty('checked',false);expect(state.version).toBe(0);
 failure=409;fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByRole('button',{name:'Загрузить актуальную версию'});expect(parent).toHaveProperty('checked',false);
 state={version:2,hidden_modules:['workspace:sales']};
 fireEvent.click(screen.getByRole('button',{name:'Загрузить актуальную версию'}));const dialog=await screen.findByRole('dialog',{name:'Загрузить актуальные настройки?'});fireEvent.click(within(dialog).getByRole('button',{name:'Загрузить'}));await waitFor(()=>expect(parent).toHaveProperty('checked',true));expect(screen.getByRole('button',{name:'Сохранить'})).toHaveProperty('disabled',true);
});

it('gates a hidden route before mounting its content and hides mobile shortcuts and search results',async()=>{
 state={version:1,hidden_modules:['workspace:products','workspace:tasks','workspace:finance']};location.path='/products/costs';
 const mount=vi.fn();function PrivateScreen(){mount();return <h1>Скрытый экран</h1>}
 render(<AppShell><PrivateScreen/></AppShell>);await screen.findByRole('heading',{name:'Модуль скрыт'});expect(mount).not.toHaveBeenCalled();
 const mobile=screen.getByRole('navigation',{name:'Мобильная навигация'});expect(within(mobile).queryByRole('link',{name:'Товары'})).toBeNull();expect(within(mobile).queryByRole('link',{name:'Мои задачи'})).toBeNull();
 expect(screen.getByRole('link',{name:'Настроить модули'})).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Поиск Ctrl K'}));const dialog=screen.getByRole('dialog',{name:'Поиск по рабочему пространству'});
 expect(within(dialog).queryByRole('link',{name:'Финансы'})).toBeNull();expect(within(dialog).queryByRole('link',{name:'Товары'})).toBeNull();
});

it('refreshes visibility on focus without resetting the session or overwriting an editor draft',async()=>{
 await editor();const parent=screen.getByRole('switch',{name:'Раздел: Финансы'});fireEvent.click(parent);
 state={version:2,hidden_modules:['workspace:sales']};await act(async()=>focusManager.setFocused(true));
 await screen.findByRole('button',{name:'Загрузить актуальную версию'});expect(parent).toHaveProperty('checked',false);
});

it('keeps the module editor forbidden to users without team.write',async()=>{
 permissions=permissions.filter(p=>p!=='team.write');render(<AppShell><Modules/></AppShell>);
 await screen.findByText('Для этого раздела нужны дополнительные права');expect(screen.queryByRole('button',{name:'Сохранить'})).toBeNull();
});

it('filters hidden modules and opens a whole section without changing another section',async()=>{
 state={version:1,hidden_modules:['workspace:finance','page:/finance/calculations/costs','workspace:sales']};await editor();
 fireEvent.click(screen.getByRole('button',{name:'Скрытые'}));
 expect(screen.queryByRole('switch',{name:'Раздел: Товары'})).toBeNull();
 fireEvent.change(screen.getByRole('textbox',{name:'Найти модуль'}),{target:{value:'Финансы себестоим'}});
 expect(screen.getByRole('switch',{name:'Модуль: Расчёт себестоимости'})).toHaveProperty('checked',false);
 fireEvent.click(screen.getByRole('button',{name:'Открыть всё: Финансы'}));
 expect(screen.queryByRole('switch',{name:'Раздел: Финансы'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByText('Настройки сохранены');expect(state.hidden_modules).toEqual(['workspace:sales']);
});

it('shows only changed branches and cancel clears the changes filter',async()=>{
 await editor();fireEvent.click(screen.getByRole('switch',{name:'Модуль: Расчётный центр'}));
 fireEvent.click(screen.getByRole('button',{name:'Изменённые'}));
 expect(screen.getByRole('switch',{name:'Модуль: Расчётный центр'})).toHaveProperty('checked',false);
 expect(screen.queryByRole('switch',{name:'Модуль: P&L'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Отменить изменения'}));expect(screen.getByText('Изменений пока нет.')).toBeTruthy();
});

it('adopts remote updates automatically when there are no local edits',async()=>{
 await editor();state={version:1,hidden_modules:['workspace:finance']};await act(async()=>focusManager.setFocused(true));
 await waitFor(()=>expect(screen.getByRole('switch',{name:'Раздел: Финансы'})).toHaveProperty('checked',false));
 expect(screen.queryByRole('button',{name:'Загрузить актуальную версию'})).toBeNull();
});

it('still guards unsaved edits after saving and returning flags to their original value',async()=>{
 await editor();fireEvent.click(screen.getByRole('switch',{name:'Модуль: Расчётный центр'}));
 fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByText('Настройки сохранены');
 fireEvent.click(screen.getByRole('switch',{name:'Модуль: Расчётный центр'}));
 const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
 fireEvent.click(within(screen.getByRole('navigation',{name:'Личное пространство'})).getByRole('link',{name:'Календарь'}));
 expect(confirm).toHaveBeenCalledWith('Закрыть без сохранения изменений?');
});

it('removes the hidden tools catalog link even when individual tools are still available',async()=>{
 state={version:1,hidden_modules:['page:/settings/tools']};render(<AppShell><Modules/></AppShell>);await screen.findByRole('heading',{name:'Модули'});
 expect(screen.queryByRole('link',{name:'Служебные инструменты'})).toBeNull();
});

it('keeps notification history readable without linking to a hidden module',async()=>{
 state={version:1,hidden_modules:['workspace:tasks']};location.path='/';
 notifications=[{id:'notice',kind:'task.created',category:'tasks',title:'Проверить поставку',description:null,object_label:null,role:'head',role_label:'Руководитель',event_count:1,unread:true,read_at:null,resolved_at:null,created_at:'2026-10-26T10:00:00Z',last_event_at:'2026-10-26T10:00:00Z',href:'/tasks/task-a',action_label:'Открыть задачу',priority:'normal',status_label:null,due_at:null}];
 render(<AppShell><h1>Главная</h1></AppShell>);fireEvent.click(await screen.findByRole('button',{name:'Уведомления'}));
 const dialog=screen.getByRole('dialog',{name:'Уведомления'});await within(dialog).findByText('Проверить поставку');
 expect(within(dialog).queryByRole('link',{name:/Проверить поставку/})).toBeNull();expect(within(dialog).getByText('Модуль скрыт в настройках команды')).toBeTruthy();
});

it('does not offer hidden notification settings in the empty feed',async()=>{
 state={version:1,hidden_modules:['page:/settings/notifications']};location.path='/';
 render(<AppShell><h1>Главная</h1></AppShell>);fireEvent.click(await screen.findByRole('button',{name:'Уведомления'}));
 const dialog=screen.getByRole('dialog',{name:'Уведомления'});await within(dialog).findByRole('heading',{name:'Новых уведомлений пока нет'});
 expect(within(dialog).queryByRole('link',{name:'Настройки уведомлений'})).toBeNull();
});
