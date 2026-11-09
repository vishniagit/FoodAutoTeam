import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {AppShell} from '../features/workspace/AppShell';
import {api} from '../lib/api';
import {routes} from '../lib/nav';
vi.mock('next/navigation',()=>({usePathname:()=>'/tasks',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({replace:vi.fn(),push:vi.fn()})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const permissions=[...new Set(routes.map(r=>r.permission).filter(Boolean))];
let me:Record<string,unknown>;
beforeEach(()=>{me={id:'actor',tenant_id:'tenant',roles:['head'],role_names:{head:'Руководитель'},permissions:[...permissions],demo:false};vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async path=>path==='/me'?me:path==='/notifications/inbox/summary'?{unread_count:0}:path.startsWith('/notifications/inbox?')?{items:[],has_more:false,next_cursor:null,as_of:'2026-11-05T12:00:00Z'}:{items:[]})});
async function open(){render(<AppShell><h1>Рабочий экран</h1></AppShell>);fireEvent.click(await screen.findByRole('button',{name:'Поиск Ctrl K'}));return screen.getByRole('dialog',{name:'Поиск по рабочему пространству'})}
it('starts with a compact set of permitted primary sections and clears a search with focus',async()=>{
 const dialog=await open();expect(within(within(dialog).getByRole('list',{name:'Страницы и объекты'})).getAllByRole('link').length).toBeLessThanOrEqual(12);expect(within(dialog).getByRole('link',{name:'Контент и дизайн'}).getAttribute('href')).toBe('/products/content');expect(within(dialog).getByRole('link',{name:'Настройки'})).toBeTruthy();const input=within(dialog).getByRole('textbox');fireEvent.change(input,{target:{value:'несуществующийзапрос'}});await within(dialog).findByRole('heading',{name:'Ничего не найдено'});fireEvent.click(within(dialog).getByRole('button',{name:'Очистить поиск: Товар, артикул, штрихкод или задача'}));expect(input).toHaveProperty('value','');expect(document.activeElement).toBe(input);await waitFor(()=>expect(within(dialog).queryByRole('heading',{name:'Ничего не найдено'})).toBeNull());expect(vi.mocked(api).mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
});
it('supports multiple words and links a restricted section to its permitted child',async()=>{
 me={...me,permissions:['tasks.read','catalog.read']};const dialog=await open();expect(screen.queryByRole('button',{name:'Уведомления'})).toBeNull();expect(within(dialog).getByRole('link',{name:'Настройки'}).getAttribute('href')).toBe('/settings/calendar');fireEvent.change(within(dialog).getByRole('textbox'),{target:{value:'пИщЕвАя инфор'}});await within(dialog).findByRole('link',{name:'Пищевая информация'});expect(within(dialog).queryByRole('link',{name:'Расходы'})).toBeNull();
});
it('shows an actionable notification empty state',async()=>{
 render(<AppShell><h1>Рабочий экран</h1></AppShell>);fireEvent.click(await screen.findByRole('button',{name:'Уведомления'}));const dialog=screen.getByRole('dialog',{name:'Уведомления'});await within(dialog).findByRole('heading',{name:'Новых уведомлений пока нет'});expect(within(dialog).getByRole('link',{name:'Настройки уведомлений'}).getAttribute('href')).toBe('/settings/notifications');expect(vi.mocked(api).mock.calls.some(([path])=>path.startsWith('/notifications/inbox?'))).toBe(true);expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});
it('retries a failed global search without closing or clearing the query',async()=>{
 let failed=true;vi.mocked(api).mockImplementation(async path=>{if(path==='/me')return me;if(path.startsWith('/v2/search')&&failed)throw Object.assign(new Error('Поиск недоступен'),{status:503});return {items:[]}});
 const dialog=await open(),input=within(dialog).getByRole('textbox');fireEvent.change(input,{target:{value:'запросбезрезультатов'}});await within(dialog).findByText('Поиск недоступен',{}, {timeout:3500});failed=false;fireEvent.click(within(dialog).getByRole('button',{name:'Повторить'}));await within(dialog).findByRole('heading',{name:'Ничего не найдено'});expect(input).toHaveProperty('value','запросбезрезультатов');
});

it('includes service tools in the same search and translates server result kinds',async()=>{
 vi.mocked(api).mockImplementation(async path=>path==='/me'?me:{items:[{id:'sku-a',kind:'product',title:'Гранола',href:'/products/sku-a'},{id:'task-a',kind:'task',title:'Проверить гранолу',href:'/tasks/task-a'}]});
 const dialog=await open();fireEvent.change(within(dialog).getByRole('textbox'),{target:{value:'источники'}});
 expect(within(dialog).getByRole('link',{name:/Источники полей карточки/})).toBeTruthy();
 await within(dialog).findByText('Товар');expect(within(dialog).getByText('Задача')).toBeTruthy();expect(within(dialog).queryByText('product')).toBeNull();
});
it('opens global search with Ctrl K and shows the small demo badge',async()=>{
 me={...me,demo:true};render(<AppShell><h1>Экран</h1></AppShell>);await screen.findByText('Демо');expect(screen.queryByText(/Демо-пространство/)).toBeNull();
 fireEvent.keyDown(window,{ctrlKey:true,key:'k'});expect(screen.getByRole('dialog',{name:'Поиск по рабочему пространству'})).toBeTruthy();
});

it('keeps the calendar in mobile shortcuts and marks only one destination',async()=>{
 render(<AppShell><h1>Экран</h1></AppShell>);const nav=await screen.findByRole('navigation',{name:'Мобильная навигация'});
 expect(within(nav).getByRole('link',{name:'Календарь'}).getAttribute('href')).toBe('/tasks/calendar');expect(within(nav).queryByRole('button',{name:'Поиск'})).toBeNull();expect(nav.querySelectorAll('[aria-current]')).toHaveLength(1);
});
it('puts the role, the rail toggle and sign-out into the sidebar profile',async()=>{
 render(<AppShell><h1>Экран</h1></AppShell>);const role=await screen.findByText('Руководитель');expect(role.closest('aside')).toBeTruthy();expect(screen.getByRole('button',{name:'Выйти'})).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Свернуть панель'}));const expand=screen.getByRole('button',{name:'Развернуть панель'});expect(within(screen.getByRole('navigation',{name:'Личное пространство'})).getByRole('link',{name:'Календарь'}).getAttribute('title')).toBe('Календарь');fireEvent.click(expand);
 expect(screen.getByRole('button',{name:'Свернуть панель'})).toBeTruthy();
});
