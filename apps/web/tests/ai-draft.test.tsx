import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {describe,it,expect,vi,beforeEach} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {AiDraft} from '../ui/AiDraft';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const task=(extra={})=>({code:'content_draft',label:'Черновик карточки товара',enabled:true,can_request:true,version:1,...extra});
const draft={title:'Гранола с клюквой без глютена, 300 г',description:'Первый абзац.\nВторой абзац.',highlights:['Без глютена','С клюквой','300 г'],missing:['Срок годности']};
function mount(state:{task:ReturnType<typeof task>;job:unknown;configurable?:boolean},taskCode='content_draft'){
 vi.mocked(api).mockImplementation(async(url,method)=>{
  if(url==='/v2/ai/status')return {provider_ready:true,configurable:state.configurable??false,daily_limit:200,used_today:0,tasks:[state.task]};
  if(url.startsWith('/v2/ai/jobs/latest'))return {job:state.job};
  if(url==='/v2/ai/jobs'&&method==='POST')return {id:'j2',status:'queued',result:null,error:null,decision:null,finished_at:null};
  if(url.endsWith('/decision'))return {id:'j1',decision:'accepted'};
  return {};
 });
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><AiDraft taskCode={taskCode} subjectId="sku-1"/></QueryClientProvider>);
}
beforeEach(()=>{vi.mocked(api).mockReset();});
describe('AI draft panel',()=>{
 it('asks for a draft with a fresh idempotency key and shows the queue state',async()=>{
  mount({task:task(),job:null});
  fireEvent.click(await screen.findByRole('button',{name:'Подготовить черновик'}));
  expect(await screen.findByText('В очереди…')).toBeTruthy();
  const call=vi.mocked(api).mock.calls.find(([url,method])=>url==='/v2/ai/jobs'&&method==='POST')!;
  expect(call[2]).toMatchObject({task_code:'content_draft',subject_id:'sku-1'});
  expect(String((call[2] as {idempotency_key:string}).idempotency_key)).toMatch(/^ai-/);
 });
 it('shows the finished draft, what is missing, and records the decision',async()=>{
  mount({task:task(),job:{id:'j1',status:'done',result:draft,error:null,decision:null,finished_at:'2026-10-27T08:00:00Z'}});
  expect(await screen.findByRole('heading',{name:draft.title})).toBeTruthy();
  expect(screen.getByText('Второй абзац.')).toBeTruthy();
  expect(screen.getByText(/Срок годности/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Подходит'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([url,,body])=>url==='/v2/ai/jobs/j1/decision'&&(body as {rating:number}).rating===1)).toBe(true));
 });
 it('stays hidden for people who cannot ask and hints the admin when the task is off',async()=>{
  mount({task:task({can_request:false}),job:null});
  await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalled());
  expect(screen.queryByRole('button',{name:'Подготовить черновик'})).toBeNull();
 });
 it('tells the admin where to switch the task on',async()=>{
  mount({task:task({enabled:false}),job:null,configurable:true});
  expect(await screen.findByText(/можно включить в настройках ИИ/)).toBeTruthy();
 });

 it('shows the day summary with its first step',async()=>{
  mount({task:task({code:'day_summary',label:'Сводка дня'}),job:{id:'j3',status:'done',result:{headline:'Вчера Ozon ниже обычного',points:['Ozon: −4 %','WB: +1 %'],first_step:'Проверить цены на Ozon'},error:null,decision:null,finished_at:'2026-10-27T08:00:00Z'}},'day_summary');
  expect(await screen.findByRole('heading',{name:'Вчера Ozon ниже обычного'})).toBeTruthy();
  expect(screen.getByText('Проверить цены на Ozon')).toBeTruthy();
  expect(screen.getByRole('button',{name:'Обновить сводку'})).toBeTruthy();
 });
});
