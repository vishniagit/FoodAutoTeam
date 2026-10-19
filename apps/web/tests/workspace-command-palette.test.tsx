import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {AppShell} from '../features/workspace/AppShell';
import {api} from '../lib/api';
import {routes} from '../lib/nav';
vi.mock('next/navigation',()=>({usePathname:()=>'/tasks',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({replace:vi.fn(),push:vi.fn()})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const permissions=[...new Set(routes.map(r=>r.permission).filter(Boolean))];
let me:Record<string,unknown>;
beforeEach(()=>{me={id:'actor',tenant_id:'tenant',roles:['head'],role_names:{head:'Руководитель'},permissions:[...permissions],demo:false};vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async path=>path==='/me'?me:path==='/notifications'?[]:{items:[]})});
async function open(){render(<AppShell><h1>Рабочий экран</h1></AppShell>);fireEvent.click(await screen.findByRole('button',{name:'Поиск Ctrl K'}));return screen.getByRole('dialog',{name:'Поиск по рабочему пространству'})}
it('starts with a compact set of permitted primary sections and clears a search with focus',async()=>{
 const dialog=await open();expect(within(dialog).getAllByRole('link').length).toBeLessThanOrEqual(10);expect(within(dialog).getByRole('link',{name:'Настройки'})).toBeTruthy();const input=within(dialog).getByRole('textbox');fireEvent.change(input,{target:{value:'несуществующийзапрос'}});await within(dialog).findByRole('heading',{name:'Ничего не найдено'});fireEvent.click(within(dialog).getByRole('button',{name:'Очистить поиск: Товар, артикул, штрихкод или задача'}));expect(input).toHaveProperty('value','');expect(document.activeElement).toBe(input);await waitFor(()=>expect(within(dialog).queryByRole('heading',{name:'Ничего не найдено'})).toBeNull());expect(vi.mocked(api).mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
});
it('supports multiple words in section lookup and hides inaccessible notifications and settings',async()=>{
 me={...me,permissions:['tasks.read','catalog.read']};const dialog=await open();expect(screen.queryByRole('button',{name:'Уведомления'})).toBeNull();expect(within(dialog).queryByRole('link',{name:'Настройки'})).toBeNull();fireEvent.change(within(dialog).getByRole('textbox'),{target:{value:'пИщЕвАя инфор'}});await within(dialog).findByRole('link',{name:'Пищевая информация'});expect(within(dialog).queryByRole('link',{name:'Расходы'})).toBeNull();
});
it('shows an actionable notification empty state',async()=>{
 render(<AppShell><h1>Рабочий экран</h1></AppShell>);fireEvent.click(await screen.findByRole('button',{name:'Уведомления'}));const dialog=screen.getByRole('dialog',{name:'Уведомления'});await within(dialog).findByRole('heading',{name:'Новых уведомлений пока нет'});expect(within(dialog).getByRole('link',{name:'Настройки уведомлений'}).getAttribute('href')).toBe('/settings/notifications');
});
it('retries a failed global search without closing or clearing the query',async()=>{
 let failed=true;vi.mocked(api).mockImplementation(async path=>{if(path==='/me')return me;if(path.startsWith('/v2/search')&&failed)throw Object.assign(new Error('Поиск недоступен'),{status:503});return {items:[]}});
 const dialog=await open(),input=within(dialog).getByRole('textbox');fireEvent.change(input,{target:{value:'запросбезрезультатов'}});await within(dialog).findByText('Поиск недоступен',{}, {timeout:3500});failed=false;fireEvent.click(within(dialog).getByRole('button',{name:'Повторить'}));await within(dialog).findByRole('heading',{name:'Ничего не найдено'});expect(input).toHaveProperty('value','запросбезрезультатов');
});
