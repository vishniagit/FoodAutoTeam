import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {BusinessCalendar,parseClock} from '../features/settings/Calendar';
import {api} from '../lib/api';
const access=vi.hoisted(()=>({write:true}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:access.write?['team.write']:[]})}));

const defaults=()=>({version:0,timezone:'Europe/Moscow',workweek:[0,1,2,3,4],start_minute:540,end_minute:1080,overrides:[]});
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0}}});return {...render(<QueryClientProvider client={client}><BusinessCalendar/></QueryClientProvider>),client}}
beforeEach(()=>{access.write=true;vi.useFakeTimers({toFake:['Date']});vi.setSystemTime(new Date('2026-10-17T12:00:00Z'));let current=defaults();vi.mocked(api).mockImplementation(async(url,method,body)=>{if(method==='PUT'){current={...body as typeof current,version:current.version+1};return current as never}if(url.endsWith('/preview'))return {due_at:'2026-10-19T14:00:00Z',skipped_dates:['2026-10-18']} as never;return current as never})});
afterEach(()=>{vi.useRealTimers();vi.resetAllMocks()});
describe('business schedule editor',()=>{
 it('allows first saving unchanged defaults and calculates with the saved schedule only',async()=>{
  mount();const save=await screen.findByRole('button',{name:'Сохранить график'});expect((save as HTMLButtonElement).disabled).toBe(false);
  expect((screen.getByRole('button',{name:'Рассчитать срок'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(save);await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([url,method,body])=>url==='/business-calendar'&&method==='PUT'&&JSON.stringify(body)===JSON.stringify(defaults()))).toBe(true));
  await waitFor(()=>expect((screen.getByRole('button',{name:'Рассчитать срок'}) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'Рассчитать срок'}));
  expect(await screen.findByText('Срок задачи')).toBeTruthy();
  expect(vi.mocked(api).mock.calls.find(([url])=>url.endsWith('/preview'))?.[2]).toEqual({start_at:'2026-10-17T09:00:00+03:00',work_minutes:480});
 });
 it('applies a selected day to the draft without saving until explicitly requested',async()=>{
  mount();await screen.findByRole('button',{name:'Сохранить график'});
  fireEvent.click(screen.getByRole('button',{name:/17 октября 2026.*выходной/}));
  fireEvent.change(screen.getByLabelText('Тип дня'),{target:{value:'1'}});fireEvent.change(screen.getByLabelText('Причина исключения'),{target:{value:'Рабочая суббота'}});
  fireEvent.click(screen.getByRole('button',{name:'Применить день'}));
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Сохранить график'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([,method])=>method==='PUT')?.[2]).toMatchObject({overrides:[{date:'2026-10-17',working:true,reason:'Рабочая суббота'}]}));
 });
 it('validates 24-hour input and preserves midnight as minute 1440',async()=>{
  expect(parseClock('24:00',true)).toBe(1440);expect(parseClock('24:00')).toBeNull();expect(parseClock('09:60')).toBeNull();
  mount();await screen.findByRole('button',{name:'Сохранить график'});
  fireEvent.change(screen.getByLabelText('Конец, 24 ч'),{target:{value:'07:00'}});
  expect((screen.getByRole('button',{name:'Сохранить график'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Конец, 24 ч'),{target:{value:'24:00'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить график'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([,method])=>method==='PUT')?.[2]).toMatchObject({end_minute:1440}));
 });
 it('provides a read-only explanation without save or exception forms',async()=>{
  access.write=false;mount();await screen.findByText('Просмотр графика');
  expect(screen.queryByRole('button',{name:'Сохранить график'})).toBeNull();expect(screen.queryByRole('button',{name:'Применить день'})).toBeNull();
  expect((screen.getByLabelText('Начало, 24 ч') as HTMLInputElement).disabled).toBe(true);
 });
});

it('preserves draft hours and the original version when a background update conflicts',async()=>{const {client}=mount();await screen.findByRole('button',{name:'Сохранить график'});fireEvent.change(screen.getByLabelText('Начало, 24 ч'),{target:{value:'10:00'}});await act(async()=>{client.setQueryData(['business-calendar'],{...defaults(),version:99,start_minute:480})});expect(screen.getByLabelText('Начало, 24 ч')).toHaveProperty('value','10:00');await screen.findByRole('button',{name:'Загрузить актуальный график'});vi.mocked(api).mockImplementation(async(_url,method)=>{if(method==='PUT')throw Object.assign(new Error('График изменён'),{status:409});return {...defaults(),version:99,start_minute:480}});fireEvent.click(screen.getByRole('button',{name:'Сохранить график'}));await screen.findByText('График изменён');expect(vi.mocked(api).mock.calls.find(([,method])=>method==='PUT')?.[2]).toMatchObject({version:0,start_minute:600});vi.spyOn(window,'confirm').mockReturnValue(false);fireEvent.click(screen.getByRole('button',{name:'Загрузить актуальный график'}));expect(screen.getByLabelText('Начало, 24 ч')).toHaveProperty('value','10:00');vi.mocked(window.confirm).mockReturnValue(true);fireEvent.click(screen.getByRole('button',{name:'Загрузить актуальный график'}));expect(screen.getByLabelText('Начало, 24 ч')).toHaveProperty('value','08:00')});
