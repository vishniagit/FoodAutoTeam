import {render,screen,fireEvent,within} from '@testing-library/react';
import {describe,it,expect,vi,beforeEach} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {PnlReadiness,PnlReadinessSummary} from '../features/finance/PnlReadiness';
import {PnlSheetReadiness} from '../features/finance/PnlSheetReadiness';
import {PnlNormalizationRepair} from '../features/finance/PnlNormalizationRepair';
import type {PnlReport} from '../features/finance/pnl';
import {pnlFixture} from './pnl-fixtures';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
function data():PnlReport{
 const value=pnlFixture();value.version=0;value.id=null;
 value.readiness={version:1,conclusion:'Предварительный расчёт: заполнение месяца не завершено.',period:{state:'ended',as_of:'2026-11-09',expected_through:'2026-10-31'},
  sources:{state:'complete',label:'Период источников загружен',description:'Полнота загрузок площадок проверяется отдельно.',items:[{key:'ym',label:'Яндекс Маркет',provider:'ym',state:'complete',sales_kind:'sales',sales_through:'2026-10-31',finance_through:'2026-10-31',expected_through:'2026-10-31',finance_due_through:'2026-10-31',href:'/tools/marketplace-sources'}]},
  review:{state:'unsaved',label:'Форма ещё не сохранена',description:'Расчёт полон по 2 из 3 статей. Ручной ввод проверен: 0 из 0. Автозаполнение не означает ручного подтверждения.',saved:false,calculated_rows:2,total_rows:3,manual_rows:0,verified_manual_rows:0},
  reconciliation:{state:'pending_external',label:'Внешняя сверка ожидается',description:'Контроль сумм внутри портала не заменяет внешнюю сверку.',internal:{state:'passed',label:'Внутренние суммы сходятся'},external:{state:'not_provided',label:'Итоговый внешний документ не предоставлен'}},
  closure:{state:'blocked',label:'Не готов к закрытию',description:'Закрытие не означает внешней сверки.',can_close:false,blockers_count:1},
  bank:{last_imported_at:'2026-11-08T12:00:00Z',statement_last_operation_on:'2026-10-22',ledger_last_operation_on:'2026-10-22',verified_through:null},
  actions:[{key:'taxes',title:'Нужен расчёт начисленных налогов от бухгалтера',href:'/finance/pnl/manual?month=2026-10#pnl-field-taxes'}]};
 return value;
}
beforeEach(()=>{vi.mocked(api).mockReset()});
describe('financial evidence status',()=>{
 it('separates loaded calculations, unsaved human decisions, pending external reconciliation and close readiness',()=>{
  render(<PnlReadinessSummary data={data()}/>);
  const region=screen.getByRole('region',{name:'Достоверность отчёта'});
  for(const name of ['Загрузки','Проверка заполнения','Сверка','Закрытие'])expect(within(region).getByRole('heading',{name})).toBeTruthy();
  expect(within(region).getByText('Форма ещё не сохранена')).toBeTruthy();
  expect(within(region).getByText('Внешняя сверка ожидается')).toBeTruthy();
  expect(within(region).getByText(/Ручной ввод проверен: 0 из 0/)).toBeTruthy();
  expect(within(region).queryByText('Статьи подтверждены:')).toBeNull();
  expect(screen.getByRole('link',{name:'Нужен расчёт начисленных налогов от бухгалтера'}).getAttribute('href')).toContain('#pnl-field-taxes');
 });
 it('shows import time and the older statement business date separately without certifying full coverage',()=>{
  render(<PnlReadinessSummary data={data()} dirty/>);
  const text=screen.getByText(/Выписка: файл загружен/).textContent;
  expect(text).toContain('8 ноября');expect(text).toContain('22 октября');expect(text).toContain('Полнота банковского периода: не подтверждена');
  expect(screen.getByText(/изменения формы ещё не сохранены/)).toBeTruthy();
 });
 it('queues validation without saving amounts or confirming the month',async()=>{
  const value=data();vi.mocked(api).mockImplementation(async(url,method)=>method==='POST'?{id:'run-1',state:'queued',fingerprint:'proof',created_at:'2026-11-09T12:00:00Z'}:{items:[]});
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><PnlReadiness data={value} saved={vi.fn()}/></QueryClientProvider>);
  fireEvent.click(screen.getByRole('button',{name:'Проверить данные'}));
  await screen.findByRole('status');
  expect(vi.mocked(api).mock.calls.find(call=>call[1]==='POST')).toEqual(['/pnl/2026-10/validate','POST',{}]);
  expect(vi.mocked(api).mock.calls.some(call=>call[1]==='PUT')).toBe(false);
  expect((screen.getByRole('button',{name:'Закрыть месяц'}) as HTMLButtonElement).disabled).toBe(true);
 });
 it('keeps validation read only for a financial viewer',async()=>{
  const value=data();value.can_write=false;value.can_transition=false;
  vi.mocked(api).mockResolvedValue({items:[{id:'run-1',state:'needs_review',fingerprint:'proof',created_at:'2026-11-09T12:00:00Z',checks:{axes:{review:{label:'Форма ещё не сохранена'},reconciliation:{label:'Внешняя сверка ожидается'}}},stale:true}]});
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><PnlReadiness data={value} saved={vi.fn()}/></QueryClientProvider>);
  expect(await screen.findByText('Основание изменилось')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Проверить данные'})).toBeNull();
  expect(screen.getByText(/Форма ещё не сохранена · Внешняя сверка ожидается/)).toBeTruthy();
 });
 it('previews the repair before a separate explicit apply and sends the observed hash',async()=>{
  const value=data();value.readiness!.sources.normalization={revision:'v2',checked_rows:2,stale_rows:1,delta:'25.00',errors:[]};
  vi.mocked(api).mockImplementation(async(url)=>url.endsWith('/preview')?{preview_hash:'observed-source-hash',summary:{checked_rows:2,stale_rows:1,legacy_rows:2,delta:'25.00',months:{'2026-10':'25.00'},errors:[]},changes:[]}:{id:'repair-1',replayed:false});
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><PnlNormalizationRepair data={value}/></QueryClientProvider>);
  fireEvent.click(screen.getByRole('button',{name:'Предпросмотр пересчёта исходников'}));
  const dialog=await screen.findByRole('dialog',{name:'Пересчёт исходников Яндекс Маркета'});
  const apply=await within(dialog).findByRole('button',{name:'Применить проверенный пересчёт'});
  expect(vi.mocked(api).mock.calls.map(call=>call[0])).toEqual(['/pnl/source-normalization/preview']);
  expect(within(dialog).getByText(/Закрытые срезы остаются зафиксированными/)).toBeTruthy();
  fireEvent.click(apply);
  await screen.findByText(/Пересчёт применён/);
  expect(vi.mocked(api).mock.calls[1]).toEqual(['/pnl/source-normalization/apply','POST',{since:'2026-10-01',until:'2026-10-31',preview_hash:'observed-source-hash'}]);
 });
 it('does not allow a repair with unreadable evidence even when its known delta is zero',async()=>{
  const value=data();value.readiness!.sources.normalization={revision:'v2',checked_rows:1,stale_rows:0,delta:'0.00',errors:[{code:'replay_failed'}]};
  vi.mocked(api).mockResolvedValue({preview_hash:'hash',summary:{checked_rows:1,stale_rows:0,legacy_rows:1,delta:'0.00',months:{},errors:[{code:'replay_failed'}]},changes:[]});
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><PnlNormalizationRepair data={value}/></QueryClientProvider>);
  fireEvent.click(screen.getByRole('button',{name:'Предпросмотр пересчёта исходников'}));
  const dialog=await screen.findByRole('dialog',{name:'Пересчёт исходников Яндекс Маркета'});
  const apply=await within(dialog).findByRole('button',{name:'Применить проверенный пересчёт'});
  expect((apply as HTMLButtonElement).disabled).toBe(true);
  expect(within(dialog).getByRole('alert').textContent).toContain('Применение недоступно');
  fireEvent.click(apply);expect(vi.mocked(api).mock.calls).toHaveLength(1);
 });
});

it('keeps the spreadsheet quality controls visible and explains server checks for unsaved months',()=>{
 const report=data(),prior={...data(),month:'2026-09'};
 render(<PnlSheetReadiness reports={[prior,report]} dirtyMonths={new Set([report.month])}/>);
 expect(screen.getByRole('region',{name:'Контроль финансовых данных'})).toBeTruthy();
 expect(screen.getByText('Неполные итоги: 2 из 2 месяцев')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Источники, заполнение и сверка'}));
 const dialog=screen.getByRole('dialog',{name:'Достоверность данных P&L'});
 for(const name of ['Загрузки','Проверка заполнения','Сверка','Закрытие'])expect(within(dialog).getByRole('heading',{name})).toBeTruthy();
 expect(within(dialog).getByText('Статусы относятся к данным сервера; изменения формы ещё не сохранены.')).toBeTruthy();
 fireEvent.change(within(dialog).getByLabelText('Месяц проверки P&L'),{target:{value:'2026-09'}});
 expect(within(dialog).queryByText('Статусы относятся к данным сервера; изменения формы ещё не сохранены.')).toBeNull();
 expect(within(dialog).getByRole('link',{name:'Открыть проверку и закрытие месяца'}).getAttribute('href')).toBe('/finance/pnl/readiness?month=2026-09');
});
