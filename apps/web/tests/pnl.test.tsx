import {render,screen,fireEvent,within} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Pnl} from '../features/finance/Pnl';
import type {PnlReport} from '../features/finance/pnl';
import {api} from '../lib/api';
import {workspaceHref} from '../lib/workspaceHref';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('month=2026-09'),usePathname:()=>'/finance/pnl/manual',useRouter:()=>({push:vi.fn()})}));
const data=():PnlReport=>({month:'2026-09',since:'2026-09-01',until:'2026-09-30',as_of:'2026-10-24',version:0,status:'draft',settings:{recognition_basis:'accrual',tax_regime:'',vat_status:'unknown',tax_rate:null,vat_rate:null,tax_effective_from:null,business_expenses_confirmed:false,delivery_treatment:'unconfirmed',self_buyouts:'unconfirmed',accounting_note:''},source_hash:'a'.repeat(64),
 rows:[{code:'sales',label:'Выручка от продаж',group:'revenue',sign:1,auto:{amount:'1000.12',complete:true,source:'Финансовый отчёт',href:'/sales/report'},manual:{mode:'auto',amount:null,source_note:'',verified:false},amount:'1000.12',complete:true},
 {code:'cogs',label:'Себестоимость проданного товара',group:'goods',sign:-1,auto:{amount:null,complete:false,source:'Стоимость не подтверждена',href:'/products/costs',issues:[{code:'cost',title:'Нет себестоимости у двух товаров',href:'/products/costs'}]},manual:{mode:'auto',amount:null,source_note:'',verified:false},amount:null,complete:false}],
 totals:['net_revenue','gross_profit','contribution','net_profit'].map(key=>({key,label:key,amount:null,draft_amount:'1000.12',complete:false,formula:'Выручка минус расходы',row_codes:['sales','cogs'],known_count:1})),quality:[],bank_tax_payments:null,payroll_access:false,cost_method:'Существующие версии',blockers:[{key:'costs',title:'Укажите себестоимость'}],can_close:false,can_write:true,history_count:0});
function mount(view:'report'|'auto'|'manual'|'readiness'='report',value=data()){
 vi.mocked(api).mockImplementation(async(url,method)=>url.endsWith('/history')?{items:[]}:method==='PUT'?{...value,version:1}:value);
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Pnl view={view}/></QueryClientProvider>);
}
describe('monthly P&L forms',()=>{
 it('keeps the selected month across P&L tabs and leaves other sections separate',()=>{
  const params=new URLSearchParams('month=2026-09&private=secret');
  expect(workspaceHref('/finance/pnl/manual','/finance/pnl',params)).toBe('/finance/pnl/manual?month=2026-09');
  expect(workspaceHref('/finance','/finance/pnl',params)).toBe('/finance');
 });
 it('shows missing profit as unknown and keeps available source kopecks',async()=>{
  mount('auto');expect(await screen.findByRole('heading',{name:'Автоматическая форма'})).toBeTruthy();
  expect(screen.getByText(/1.*000,12/)).toBeTruthy();expect(screen.getAllByText('Нет данных').length).toBeGreaterThan(0);
 });
 it('leaves tax rates manual and saves only explicit, documented overrides',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Ручные суммы по статьям'});
  expect((screen.getByLabelText('Налоговая ставка, % (если подтверждена)') as HTMLInputElement).value).toBe('');
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — способ заполнения'),{target:{value:'replace'}});
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц'),{target:{value:'245,67'}});
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — документ или основание'),{target:{value:'Документ поставщика'}});
  fireEvent.click(screen.getByLabelText('Сумма проверена по указанному источнику'));
  fireEvent.click(screen.getByRole('button',{name:'Сохранить ручные данные'}));
  await screen.findByText('Форма сохранена. Исходные отчёты и журнал не изменены.');
  const call=vi.mocked(api).mock.calls.find(call=>call[1]==='PUT')!;
  const body=call[2] as {lines:{code:string;amount:string;source_note:string;verified:boolean}[]};
  expect(body.lines.find(row=>row.code==='cogs')).toMatchObject({amount:'245.67',source_note:'Документ поставщика',verified:true});
 });
 it('does not allow closing a month with missing data',async()=>{
  mount('readiness');await screen.findByText('Укажите себестоимость');expect((screen.getByRole('button',{name:'Закрыть месяц'}) as HTMLButtonElement).disabled).toBe(true);
 });
 it('requires an explicit action to turn an unknown cost into a confirmed zero',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Ручные суммы по статьям'});
  expect(screen.queryByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Подтвердить ноль: Себестоимость проданного товара'}));
  expect((screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц') as HTMLInputElement).value).toBe('0.00');
  expect((screen.getByLabelText('Сумма проверена по указанному источнику') as HTMLInputElement).checked).toBe(true);
 });
 it('highlights a specific missing input and links directly to that monthly field',async()=>{
  mount();const gaps=await screen.findByRole('region',{name:'Недостающие данные P&L'});
  expect(within(gaps).getByText('Нет себестоимости у двух товаров')).toBeTruthy();
  expect(within(gaps).getByRole('link',{name:'Заполнить'}).getAttribute('href')).toBe('/finance/pnl/manual?month=2026-09#pnl-field-cogs');
 });
 it('opens numeric operands for a total and explains its missing contribution',async()=>{
  mount();fireEvent.click(await screen.findByRole('button',{name:'Выкладка: gross_profit'}));
  const dialog=await screen.findByRole('dialog',{name:'Выкладка: gross_profit'});
  expect(within(dialog).getByText('Выручка от продаж')).toBeTruthy();expect(within(dialog).getByText('Себестоимость проданного товара')).toBeTruthy();
  expect(within(dialog).getByText(/Недостающие строки не считаются нулями/)).toBeTruthy();
  expect(vi.mocked(api).mock.calls.filter(call=>!call[1]||call[1]==='GET')).toHaveLength(1);
 });
 it('explains a manual replacement with its document while preserving source gaps',async()=>{
  const value=data();const row=value.rows[1];row.manual={mode:'replace',amount:'245.67',source_note:'УПД 123 за сентябрь',verified:true};row.amount='245.67';row.complete=true;row.issues=[];
  mount('report',value);fireEvent.click(await screen.findByRole('button',{name:'Выкладка: Себестоимость проданного товара'}));
  const dialog=await screen.findByRole('dialog',{name:'Выкладка: Себестоимость проданного товара'});
  expect(within(dialog).getByText('УПД 123 за сентябрь')).toBeTruthy();expect(within(dialog).getByText(/Ручная сумма заменяет итог статьи/)).toBeTruthy();
  expect(within(dialog).getByText('Нет себестоимости у двух товаров')).toBeTruthy();
 });
 it('distinguishes a verified zero from an absent amount',async()=>{
  const value=data();value.rows[1]={...value.rows[1],amount:'0.00',complete:true,status:'confirmed_zero'};
  mount('report',value);expect((await screen.findAllByText('Ноль подтверждён')).length).toBeGreaterThan(0);
 });
 it('keeps evidence readable when the manual form is read only',async()=>{
  const value=data();value.can_write=false;mount('manual',value);
  const button=await screen.findByRole('button',{name:'Выкладка: Себестоимость проданного товара'});
  expect((button as HTMLButtonElement).disabled).toBe(false);fireEvent.click(button);
  expect(await screen.findByRole('dialog',{name:'Выкладка: Себестоимость проданного товара'})).toBeTruthy();
  expect((screen.getByRole('combobox',{name:'Себестоимость проданного товара — способ заполнения',hidden:true}) as HTMLSelectElement).disabled).toBe(true);
 });
});
