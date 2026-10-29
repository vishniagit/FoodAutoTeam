import {render,screen,fireEvent,within,waitFor} from '@testing-library/react';
import {describe,it,expect,vi,beforeEach} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {AssistantPanel,AnswerText,askInBackground,explainQuestion,suggestions} from '../features/workspace/Assistant';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const status=(extra={})=>({available:true,problems:[],enabled:true,route_version:1,model:'gpt-6.1-sol',provider:'openai',configurable:true,
 budget:{monthly_limit:'100.0000',spent:'0.2800',reserved:'0.0000'},tenant_budget:{monthly_limit:null,spent:'0',reserved:'0'},retention_days:30,hourly_limit:30,data_sources:['Обзор финансов'],...extra});
function mount(value=status(),path='/finance/pnl'){
 vi.mocked(api).mockImplementation(async(url,method,body)=>{
  if(url==='/assistant/status')return value;
  if(url==='/assistant/ask')return {conversation_id:'c1',message:{id:'m1',role:'assistant',text:'Откройте /finance/pnl/manual.\n\n- Шаг один\n- Шаг два',sources:[{kind:'help',title:'Финансы → P&L',href:'/team/knowledge?doc=guide-finance#kb-pnl'}],rating:null,question:(body as {question:string}).question}};
  if(url==='/assistant/settings')return status({enabled:(body as {enabled:boolean}).enabled});
  if(url==='/assistant/conversations')return {items:[{id:'c1',title:'Как заполнить P&L?',updated_at:'2026-10-26T10:00:00Z'}]};
  if(url==='/assistant/conversations/c1'&&(method??'GET')==='GET')return {id:'c1',messages:[{id:'u1',role:'user',text:'Как заполнить P&L?',sources:[],rating:null},{id:'m1',role:'assistant',text:'Старый ответ',sources:[],rating:1}]};
  if(url.endsWith('/rating'))return {id:'m1',role:'assistant',text:'x',sources:[],rating:(body as {rating:number|null}).rating};
  return {};
 });
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><AssistantPanel open onOpenChange={()=>{}} path={path}/></QueryClientProvider>);
}
beforeEach(()=>{vi.mocked(api).mockReset();});
describe('system assistant panel',()=>{
 it('suggests questions for the current section and sends one with the page',async()=>{
  mount();
  fireEvent.click(await screen.findByRole('button',{name:'Как заполнить P&L за месяц?'}));
  const thread=await screen.findByRole('list',{name:'Разговор'});
  await within(thread).findByText('Шаг один');
  const call=vi.mocked(api).mock.calls.find(([url])=>url==='/assistant/ask')!;
  expect(call[2]).toMatchObject({question:'Как заполнить P&L за месяц?',page:'/finance/pnl',conversation_id:null});
  expect(within(thread).getByRole('link',{name:'/finance/pnl/manual'}).getAttribute('href')).toBe('/finance/pnl/manual');
  expect(within(thread).getByRole('link',{name:'Финансы → P&L'}).getAttribute('href')).toBe('/team/knowledge?doc=guide-finance#kb-pnl');
 });
 it('explains the current page by its name with one button',async()=>{
  mount();
  fireEvent.click(await screen.findByRole('button',{name:'Объяснить страницу'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([url])=>url==='/assistant/ask')).toBe(true));
  const call=vi.mocked(api).mock.calls.find(([url])=>url==='/assistant/ask')!;
  expect(call[2]).toMatchObject({question:'Объясни страницу «P&L»: что на ней показано и что сделать дальше?',page:'/finance/pnl'});
  expect(explainQuestion('/unknown')).toBe('Объясни эту страницу: что на ней показано и что сделать дальше?');
 });
 it('keeps the conversation for follow-up questions and rates answers',async()=>{
  mount();
  const box=await screen.findByLabelText('Вопрос помощнику');
  fireEvent.change(box,{target:{value:'Первый вопрос'}});fireEvent.keyDown(box,{key:'Enter'});
  await screen.findByText('Шаг один');
  fireEvent.change(box,{target:{value:'Второй вопрос'}});fireEvent.click(screen.getByRole('button',{name:'Спросить'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.filter(([url])=>url==='/assistant/ask')).toHaveLength(2));
  expect(vi.mocked(api).mock.calls.filter(([url])=>url==='/assistant/ask')[1][2]).toMatchObject({question:'Второй вопрос',conversation_id:'c1'});
  fireEvent.click(screen.getAllByRole('button',{name:'Полезный ответ'})[0]);
  await waitFor(()=>expect(screen.getAllByRole('button',{name:'Полезный ответ'})[0].getAttribute('aria-pressed')).toBe('true'));
 });
 it('restores the question after a failure so it can be resent',async()=>{
  mount();
  vi.mocked(api).mockImplementation(async url=>{if(url==='/assistant/status')return status();throw Object.assign(new Error('Лимит запросов ИИ-провайдера исчерпан. Повторите позже.'),{status:502});});
  const box=await screen.findByLabelText('Вопрос помощнику');
  fireEvent.change(box,{target:{value:'Вопрос'}});fireEvent.keyDown(box,{key:'Enter'});
  expect(await screen.findByText('Лимит запросов ИИ-провайдера исчерпан. Повторите позже.')).toBeTruthy();
  expect((box as HTMLTextAreaElement).value).toBe('Вопрос');
  expect(within(screen.getByRole('list',{name:'Разговор'})).queryByText('Вопрос')).toBeNull();
 });
 it('explains why it is off and lets the administrator enable it',async()=>{
  mount(status({available:false,enabled:false,problems:['Помощник выключен в настройках.']}));
  expect(await screen.findByText('Помощник выключен в настройках.')).toBeTruthy();
  expect((screen.getByLabelText('Вопрос помощнику') as HTMLTextAreaElement).disabled).toBe(true);
  expect(screen.queryByRole('region',{name:'Подсказки'})).toBeNull();
  fireEvent.click(screen.getByLabelText('Помощник включён'));
  fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));
  await screen.findByText('Сохранено');
  expect(vi.mocked(api).mock.calls.find(([url])=>url==='/assistant/settings')?.[2]).toEqual({enabled:true,monthly_limit:'100.0000',route_version:1});
 });
 it('opens and deletes saved conversations',async()=>{
  mount();
  fireEvent.click(await screen.findByRole('button',{name:'История'}));
  fireEvent.click(await screen.findByRole('button',{name:/^Как заполнить P&L\?/}));
  expect(await screen.findByText('Старый ответ')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'История'}));
  fireEvent.click(await screen.findByRole('button',{name:'Удалить разговор: Как заполнить P&L?'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([url,method])=>url==='/assistant/conversations/c1'&&method==='DELETE')).toBe(true));
 });
 it('renders model text without HTML and picks section suggestions',()=>{
  render(<AnswerText text={'<img src=x onerror=alert(1)> **важно**\n- пункт'} close={()=>{}}/>);
  expect(document.querySelector('img')).toBeNull();
  expect(screen.getByText(/<img src=x onerror=alert\(1\)> важно/)).toBeTruthy();
  expect(suggestions('/settings/rules')[0]).toBe('Какие правила сигналов сейчас выключены?');
  expect(suggestions('/unknown')).toContain('С чего начать настройку системы?');
 });
 it('asks in the background and polls until the answer is stored or has failed',async()=>{
  const states=[{status:'pending'},{status:'done',conversation_id:'c9',message:{id:'m9',role:'assistant',text:'Готово',sources:[],rating:null}}];
  vi.mocked(api).mockImplementation(async url=>url==='/assistant/ask'?{call_id:'k1',status:'pending'}:states.shift());
  await expect(askInBackground({question:'Вопрос'},1)).resolves.toMatchObject({conversation_id:'c9',message:{text:'Готово'}});
  expect(vi.mocked(api).mock.calls.map(([url])=>url)).toEqual(['/assistant/ask','/assistant/answers/k1','/assistant/answers/k1']);
  expect(vi.mocked(api).mock.calls[0][2]).toMatchObject({question:'Вопрос',background:true});
  vi.mocked(api).mockImplementation(async url=>url==='/assistant/ask'?{call_id:'k2',status:'pending'}:{status:'failed',error:'Лимит запросов'});
  await expect(askInBackground({question:'Вопрос'},1)).rejects.toThrow('Лимит запросов');
  vi.mocked(api).mockImplementation(async url=>url==='/assistant/ask'?{call_id:'k3',status:'pending'}:{status:'pending'});
  await expect(askInBackground({question:'Вопрос'},1,3)).rejects.toThrow('10 минут');
 });
});
