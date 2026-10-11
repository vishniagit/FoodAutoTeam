import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {TeamDigestsWorkspace} from '../components/TeamDigestsWorkspace';
import {date,type User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
import {api} from '../lib/api';
const request=vi.mocked(api);
const user:User={roles:['head'],permissions:['notifications.read','automation.write','tasks.read','finance.read'],role_names:{},demo:true};
const policy={id:null,role:'head',role_name:'Руководитель',version:0,enabled:false,daily_enabled:false,weekly_enabled:false,timezone:'Europe/Moscow',daily_minute:540,daily_weekdays:[0,1,2,3,4],weekly_weekday:0,weekly_minute:540};
const delivery={id:'d',role:'head',frequency:'daily',window_key:'2026-10-05',policy_version:1,as_of:'2026-10-06T06:00:00Z',period_start:'2026-10-04T21:00:00Z',period_end:'2026-10-05T21:00:00Z',counts:{active_tasks:7,unread_notifications:2},financials:{missing_reason:null,profit_missing_reason:null,totals:{revenue:'999999999999.99',profit:'0.01'},source:'ledger',updated_at:null,top:[],bottom:[]},links:[]};
beforeEach(()=>{request.mockReset();request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[]});});
afterEach(cleanup);
describe('team digest schedules',()=>{
 it('loading never enables or runs a schedule',async()=>{
  render(<TeamDigestsWorkspace user={user}/>);await screen.findByText('Расписание · версия 0');
  expect((screen.getByLabelText('Включить расписание роли') as HTMLInputElement).checked).toBe(false);
  expect(request.mock.calls.every(call=>call[1]===undefined)).toBe(true);
  expect(screen.getByText('Доступных сводок пока нет.')).toBeTruthy();
 });
 it('save sends the exact CAS version and selected local schedule',async()=>{
  render(<TeamDigestsWorkspace user={user}/>);await screen.findByText('Расписание · версия 0');
  fireEvent.click(screen.getByLabelText('Включить расписание роли'));fireEvent.click(screen.getByLabelText('Ежедневная сводка'));
  fireEvent.change(screen.getByLabelText('Время ежедневной сводки'),{target:{value:'10:15'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить расписание'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/team-digests/policies/head','PUT',expect.objectContaining({version:0,enabled:true,daily_enabled:true,daily_minute:615})));
 });
 it('a role without configuration access can only read',async()=>{
  render(<TeamDigestsWorkspace user={{...user,permissions:['notifications.read']}}/>);await screen.findByText('Расписание · версия 0');
  expect(screen.queryByRole('button',{name:'Сохранить расписание'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Проверить наступившее окно'})).toBeNull();
 });
 it('redacts revoked financial/task permissions even for a malformed server response',async()=>{
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[delivery]});
  render(<TeamDigestsWorkspace user={{...user,permissions:['notifications.read']}}/>);await screen.findByText(/Не прочитаны ролью сейчас/);
  expect(screen.queryByText('Активные задачи сейчас')).toBeNull();expect(screen.queryByText(/999/)).toBeNull();
 });
 it('keeps monetary decimal strings exact',async()=>{
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[delivery]});
  render(<TeamDigestsWorkspace user={user}/>);await screen.findByText(/999.999.999.999,99/);expect(screen.getByText(/0,01 ₽/)).toBeTruthy();
 });
 it('ignores the previous user response after identity changes',async()=>{
  let resolve!:(value:unknown)=>void;request.mockImplementation((path)=>path.includes('/policies')?new Promise(done=>{resolve=done;}):Promise.resolve({items:[]}));
  const view=render(<TeamDigestsWorkspace user={user}/>);view.rerender(<TeamDigestsWorkspace user={{...user,permissions:[]}}/>);
  resolve({items:[policy]});await waitFor(()=>expect(screen.getByText('Нет доступа к уведомлениям.')).toBeTruthy());expect(screen.queryByText('Расписание · версия 0')).toBeNull();
 });
 it('blocks empty weekdays locally and lets the user correct the schedule without losing other edits',async()=>{
  render(<TeamDigestsWorkspace user={user}/>);await screen.findByText('Расписание · версия 0');
  fireEvent.change(screen.getByLabelText('Время ежедневной сводки'),{target:{value:'11:25'}});
  for(const day of ['Пн','Вт','Ср','Чт','Пт'])fireEvent.click(screen.getByLabelText(day));
  fireEvent.click(screen.getByRole('button',{name:'Сохранить расписание'}));
  expect(screen.getByRole('alert').textContent).toContain('Выберите хотя бы один день недели');
  expect(request.mock.calls.every(call=>call[1]===undefined)).toBe(true);
  fireEvent.click(screen.getByLabelText('Сб'));fireEvent.click(screen.getByRole('button',{name:'Сохранить расписание'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/team-digests/policies/head','PUT',expect.objectContaining({daily_weekdays:[5],daily_minute:685})));
 });
 it.each([
  ['financial_access_required','У роли нет доступа к финансовым данным'],
  ['no_source_records','За выбранный период нет сохранённых финансовых строк'],
  ['row_limit_exceeded','более 10 000 финансовых строк'],
  ['unresolved_ledger','Финансовые строки требуют разбора статей'],
  ['permission_scope_changed','Права роли изменились после расчёта'],
 ])('explains %s in Russian without displaying internal codes',async(code,description)=>{
  const absent={...delivery,financials:{...delivery.financials,source:'finance_lines:build_pnl',missing_reason:code,totals:{revenue:null,profit:null}}};
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[absent]});
  render(<TeamDigestsWorkspace user={user}/>);await screen.findByText(new RegExp(description));
  expect(screen.getByText(/Сохранённые финансовые строки · расчёт прибыли и убытков/)).toBeTruthy();
  expect(screen.queryByText(new RegExp(code))).toBeNull();expect(screen.queryByText(/finance_lines:build_pnl/)).toBeNull();
 });
 it('explains missing cost independently while preserving the available exact revenue',async()=>{
  const absent={...delivery,financials:{...delivery.financials,profit_missing_reason:'cost_missing',totals:{revenue:'999999999999.99',profit:null}}};
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[absent]});
  render(<TeamDigestsWorkspace user={user}/>);await screen.findByText(/В исходных строках не хватает данных о себестоимости/);
  expect(screen.getByText(/999.999.999.999,99/)).toBeTruthy();expect(screen.getByText(/Источник: Финансовый реестр/)).toBeTruthy();
  expect(screen.queryByText(/cost_missing/)).toBeNull();
 });
 it('uses a readable fallback for an unknown reason and source',async()=>{
  const absent={...delivery,financials:{...delivery.financials,missing_reason:'future_internal_code',source:'future_source'}};
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[absent]});
  render(<TeamDigestsWorkspace user={user}/>);await screen.findByText(/Причина отсутствия данных не распознана/);
  expect(screen.getByText(/Источник: Источник не подтверждён/)).toBeTruthy();expect(screen.queryByText(/future_/)).toBeNull();
 });

 it('keeps old deliveries readable without inventing missing section values',async()=>{
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[delivery]});
  render(<TeamDigestsWorkspace user={{...user,permissions:[...user.permissions,'catalog.read','sales.read','reviews.read']}}/>);
  await screen.findByRole('region',{name:'Цены'});
  expect(screen.getAllByText(/этот раздел отсутствует в сохранённой сводке/)).toHaveLength(4);
 });
 it('double-guards financial sections and operational domains even if the server returns unredacted data',async()=>{
  const snapshot={...delivery,sections:{prices:section({items:[{code:'PRIVATE-PRICE',price:'123.45'}]}),advertising:section({items:[{sku_id:'PRIVATE-ADS',ad_spend:'345.67'}]}),stock:section({items:[{code:'VISIBLE-STOCK',registered_stock:0,risk_basis:'registered_stock_nonpositive',cover_days:'SECRET-COVER',lead_days:888},{code:'PRIVATE-COVERAGE',registered_stock:7,risk_basis:'coverage_below_lead_days'}],counts:{nonpositive_stock:1,risk_skus:999}}),reviews:section({items:[{sku_id:'PRIVATE-REVIEW',rating:1}]})}};
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[snapshot]});
  const view=render(<TeamDigestsWorkspace user={{...user,permissions:['notifications.read','catalog.read','sales.read']}}/>);await screen.findByRole('region',{name:'Остатки'});
  expect(screen.queryByRole('region',{name:'Цены'})).toBeNull();expect(screen.queryByRole('region',{name:'Реклама'})).toBeNull();expect(screen.queryByRole('region',{name:'Отзывы'})).toBeNull();expect(screen.queryByText(/PRIVATE-PRICE|PRIVATE-ADS|PRIVATE-REVIEW/)).toBeNull();
  view.rerender(<TeamDigestsWorkspace user={{...user,permissions:['notifications.read','catalog.read']}}/>);const stock=await screen.findByRole('region',{name:'Остатки'});
  expect(within(stock).getByText(/VISIBLE-STOCK/)).toBeTruthy();expect(within(stock).queryByText(/SECRET-COVER|PRIVATE-COVERAGE|888|999/)).toBeNull();expect(within(stock).getByText(/Для расчёта покрытия нужны права/)).toBeTruthy();
  view.rerender(<TeamDigestsWorkspace user={{...user,permissions:['notifications.read','finance.read']}}/>);await screen.findByText(/Выручка за период/);expect(screen.queryByRole('region',{name:'Цены'})).toBeNull();expect(screen.queryByRole('region',{name:'Реклама'})).toBeNull();
 });
 it('preserves observed zeros separately from absent data and shows manual dates and calculation basis',async()=>{
  const snapshot={...delivery,sections:{prices:section({state:'no_data',missing_reason:'no_source_records',counts:{},items:[]}),advertising:section({items:[{sku_id:'ad',revenue:'0.00',ad_spend:'0.00',drr_pct:null,max_drr_pct:null,observed_days:1}],counts:{undefined_groups:1}}),stock:section({counts:{registered_skus:1,nonpositive_stock:0,risk_skus:0},items:[],source_freshness:{state:'stale',declared_as_of:'2026-10-01T06:00:00Z'}}),reviews:section({items:[{sku_id:'review',rating:1,safety_flag:true,status:'new',text:'PRIVATE RAW REVIEW',account_secret:'PRIVATE CREDENTIAL'}],counts:{registered_in_period:1}})}};
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[snapshot]});render(<TeamDigestsWorkspace user={{...user,permissions:[...user.permissions,'catalog.read','sales.read','reviews.read']}}/>);
  const stock=await screen.findByRole('region',{name:'Остатки'});expect(within(stock).getAllByText('0')).toHaveLength(2);expect(within(stock).getByText(/Фактическая доступность на складе, резервы и карантин не учитываются/)).toBeTruthy();expect(within(stock).getByText(/Ручная отметка актуальности устарела/)).toBeTruthy();expect(within(stock).getByText(/Снимок рассчитан:/).textContent).toContain(date(delivery.as_of));expect(within(stock).getByText(/Ручная отметка актуальности устарела/).textContent).toContain(date('2026-10-01T06:00:00Z'));expect(within(stock).getByText(/Последнее изменение источника:/).textContent).toContain(date('2026-10-05T06:00:00Z'));
  expect(within(screen.getByRole('region',{name:'Цены'})).getByText(/Нет сохранённых данных за период/)).toBeTruthy();const ad=screen.getByRole('region',{name:'Реклама'});expect(within(ad).getByText(/выручка 0,00 ₽ · расходы на рекламу 0,00 ₽ · ДРР не определена: нулевая выручка/)).toBeTruthy();
  expect(screen.queryByText(/PRIVATE RAW REVIEW|PRIVATE CREDENTIAL/)).toBeNull();expect(within(screen.getByRole('region',{name:'Отзывы'})).getByText(/регистрацией отзыва в платформе/)).toBeTruthy();
 });
 it('bounds section lists and uses SKU-period ranking while retaining legacy row grouping',async()=>{
  const snapshot={...delivery,financials:{...delivery.financials,basis:'sku_period',top:[{code:'NEW-TOP',name:'Товар',channel:'IGNORED-CHANNEL',day:'IGNORED-DAY',revenue:'2.00',profit:'1.00'}]},sections:{prices:section({items:Array.from({length:30},(_,i)=>({code:'PRICE-'+i,price:'1.00',floor:'2.00',ceiling:'3.00',direction:'below'})),items_total:30,truncated:true})}};
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[snapshot]});const view=render(<TeamDigestsWorkspace user={{...user,permissions:[...user.permissions,'catalog.read']}}/>);await screen.findByText(/Наибольшие значения прибыли по товарам за весь период/);
  expect(screen.queryByText(/IGNORED-CHANNEL|IGNORED-DAY/)).toBeNull();const prices=screen.getByRole('region',{name:'Цены'});expect(within(prices).getAllByText(/PRICE-/)).toHaveLength(25);expect(within(prices).getByText(/Показано: 25 из 30/)).toBeTruthy();
  request.mockImplementation(async(path)=>path.includes('/policies')?{items:[policy]}:{items:[delivery]});view.rerender(<TeamDigestsWorkspace user={{...user,permissions:[...user.permissions,'catalog.read']}}/>);await screen.findByText(/Наибольшие значения прибыли по строкам товара, дня и канала/);
 });

});

function section(overrides:Record<string,unknown>={}){return {state:'observed',missing_reason:null,source:'manual',updated_at:'2026-10-05T06:00:00Z',source_freshness:{state:'manual_declaration',declared_as_of:'2026-10-05T05:00:00Z'},counts:{},items:[],items_total:0,items_limit:8,truncated:false,basis:{coverage_start:'2026-09-21',coverage_end_exclusive:'2026-10-05',first_local_day:'2026-10-04',last_local_day_exclusive:'2026-10-05'},...overrides};}
