import {render,screen,fireEvent,within} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Pnl} from '../features/finance/Pnl';
import type {PnlReport} from '../features/finance/pnl';
import {api} from '../lib/api';
import {workspaceHref} from '../lib/workspaceHref';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('month=2026-09&layout=classic'),usePathname:()=>'/finance/pnl/manual',useRouter:()=>({push:vi.fn()})}));
const data=():PnlReport=>({month:'2026-09',since:'2026-09-01',until:'2026-09-30',as_of:'2026-10-24',version:0,status:'draft',settings:{recognition_basis:'accrual',tax_regime:'',vat_status:'unknown',tax_rate:null,vat_rate:null,tax_effective_from:null,business_expenses_confirmed:false,delivery_treatment:'unconfirmed',self_buyouts:'unconfirmed',accounting_note:''},source_hash:'a'.repeat(64),
 rows:[{code:'sales',label:'Выручка от продаж',group:'revenue',sign:1,auto:{amount:'1000.12',complete:true,source:'Финансовый отчёт',href:'/sales/report'},manual:{mode:'auto',amount:null,source_note:'',verified:false},amount:'1000.12',complete:true},
 {code:'cogs',label:'Себестоимость проданного товара',group:'goods',sign:-1,auto:{amount:null,complete:false,source:'Стоимость не подтверждена',href:'/products/costs',issues:[{code:'cost',title:'Нет себестоимости у двух товаров',href:'/products/costs'}]},manual:{mode:'auto',amount:null,source_note:'',verified:false},amount:null,complete:false}],
 totals:['net_revenue','gross_profit','contribution','net_profit'].map(key=>({key,label:key,amount:null,draft_amount:'1000.12',complete:false,formula:'Выручка минус расходы',row_codes:['sales','cogs'],known_count:1})),quality:[],bank_tax_payments:null,payroll_access:false,cost_method:'Существующие версии',blockers:[{key:'costs',title:'Укажите себестоимость'}],can_close:false,can_write:true,can_transition:true,history_count:0});
function mount(view:'report'|'auto'|'manual'|'readiness'='report',value=data()){
 vi.mocked(api).mockImplementation(async(url,method)=>url.endsWith('/history')?{items:[]}:method==='PUT'?{...value,version:1}:value);
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Pnl view={view}/></QueryClientProvider>);
}
describe('monthly P&L workbench',()=>{
 it('keeps the selected month across P&L tabs and leaves other sections separate',()=>{
  const params=new URLSearchParams('month=2026-09&private=secret');
  expect(workspaceHref('/finance/pnl/manual','/finance/pnl',params)).toBe('/finance/pnl/manual?month=2026-09');
  expect(workspaceHref('/finance','/finance/pnl',params)).toBe('/finance');
 });
 it('marks incomplete totals as preliminary instead of hiding the known arithmetic',async()=>{
  mount('report');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  expect(screen.getAllByText('Предварительно · без сумм: 1').length).toBeGreaterThan(0);
  expect(screen.getAllByText(/≈.*1.*000,12/).length).toBe(4);
 });
 it('shows compact source amounts with kopecks and distinguishes manual inputs',async()=>{
  mount('auto');await screen.findByRole('heading',{name:'Источники сумм'});
  expect(screen.getByText(/1.*000,12/)).toBeTruthy();expect(screen.getByText('Нет данных')).toBeTruthy();
 });
 it('saves documented inline amounts as exact decimal strings and keeps tax rates blank',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  expect((screen.getByLabelText('Налоговая ставка, % (если подтверждена)') as HTMLInputElement).value).toBe('');
  fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость проданного товара'}));fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — способ заполнения'),{target:{value:'replace'}});
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц'),{target:{value:'245,67'}});
  fireEvent.change(screen.getByRole('textbox',{name:'Себестоимость проданного товара — документ или основание'}),{target:{value:'Документ поставщика'}});
  fireEvent.click(screen.getByLabelText('Сумма проверена по указанному источнику'));
  expect(vi.mocked(api).mock.calls.some(call=>call[1]==='PUT')).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Сохранить и пересчитать'}));
  await screen.findByText('Сохранено. Итоги пересчитаны.');
  const body=vi.mocked(api).mock.calls.find(call=>call[1]==='PUT')![2] as {lines:{code:string;amount:string;source_note:string;verified:boolean}[]};
  expect(body.lines.find(row=>row.code==='cogs')).toMatchObject({amount:'245.67',source_note:'Документ поставщика',verified:true});
 });
 it('does not allow closing a month with missing data and loads history only on demand',async()=>{
  mount('readiness');await screen.findByRole('heading',{name:'Готовность месяца'});
  expect((screen.getByRole('button',{name:'Закрыть месяц'}) as HTMLButtonElement).disabled).toBe(true);
  expect(vi.mocked(api).mock.calls.some(call=>call[0].endsWith('/history'))).toBe(false);
  fireEvent.click(screen.getByText(/История закрытия/));await screen.findByText('Зафиксированных срезов пока нет.');
 });
 it('requires an explicit action to set an unknown cost to a verified zero',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  expect((screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц') as HTMLInputElement).value).toBe('');
  fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость проданного товара'}));
  fireEvent.click(screen.getByRole('button',{name:'Подтвердить ноль: Себестоимость продаж'}));
  expect((screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц') as HTMLInputElement).value).toBe('0.00');
  expect((screen.getByLabelText('Сумма проверена по указанному источнику') as HTMLInputElement).checked).toBe(true);
 });
 it('keeps missing explanations behind one compact disclosure with exact monthly links',async()=>{
  mount();const gaps=await screen.findByRole('region',{name:'Недостающие данные P&L'});
  expect(within(gaps).getByText('Нет себестоимости у двух товаров')).toBeTruthy();
  expect(within(gaps).getByRole('link',{name:'Заполнить',hidden:true}).getAttribute('href')).toBe('/finance/pnl/manual?month=2026-09#pnl-field-cogs');
 });
 it('opens numeric operands without an additional calculation request',async()=>{
  mount();fireEvent.click((await screen.findAllByRole('button',{name:'Выкладка: gross_profit'}))[0]);
  const dialog=await screen.findByRole('dialog',{name:'Выкладка: gross_profit'});
  expect(within(dialog).getByText('Выручка от продаж')).toBeTruthy();expect(within(dialog).getByText('Себестоимость проданного товара')).toBeTruthy();
  expect(within(dialog).getByText(/Недостающие строки не считаются нулями/)).toBeTruthy();
  // The previous month is read once for the KPI comparison; the selected month is not recalculated.
  expect(vi.mocked(api).mock.calls.filter(call=>(!call[1]||call[1]==='GET')&&call[0]==='/pnl/2026-09')).toHaveLength(1);
 });
 it('keeps manual evidence and source gaps readable without duplicating issues',async()=>{
  const value=data(),row=value.rows[1];row.manual={mode:'replace',amount:'245.67',source_note:'УПД 123 за сентябрь',verified:true};row.amount='245.67';row.complete=true;row.issues=[];
  mount('report',value);fireEvent.click(await screen.findByRole('button',{name:'Выкладка: Себестоимость проданного товара'}));
  const dialog=await screen.findByRole('dialog',{name:'Выкладка: Себестоимость проданного товара'});
  expect(within(dialog).getByText('УПД 123 за сентябрь')).toBeTruthy();expect(within(dialog).getByText(/Ручная сумма заменяет итог статьи/)).toBeTruthy();
  expect(within(dialog).getAllByText('Нет себестоимости у двух товаров')).toHaveLength(1);
 });
 it('distinguishes verified zero and read only controls while evidence remains usable',async()=>{
  const value=data();value.can_write=false;value.rows[1]={...value.rows[1],amount:'0.00',complete:true,status:'confirmed_zero'};mount('manual',value);
  expect(await screen.findByText('Ноль по правилам')).toBeTruthy();const button=screen.getByRole('button',{name:'Выкладка: Себестоимость проданного товара'});
  fireEvent.click(button);expect(await screen.findByRole('dialog',{name:'Выкладка: Себестоимость проданного товара'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость проданного товара',hidden:true}));
  expect((screen.getByRole('combobox',{name:'Себестоимость проданного товара — способ заполнения',hidden:true}) as HTMLSelectElement).disabled).toBe(true);
 });
 it('validates and reveals a missing document rather than submitting partial invalid input',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость проданного товара'}));fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — способ заполнения'),{target:{value:'replace'}});
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц'),{target:{value:'10.01'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить и пересчитать'}));await screen.findByText(/не менее трёх символов/);
  expect(vi.mocked(api).mock.calls.some(call=>call[1]==='PUT')).toBe(false);
 });
 it('preserves a hidden draft through filters and recalculates draft totals immediately',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость проданного товара'}));fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — способ заполнения'),{target:{value:'replace'}});
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц'),{target:{value:'123.45'}});
  fireEvent.change(screen.getByRole('textbox',{name:'Поиск статьи P&L'}),{target:{value:'missing'}});
  expect(await screen.findByText('Статьи не найдены')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Сбросить фильтры'}));
  expect((screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц') as HTMLInputElement).value).toBe('123.45');
  expect(screen.getAllByText('Черновик · не сохранено').length).toBeGreaterThan(0);
  expect(screen.getAllByRole('button',{name:'Выкладка: gross_profit'})[0].textContent).toMatch(/876,67/);
 });
 it('starts an entirely empty month with one empty state and no write',async()=>{
  const value=data();value.rows=value.rows.map(row=>({...row,amount:null,complete:false,auto:{...row.auto,amount:null,complete:false}}));mount('report',value);
  await screen.findByText('Данных за месяц пока нет');expect(screen.queryByRole('region',{name:'Ключевые показатели'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Заполнить вручную'}));await screen.findByRole('heading',{name:'Отчёт за месяц'});expect(vi.mocked(api).mock.calls.filter(call=>call[0]!=='/pnl/2026-08')).toHaveLength(1);
 });
 it('retains inline drafts when a background source refresh fails',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость проданного товара'}));fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — способ заполнения'),{target:{value:'replace'}});
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц'),{target:{value:'321.09'}});
  vi.mocked(api).mockRejectedValueOnce(new Error('Источники временно недоступны'));
  fireEvent.click(screen.getByRole('button',{name:'Обновить данные'}));await screen.findByText('Источники временно недоступны');
  expect((screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц') as HTMLInputElement).value).toBe('321.09');
  expect(screen.getByText('Есть несохранённые изменения')).toBeTruthy();
 });

});
