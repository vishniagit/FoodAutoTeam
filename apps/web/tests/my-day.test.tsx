import {beforeEach,expect,it,vi} from 'vitest';
import {render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {MyDay,type Day} from '../features/workspace/MyDay';
import {api} from '../lib/api';

vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['tasks.read','tasks.write'],roles:['head'],role_names:{head:'Руководитель'}})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const signal={id:'signal',title:'Проверить остатки',due_at:'2099-01-01T12:00:00Z',status:'open',source:'rule'};
const personal={...signal,id:'personal',title:'Подготовить запуск',source:'manual'};
const day:Day={tasks:[signal],signals:[signal],decisions:[],approvals:[],kpis:[],integrations:[],generated_at:'2026-10-19T12:00:00Z'};
const preferences={menu:false,brief:false,health:false,digests:false};
function mount(data:Day){vi.mocked(api).mockResolvedValue(data);const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><MyDay/></QueryClientProvider>);}
beforeEach(()=>{localStorage.clear();localStorage.setItem('foodautoteam:display:my-day',JSON.stringify(preferences));vi.mocked(api).mockReset();});
it('puts signals before an empty personal queue while keeping creation available',async()=>{
 mount(day);await screen.findByText(signal.title);
 const headings=screen.getAllByRole('heading',{level:2}).map(el=>el.textContent);
 expect(headings.findIndex(text=>text!.includes('Автоматические сигналы'))).toBeLessThan(headings.findIndex(text=>text!.includes('Мои задачи')));
 expect(screen.getByRole('link',{name:'Создать задачу'}).getAttribute('href')).toBe('/tasks?create=1');
});
it('prioritizes personal work and does not count a rule task twice',async()=>{
 mount({...day,tasks:[signal,personal]});await screen.findByText(personal.title);
 const title=screen.getByRole('button',{name:'Мои задачи 1'});
 const queue=within(title.closest('section')!);
 expect(queue.getByRole('link',{name:new RegExp(personal.title)})).toBeTruthy();
 expect(queue.queryByRole('link',{name:new RegExp(signal.title)})).toBeNull();
 const headings=screen.getAllByRole('heading',{level:2}).map(el=>el.textContent);
 expect(headings.findIndex(text=>text!.includes('Мои задачи'))).toBeLessThan(headings.findIndex(text=>text!.includes('Автоматические сигналы')));
});
it('retains the personal queue when the user hides signals',async()=>{
 localStorage.setItem('foodautoteam:display:my-day',JSON.stringify({...preferences,signals:false}));mount(day);
 await screen.findByRole('heading',{name:'Мой день'});
 expect(screen.queryByText(signal.title)).toBeNull();expect(screen.getByRole('button',{name:'Мои задачи 0'})).toBeTruthy();
});
