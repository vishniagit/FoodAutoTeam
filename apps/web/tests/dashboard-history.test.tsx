import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {DashboardHistoryWorkspace} from '../components/DashboardHistoryWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockedApi=vi.mocked(api);
const member=():User=>({roles:['buyer'],permissions:['tasks.read'],role_names:{buyer:'Закупщик'},demo:false});
const finance=():User=>({roles:['finance'],permissions:['tasks.read','finance.read'],role_names:{finance:'Финансист'},demo:false});
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function snapshot(title='Активные задачи',value:number|string=3,unit='count'){
 return {id:'saved',as_of:'2030-01-15T12:00:00Z',period_start:'2030-01-09',period_end:'2030-01-15',scope:'current',storage:'local_persisted_database',scope_hash:'a'.repeat(64),source_hash:'b'.repeat(64),cards:[{code:unit==='RUB'?'revenue':'active_tasks',title,value,unit,source:unit==='RUB'?'finance_lines:build_pnl':'tasks.visible',updated_at:'2030-01-15T11:00:00Z',missing_reason:null,basis:'current_persisted_state'}]};
}
function comparison(current=snapshot()){
 return {current,previous_id:null,previous_as_of:null,comparisons:current.cards.map(c=>({code:c.code,unit:c.unit,delta:null as string|null,percent:null as string|null,missing_reason:'no_history' as string|null,percent_missing_reason:'no_history' as string|null,interpretation:'snapshot_difference_not_completion_flow_or_causal_effect'})),history_missing_reason:'no_history' as string|null,window:{minimum_hours:24,maximum_days:30,inclusive:true},automatic_collection:false,external_realtime:false};
}
function reads(current=snapshot(),history:ReturnType<typeof snapshot>[]=[]){
 mockedApi.mockImplementation(path=>Promise.resolve(path.includes('/compare')?comparison(current):{items:history}));
}
beforeEach(()=>{mockedApi.mockReset();});

describe('Ручные срезы и приватность истории',()=>{
 it('показывает отсутствие истории и не выполняет автоматическое сохранение',async()=>{
  reads();render(<DashboardHistoryWorkspace user={member()}/>);
  expect(await screen.findByText('Активные задачи')).toBeTruthy();
  expect(screen.getAllByText('Сохранённых срезов пока нет.').length).toBeGreaterThan(0);
  expect(mockedApi).toHaveBeenCalledWith('/dashboard-history?limit=100');
  expect(mockedApi.mock.calls.every(call=>call[1]!== 'POST')).toBe(true);
 });

 it('показывает точные серверные деньги и разницу без вычисления через float',async()=>{
  const current=snapshot('Выручка','999999999999.99','RUB'),data=comparison(current);
  data.history_missing_reason=null;data.comparisons[0]={...data.comparisons[0],delta:'0.01',percent:'0.00',missing_reason:null,percent_missing_reason:null};
  mockedApi.mockImplementation(path=>Promise.resolve(path.includes('/compare')?data:{items:[current]}));
  render(<DashboardHistoryWorkspace user={finance()}/>);
  expect((await screen.findAllByText('999 999 999 999,99 ₽')).length).toBe(2);
  expect(screen.getByText('Изменение: +0,01 ₽')).toBeTruthy();
  expect(screen.getByText('0,00 %')).toBeTruthy();
 });

 it('повторяет неясное сохранение с тем же ключом и той же проверкой источника',async()=>{
  const current=snapshot(),posts:unknown[]=[];
  mockedApi.mockImplementation((path,method,body)=>{if(method==='POST'){posts.push(body);return posts.length===1?Promise.reject(new Error('Ответ не получен')):Promise.resolve({snapshot:current,replayed:true});}return Promise.resolve(path.includes('/compare')?comparison(current):{items:posts.length>1?[current]:[]});});
  render(<DashboardHistoryWorkspace user={member()}/>);
  await screen.findByText('Активные задачи');
  fireEvent.click(screen.getByRole('button',{name:'Сохранить текущий срез'}));
  expect(await screen.findByRole('alert')).toHaveProperty('textContent','Ответ не получен');
  fireEvent.click(screen.getByRole('button',{name:'Повторить сохранение'}));
  expect(await screen.findByRole('status')).toHaveProperty('textContent','Сохранённый ранее срез подтверждён.');
  expect(posts).toHaveLength(2);expect(posts[1]).toEqual(posts[0]);
  expect(posts[0]).toEqual({idempotency_key:expect.any(String),expected_source_hash:current.source_hash});
 });

 it('снимает старый запрос только при явном начале нового сохранения',async()=>{
  const current=snapshot(),posts:unknown[]=[];
  mockedApi.mockImplementation((path,method,body)=>{if(method==='POST'){posts.push(body);return Promise.reject(new Error('Источники изменились'));}return Promise.resolve(path.includes('/compare')?comparison(current):{items:[]});});
  render(<DashboardHistoryWorkspace user={member()}/>);
  await screen.findByText('Активные задачи');
  fireEvent.click(screen.getByRole('button',{name:'Сохранить текущий срез'}));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button',{name:'Начать новое сохранение'}));
  fireEvent.click(screen.getByRole('button',{name:'Сохранить текущий срез'}));
  await waitFor(()=>expect(posts).toHaveLength(2));
  expect(posts[1]).not.toEqual(posts[0]);
 });

 it('очищает финансовую историю при смене входа и игнорирует старые ответы',async()=>{
  const pending=deferred<unknown>(),initial=snapshot('Секрет прежней организации','100.01','RUB');
  reads(initial,[initial]);
  const view=render(<DashboardHistoryWorkspace user={finance()}/>);
  await screen.findAllByText('Секрет прежней организации');
  mockedApi.mockImplementation(path=>path.includes('/compare')?pending.promise:Promise.resolve({items:[]}));
  fireEvent.click(screen.getByRole('button',{name:'Обновить историю'}));
  reads(snapshot('Новая очередь'));
  view.rerender(<DashboardHistoryWorkspace user={member()}/>);
  expect(screen.queryByText('Секрет прежней организации')).toBeNull();
  await screen.findByText('Новая очередь');
  await act(async()=>pending.resolve(comparison(initial)));
  expect(screen.queryByText('Секрет прежней организации')).toBeNull();
  expect(screen.queryByText('100,01 ₽')).toBeNull();
 });

 it('смена ревизии отбрасывает позднее подтверждение записи и уведомление',async()=>{
  const pending=deferred<unknown>(),notify=vi.fn(),user=member();
  mockedApi.mockImplementation((path,method)=>method==='POST'?pending.promise:Promise.resolve(path.includes('/compare')?comparison():{items:[]}));
  const view=render(<DashboardHistoryWorkspace user={user} revision={1} notify={notify}/>);
  await screen.findByText('Активные задачи');
  fireEvent.click(screen.getByRole('button',{name:'Сохранить текущий срез'}));
  view.rerender(<DashboardHistoryWorkspace user={user} revision={2} notify={notify}/>);
  await act(async()=>pending.resolve({snapshot:snapshot(),replayed:false}));
  expect(notify).not.toHaveBeenCalled();
  expect(screen.queryByRole('status')).toBeNull();
 });

 it('более раннее чтение не заменяет результат ручного обновления',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockImplementation(path=>path.includes('/compare')?pending.promise:Promise.resolve({items:[]}));
  render(<DashboardHistoryWorkspace user={member()}/>);
  reads(snapshot('Свежий расчёт'));
  fireEvent.click(screen.getByRole('button',{name:'Обновить историю'}));
  await screen.findByText('Свежий расчёт');
  await act(async()=>pending.resolve(comparison(snapshot('Запоздалый расчёт'))));
  expect(screen.queryByText('Запоздалый расчёт')).toBeNull();
 });

 it('не показывает финансовый ответ без права и не запрашивает данные без tasks.read',async()=>{
  reads(snapshot('Финансовый секрет','123.45','RUB'),[snapshot('Финансовый секрет','123.45','RUB')]);
  const view=render(<DashboardHistoryWorkspace user={member()}/>);
  await screen.findByLabelText('Сохранённый срез');
  expect(screen.queryByText('Финансовый секрет')).toBeNull();
  expect(screen.queryByText('123,45 ₽')).toBeNull();
  mockedApi.mockClear();
  view.rerender(<DashboardHistoryWorkspace user={{...member(),permissions:[]}}/>);
  expect(screen.getByText('Для истории обзора требуется доступ к задачам.')).toBeTruthy();
  expect(mockedApi).not.toHaveBeenCalled();
 });

 it('передаёт причину нулевого базового значения без выдуманного процента',async()=>{
  const data=comparison();data.history_missing_reason=null;data.comparisons[0]={...data.comparisons[0],delta:'3',missing_reason:null,percent_missing_reason:'zero_baseline'};
  mockedApi.mockImplementation(path=>Promise.resolve(path.includes('/compare')?data:{items:[]}));
  render(<DashboardHistoryWorkspace user={member()}/>);
  expect(await screen.findByText('Изменение: +3')).toBeTruthy();
  expect(screen.getByText('Процент не рассчитывается при исходном значении ноль.')).toBeTruthy();
 });

 it('изменение ролей в прежнем объекте пользователя очищает старую область',async()=>{
  const user=member();reads(snapshot('Старая область'));
  const view=render(<DashboardHistoryWorkspace user={user}/>);
  await screen.findByText('Старая область');
  user.roles=['designer'];reads(snapshot('Новая область'));
  view.rerender(<DashboardHistoryWorkspace user={user}/>);
  expect(screen.queryByText('Старая область')).toBeNull();
  await screen.findByText('Новая область');
 });
});
