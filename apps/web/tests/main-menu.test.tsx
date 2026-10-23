import {beforeEach,expect,it,vi} from 'vitest';
import {render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {MainMenu} from '../features/workspace/MainMenu';
import {api} from '../lib/api';
import type {Day} from '../features/workspace/MyDay';
const session=vi.hoisted(()=>({roles:['head'],permissions:['tasks.read','catalog.read'],role_names:{head:'Руководитель'},demo:true}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const day:Day={tasks:[],signals:[],decisions:[],approvals:[],integrations:[],generated_at:'2026-10-13T09:00:00Z',kpis:[{href:'/products',label:'Товаров в работе',value:'6'}]};
function mount(data:Day=day){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><MainMenu day={data} refresh={vi.fn()} updating={false} refreshError={false}/></QueryClientProvider>);}
beforeEach(()=>{session.permissions=['tasks.read','catalog.read'];vi.mocked(api).mockReset();});
it('only shows sections allowed to the current role and avoids restricted data requests',()=>{
 mount();expect(screen.getAllByRole('link').map(link=>link.getAttribute('href'))).toEqual(['/tasks?scope=mine','/products','/supply/ozon','/team/workload','/settings/calendar']);
 expect(screen.getByRole('link',{name:'Открыть раздел: Товары'})).toBeTruthy();
 expect(screen.queryByRole('link',{name:'Открыть раздел: Финансы'})).toBeNull();
 expect(vi.mocked(api)).not.toHaveBeenCalled();
});
it('uses the actual team summary when the role can read it',async()=>{
 session.permissions.push('team.read');vi.mocked(api).mockResolvedValue({people:12,roles:[{open:2},{open:0}]});
 mount();const tile=screen.getByRole('link',{name:'Открыть раздел: Команда'}).closest('article')!;
 await waitFor(()=>expect(tile.querySelector('.fat-menu-value')?.textContent).toBe('12'));
 expect(tile.textContent).toContain('Ролей с задачами: 1');
});
it('marks incomplete sales rather than presenting them as a complete result',()=>{
 session.permissions.push('marketplace_reports.read');
 mount({...day,kpis:[...day.kpis,{href:'/sales',label:'Выручка за 30 дней',value:'0',format:'money',complete:false}]});
 expect(screen.getByRole('link',{name:'Открыть раздел: Продажи'}).closest('article')!.textContent).toContain('Данные неполные');
});
it('opens the new-product pipeline when ideas are available',()=>{
 session.permissions.push('ideas.read','design.read');mount();
 expect(screen.getByRole('link',{name:'Открыть раздел: Новые продукты'}).getAttribute('href')).toBe('/products/new');
});
it('keeps designers on their permitted product workspace',()=>{
 session.permissions=['design.read'];mount();
 expect(screen.getByRole('link',{name:'Открыть раздел: Контент и дизайн'}).getAttribute('href')).toBe('/products/cards');
 expect(screen.queryByRole('link',{name:'Открыть раздел: Новые продукты'})).toBeNull();
 expect(vi.mocked(api)).not.toHaveBeenCalled();
});
