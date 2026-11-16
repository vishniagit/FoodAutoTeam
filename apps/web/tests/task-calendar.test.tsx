import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {TaskCalendar} from '../features/tasks/TaskCalendar';
import {api} from '../lib/api';
import {calendarDays,shiftMonth,taskDate,taskInstant} from '../lib/taskCalendar';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const task={id:'a',title:'Проверить поставку',due_at:'2026-10-16T22:30:00Z',status:'open',status_name:'Открыта',priority:'normal',role_name:'Закупщик',assignee_name:'Ирина',product:{code:'SKU-1',name:'Мармелад'}};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0}}})}><TaskCalendar/></QueryClientProvider>)}
beforeEach(()=>{vi.useFakeTimers({toFake:['Date']});vi.setSystemTime(new Date('2026-10-17T12:00:00Z'));vi.mocked(api).mockResolvedValue({items:[task],total:1,more:false})});
afterEach(()=>{vi.useRealTimers();vi.resetAllMocks()});
describe('task calendar',()=>{
 it('keeps undated tasks in a separate searchable list across calendar periods',async()=>{
  vi.mocked(api).mockResolvedValue({items:[{...task,id:'undated',title:'План без даты',due_at:null},task],total:2,more:false});
  mount();const undated=await screen.findByRole('region',{name:'Задачи без срока'});
  expect(within(undated).getByRole('link',{name:/План без даты/}).getAttribute('href')).toBe('/tasks/undated');
  const agenda=screen.getByRole('complementary',{name:'Задачи выбранного дня'});
  expect(within(agenda).queryByText('План без даты')).toBeNull();
  expect(within(screen.getByRole('region',{name:'Задачи по датам'})).queryByText('План без даты')).toBeNull();
  expect(undated.querySelector('time')).toBeNull();expect(undated.querySelector('[data-overdue="true"]')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Неделя'}));fireEvent.click(screen.getByRole('button',{name:'Следующий период'}));
  expect(screen.getByRole('region',{name:'Задачи без срока'})).toBeTruthy();
  fireEvent.change(screen.getByRole('searchbox',{name:'Поиск в календаре'}),{target:{value:'нет совпадений'}});
  expect(screen.queryByRole('region',{name:'Задачи без срока'})).toBeNull();
  fireEvent.change(screen.getByRole('searchbox',{name:'Поиск в календаре'}),{target:{value:'План без даты'}});
  expect(screen.getByRole('region',{name:'Задачи без срока'})).toBeTruthy();
 });
 it('uses Moscow dates across UTC midnight and leap-year month boundaries',()=>{
  expect(taskInstant('2026-10-16T22:30:00').toISOString()).toBe('2026-10-16T22:30:00.000Z');expect(taskDate(task.due_at)).toBe('2026-10-17');expect(taskDate(task.due_at,'UTC')).toBe('2026-10-16');expect(taskDate('2026-10-16T20:59:00Z')).toBe('2026-10-16');
  expect(shiftMonth('2026-12-31',1)).toBe('2027-01-01');
  const days=calendarDays('2028-02-15','month');expect(days).toContain('2028-02-29');expect(days.length%7).toBe(0);
  expect(calendarDays('2026-10-18','week')).toEqual(['2026-10-12','2026-10-13','2026-10-14','2026-10-15','2026-10-16','2026-10-17','2026-10-18']);
 });
 it('selects a real task day, searches by owner, resets search and opens the task',async()=>{
  mount();const agenda=await screen.findByRole('complementary',{name:'Задачи выбранного дня'});
  expect(within(agenda).getByRole('link',{name:/Проверить поставку/}).getAttribute('href')).toBe('/tasks/a');
  fireEvent.change(screen.getByRole('searchbox',{name:'Поиск в календаре'}),{target:{value:'неттакоготовара'}});
  expect(within(agenda).getByRole('heading',{name:'Задач по запросу нет'})).toBeTruthy();
  fireEvent.click(within(agenda).getByRole('button',{name:'Очистить поиск'}));
  fireEvent.change(screen.getByRole('searchbox',{name:'Поиск в календаре'}),{target:{value:'иРиНа SKU-1'}});
  expect(within(agenda).getByRole('link',{name:/Проверить поставку/})).toBeTruthy();
  fireEvent.change(screen.getByRole('searchbox',{name:'Поиск в календаре'}),{target:{value:''}});
  fireEvent.click(screen.getByRole('button',{name:/18 октября 2026.*задач: 0/}));
  expect(within(agenda).getByRole('heading',{name:'Нет открытых задач'})).toBeTruthy();
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
 it('switches to a week and queries the personal queue',async()=>{
  mount();await screen.findByRole('complementary',{name:'Задачи выбранного дня'});
  fireEvent.click(screen.getByRole('button',{name:'Неделя'}));
  expect(screen.getAllByRole('button',{name:/задач: \d/})).toHaveLength(7);
  fireEvent.click(screen.getByRole('button',{name:'Мои задачи'}));
  await vi.waitFor(()=>expect(vi.mocked(api).mock.calls.some(([url])=>url.includes('scope=mine'))).toBe(true));
  fireEvent.click(await screen.findByRole('button',{name:'Следующий период'}));
  expect(screen.getByRole('heading',{name:'24 октября'})).toBeTruthy();
 });
});
