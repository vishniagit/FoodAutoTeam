import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {RoleDashboardWorkspace} from '../components/RoleDashboardWorkspace';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockedApi=vi.mocked(api);
const head:User={roles:['head'],permissions:['tasks.read','finance.read'],role_names:{},demo:false};
const designer:User={...head,roles:['designer'],permissions:['tasks.read','design.read']};
const card=(code:string,value:number|string|null)=>({code,title:code==='revenue'?'Приватная выручка':'Активные задачи',value,unit:code==='revenue'?'RUB':'count',source:'tasks.visible',updated_at:null,missing_reason:value===null?'no_source_records':null,basis:'current_persisted_state',trend:null,trend_missing_reason:'no_comparable_historical_snapshot'});
const report=(cards:ReturnType<typeof card>[],actions:unknown[]=[])=>({cards,actions,as_of:'2026-10-06T10:00:00Z',period_start:'2026-09-30T10:00:00Z',actions_total:actions.length,actions_limit:8,scope:'visible_tasks_and_permission_scoped_tenant_sources',limitations:{storage:'local_persisted_database',external_realtime:false,trends:'historical_snapshots_not_available',finance_row_limit:10000,completion_timestamp:'not_available_snapshot_only'}});
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{mockedApi.mockReset();});
describe('Обзор роли',()=>{
 it('различает измеренный ноль и отсутствие источника, не выдаёт время расчёта за свежесть',async()=>{
  mockedApi.mockResolvedValue(report([card('active_tasks',0),{...card('overdue_tasks',null),title:'Просроченные задачи'}]));
  render(<RoleDashboardWorkspace user={designer} onNavigate={vi.fn()}/>);
  expect(await screen.findByText('0')).toBeTruthy();expect(screen.getByText('Нет данных')).toBeTruthy();
  expect(screen.getAllByText('Время обновления источника неизвестно.')).toHaveLength(2);
  expect(screen.getAllByText('Тренд недоступен: нет сопоставимых исторических срезов.')).toHaveLength(2);
  expect(screen.getByText(/свежесть внешних систем не подтверждена/)).toBeTruthy();
 });
 it('очищает финансовые данные при смене пользователя и отбрасывает старый refresh',async()=>{
  const old=deferred<unknown>();mockedApi.mockResolvedValueOnce(report([card('revenue','999')])).mockReturnValueOnce(old.promise).mockResolvedValueOnce(report([card('active_tasks',3)]));
  const view=render(<RoleDashboardWorkspace user={head} onNavigate={vi.fn()}/>);
  await screen.findByRole('button',{name:/Приватная выручка/});fireEvent.click(screen.getByRole('button',{name:'Обновить обзор'}));
  view.rerender(<RoleDashboardWorkspace user={designer} onNavigate={vi.fn()}/>);
  expect(screen.queryByText('Приватная выручка')).toBeNull();await screen.findByText('3');
  await act(async()=>{old.resolve(report([card('revenue','1234567')]));});
  expect(screen.queryByText('Приватная выручка')).toBeNull();expect(screen.getByText('3')).toBeTruthy();
 });
 it('не отображает денежные карточки без финансовых прав даже при неверном ответе',async()=>{
  mockedApi.mockResolvedValue(report([card('revenue','100'),card('active_tasks',1)]));
  render(<RoleDashboardWorkspace user={designer} onNavigate={vi.fn()}/>);
  await screen.findByText('1');expect(screen.queryByText('Приватная выручка')).toBeNull();expect(screen.queryByRole('link')).toBeNull();
 });
 it('ограничивает действия восемью и открывает задачи',async()=>{
  const navigate=vi.fn();const actions=Array.from({length:10},(_,index)=>({id:String(index),title:'Задача '+index,role:'designer',status:'open',due_at:'2026-10-07T00:00:00Z',overdue:false}));
  mockedApi.mockResolvedValue(report([card('active_tasks',10)],actions));
  render(<RoleDashboardWorkspace user={designer} onNavigate={navigate}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Задача 0'}));expect(screen.getByRole('complementary',{name:'Предпросмотр задачи'})).toBeTruthy();expect(navigate).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Открыть список задач'}));expect(navigate).toHaveBeenCalledWith('tasks');expect(screen.queryByRole('button',{name:'Задача 8'})).toBeNull();
 });
 it('не запрашивает обзор без доступа к задачам и игнорирует прежний initial request',async()=>{
  const pending=deferred<unknown>();mockedApi.mockReturnValueOnce(pending.promise);
  const view=render(<RoleDashboardWorkspace user={head} onNavigate={vi.fn()}/>);
  await waitFor(()=>expect(mockedApi).toHaveBeenCalledTimes(1));
  view.rerender(<RoleDashboardWorkspace user={{...designer,permissions:[]}} onNavigate={vi.fn()}/>);
  await act(async()=>{pending.resolve(report([card('revenue','100')]));});
  expect(screen.getByText('Для просмотра обзора требуется доступ к задачам.')).toBeTruthy();expect(mockedApi).toHaveBeenCalledTimes(1);expect(screen.queryByText('Приватная выручка')).toBeNull();
 });
});
