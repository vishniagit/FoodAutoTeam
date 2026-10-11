import {act,fireEvent,render,screen} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {RoleDashboardWorkspace} from '../components/RoleDashboardWorkspace';
import {formatDashboardMoney} from '../components/roleDashboardCharts';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const mock=vi.mocked(api);
const user:User={roles:['head'],permissions:['tasks.read','finance.read'],role_names:{},demo:false};
const metric=(code:string,value:number|string|null)=>({code,title:code,value,unit:code==='revenue'?'RUB':'count',source:'tasks.visible',updated_at:null,missing_reason:null,basis:'current_persisted_state',trend:null,trend_missing_reason:'no_comparable_historical_snapshot'});
const report=(cards:ReturnType<typeof metric>[],actions:unknown[]=[])=>({as_of:'2026-10-06T10:00:00Z',period_start:'2026-09-30',cards,actions,actions_total:20,actions_limit:8,scope:'visible_tasks_and_permission_scoped_tenant_sources',limitations:{storage:'local_persisted_database',external_realtime:false,trends:'historical_snapshots_not_available',finance_row_limit:10000,completion_timestamp:'not_available_snapshot_only'}});
beforeEach(()=>mock.mockReset());
describe('Фактические визуализации обзора',()=>{
 it('считает долю ожидания внутри активных задач, не прибавляет просроченные к общему числу',async()=>{
  mock.mockResolvedValue(report([metric('active_tasks',20),metric('waiting_tasks',5),metric('overdue_tasks',3)]));
  render(<RoleDashboardWorkspace user={user} onNavigate={vi.fn()}/>);
  fireEvent.click(await screen.findByText('Аналитика текущего среза'));expect(screen.getByRole('img',{name:'В ожидании 5 из 20 активных задач'})).toBeTruthy();
  expect(screen.getByText('5 задач · 25%')).toBeTruthy();expect(screen.getByText('15 задач')).toBeTruthy();
  expect(screen.getByText('Требуют внимания: 3 просроченных задач.')).toBeTruthy();
  expect(screen.queryByText('23')).toBeNull();
 });
 it('распределение действий строит только по показанным восьми задачам',async()=>{
  const actions=Array.from({length:10},(_,i)=>({id:String(i),title:'Действие '+i,role:'head',status:i<6?'open':'waiting',due_at:'2026-10-07T10:00:00Z',overdue:false}));
  mock.mockResolvedValue(report([metric('active_tasks',20),metric('waiting_tasks',2)],actions));
  render(<RoleDashboardWorkspace user={user} onNavigate={vi.fn()}/>);
  fireEvent.click(await screen.findByText('Аналитика текущего среза'));expect(screen.getByRole('img',{name:'Распределение статусов показанных действий'})).toBeTruthy();
  expect(screen.getByText('6 задач')).toBeTruthy();expect(screen.getAllByText('2 задач').length).toBeGreaterThan(0);
  expect(screen.queryByText('Действие 8')).toBeNull();expect(screen.getByText('Показано 8 из 20')).toBeTruthy();
  expect(screen.getByText('Выборка показанных задач; не распределение всей организации.')).toBeTruthy();
 });
 it('не рисует выдуманное распределение при отсутствующем или несовместимом источнике',async()=>{
  mock.mockResolvedValue(report([metric('active_tasks',2),metric('waiting_tasks',3),metric('overdue_tasks',null)]));
  render(<RoleDashboardWorkspace user={user} onNavigate={vi.fn()}/>);
  fireEvent.click(await screen.findByText('Аналитика текущего среза'));expect(screen.getByText('Недостаточно данных для распределения активных задач.')).toBeTruthy();
  expect(screen.queryByRole('img')).toBeNull();expect(screen.getByText('Количество просроченных задач неизвестно.')).toBeTruthy();
 });
 it('денежная карточка сохраняет точные копейки большого серверного Decimal',async()=>{
  mock.mockResolvedValue(report([metric('revenue','9999999999999999.99')]));
  render(<RoleDashboardWorkspace user={user} onNavigate={vi.fn()}/>);
  expect((await screen.findByText('9 999 999 999 999 999,99 ₽')).textContent).toBe('9\u00a0999\u00a0999\u00a0999\u00a0999\u00a0999,99\u00a0₽');
  expect(formatDashboardMoney('-1000.01')).toBe('-1\u00a0000,01\u00a0₽');
  expect(formatDashboardMoney('not-money')).toBe('Нет данных');
 });
 it('отбрасывает приватный ответ после изменения прав в том же объекте пользователя',async()=>{
  let resolve!:(value:unknown)=>void;mock.mockReturnValue(new Promise(done=>{resolve=done;}));
  const actor={...user,permissions:[...user.permissions]};
  render(<RoleDashboardWorkspace user={actor} onNavigate={vi.fn()}/>);
  actor.permissions=['tasks.read'];
  await act(async()=>{resolve(report([metric('revenue','123456.99')]));});
  expect(screen.queryByText('revenue')).toBeNull();expect(screen.getByText('Загрузка обзора…')).toBeTruthy();
 });
 it('фильтры и поиск меняют только ближайшие строки без новых запросов и сохраняют глобальный итог',async()=>{
  const actions=[{id:'1',title:'Проверить макет',role:'head',status:'open',due_at:'2026-10-07T10:00:00Z',overdue:true},{id:'2',title:'Ждать согласования',role:'head',status:'waiting',due_at:'2026-10-08T10:00:00Z',overdue:false}];
  mock.mockResolvedValue(report([metric('active_tasks',20),metric('waiting_tasks',5)],actions));
  render(<RoleDashboardWorkspace user={user} onNavigate={vi.fn()}/>);
  await screen.findByRole('button',{name:'Проверить макет'});
  fireEvent.click(screen.getByRole('button',{name:'Просроченные'}));
  expect(screen.queryByRole('button',{name:'Ждать согласования'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'В ожидании'}));
  expect(screen.getByRole('button',{name:'Ждать согласования'})).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Проверить макет'})).toBeNull();
  fireEvent.change(screen.getByLabelText('Поиск в показанных действиях'),{target:{value:'макет'}});
  expect(screen.getByText('В показанной выборке нет задач по этому фильтру.')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Все'}));expect(screen.getByRole('button',{name:'Проверить макет'})).toBeTruthy();
  expect(screen.getByText('Показано 2 из 20')).toBeTruthy();expect(mock).toHaveBeenCalledTimes(1);
 });
 it('показатель открывает разрешённый раздел, поздний отзыв права запрещает переход',async()=>{
  const navigate=vi.fn(),actor={...user,permissions:[...user.permissions]};
  mock.mockResolvedValue(report([metric('revenue','10.01')]));
  render(<RoleDashboardWorkspace user={actor} onNavigate={navigate}/>);
  const link=await screen.findByRole('button',{name:/revenue/});fireEvent.click(link);
  expect(navigate).toHaveBeenCalledWith('finance');actor.permissions=['tasks.read'];fireEvent.click(link);
  expect(navigate).toHaveBeenCalledTimes(1);
 });

 it('предпросмотр показывает только фактические поля, закрывается Escape и сбрасывается при новой сессии',async()=>{
  const actions=[{id:'task1',title:'Выбранная задача',role:'head',status:'waiting',due_at:'2026-10-07T10:00:00Z',overdue:true}];
  mock.mockResolvedValue(report([metric('active_tasks',20)],actions));const navigate=vi.fn();
  const view=render(<RoleDashboardWorkspace user={user} onNavigate={navigate}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Выбранная задача'}));
  expect(screen.getByRole('complementary',{name:'Предпросмотр задачи'})).toBeTruthy();
  expect(screen.getByText(/Снимок на/)).toBeTruthy();expect(navigate).not.toHaveBeenCalled();expect(mock).toHaveBeenCalledTimes(1);
  fireEvent.keyDown(screen.getByRole('button',{name:'Закрыть предпросмотр'}),{key:'Escape'});
  expect(screen.queryByRole('complementary')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Выбранная задача'}));
  view.rerender(<RoleDashboardWorkspace user={{...user}} onNavigate={navigate}/>);
  expect(screen.queryByRole('complementary')).toBeNull();
 });

});
