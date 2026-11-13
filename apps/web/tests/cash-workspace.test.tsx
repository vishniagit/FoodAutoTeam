import {CashAdvertisingPolicy} from '../features/finance/CashAdvertisingPolicy';
import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {CashWorkspace,type CashMode} from '../features/finance/CashWorkspace';
import {cashRoot,cashSum,type CashOperation} from '../features/finance/cash';
import * as cash from '../features/finance/cash';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({id:'local:synthetic',tenant_id:'synthetic-tenant',roles:['admin'],permissions:['finance.read','finance.write'],demo:false}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../ui/PeriodPicker',()=>({usePeriod:()=>'&since=2026-10-01&until=2026-10-31'}));
const charts=vi.hoisted(()=>({render:vi.fn(()=>null)}));
vi.mock('../features/finance/FinancialChart',()=>({FinancialChart:charts.render}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(window.location.search)}));
const dictionary={accounts:[{code:'synthetic-bank',name:'Тестовый счёт',version:1}],categories:[{code:'services',name:'Услуги',kind:'opex'},{code:'rent',name:'Аренда',kind:'opex'},{code:'tax',name:'Налоги',kind:'tax'},{code:'income',name:'Поступления',kind:'marketplace_income'}],payroll_access:false};
const row:CashOperation={id:'operation',version:3,paid_on:'2026-10-10',period:'2026-10-01',amount:'123.45',account:'synthetic-bank',direction:'out',kind:'opex',category_code:'services',category:'Услуги',counterparty:'Синтетический контрагент',note:'Синтетическая операция',vat:null,planned:false,review:false,links:{},source:{}};
const imported={id:'import',version:2,applied:false,name:'Синтетическая выписка',operations:2,needs_classification:1,invalid_rows:1,balance_differences:0,accounts:[{code:'synthetic-bank',name:'Тестовый счёт'}],issues:[],balances:[],reports:[],payroll_access:false};
function base(path:string){
 if(path===cashRoot+'/dictionary')return dictionary;
 if(path.startsWith(cashRoot+'?'))return {items:[row],count:1,offset:0,has_more:false,protected_review_count:2};
 if(path===cashRoot+'/imports')return {items:[]};
 if(path===cashRoot+'/linked-sources')return {items:[]};
 if(path==='/calculation-center/imports')return {items:[{id:'source',name:'Тестовый документ'}]};
 if(path===cashRoot+'/policy')return {version:0,ads_source:'unresolved',can_edit:false};
 if(path===cashRoot+'/payouts')return {proposals:[],unmatched_receipts:[],unmatched_periods:[]};
 if(path.startsWith(cashRoot+'/analytics'))return {since:'2026-10-01',until:'2026-10-31',matrix:[],review_count:0,cashflow:[{code:'synthetic-bank',name:'Тестовый счёт',opening:null,closing:null,opening_verified:false,calculated_closing:null,movement_coverage_complete:false,unresolved_rows:2,planned_30:'0.00',planned_60:'123.45',months:[],forecast:null}]};
 return {};
}
function mount(mode:CashMode='journal'){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><CashWorkspace mode={mode}/></QueryClientProvider>)}
beforeEach(()=>{charts.render.mockClear();localStorage.clear();session.permissions=['finance.read','finance.write'];vi.mocked(api).mockReset().mockImplementation(async(path)=>base(path))});

it('keeps exact cents in matrix totals beyond Number precision',()=>{expect(cashSum(['1234567890123456.78','0.02','-10.01'])).toBe('1234567890123446.79')});
it('scopes private queries to the current identity and marks banking content for screenshot redaction',async()=>{
 const view=mount();await screen.findByText('Синтетический контрагент');expect(view.container.querySelector('[data-sensitive="bank-ledger"]')).toBeTruthy();
 expect(screen.getByText(/Владелец должен проверить ещё 2/)).toBeTruthy();
 expect(screen.queryByRole('option',{name:'Зарплата'})).toBeNull();
 fireEvent.change(screen.getByLabelText('Счёт операций'),{target:{value:'synthetic-bank'}});
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('account=synthetic-bank')&&path.includes('since=2026-10-01'))).toBe(true));
});
it('saves a quick expense with payment and accrual dates and retries the same immutable UUID payload',async()=>{
 let writes=0;vi.mocked(api).mockImplementation(async(path,method)=>{if(path===cashRoot&&method==='POST'){if(++writes===1)throw Error('Связь прервалась');return row}return base(path)});
 mount();fireEvent.click(await screen.findByRole('button',{name:'Добавить операцию'}));
 fireEvent.change(screen.getByLabelText('Сумма, ₽'),{target:{value:'123,45'}});fireEvent.change(screen.getByLabelText('Дата платежа'),{target:{value:'2026-10-15'}});fireEvent.change(screen.getByLabelText('Месяц начисления'),{target:{value:'2026-09'}});
 fireEvent.submit(screen.getByRole('button',{name:'Сохранить операцию'}).closest('form')!);
 await screen.findByRole('button',{name:'Повторить сохранение'});fireEvent.click(screen.getByRole('button',{name:'Повторить сохранение'}));
 await screen.findByText('Данные сохранены.');const calls=vi.mocked(api).mock.calls.filter(([path,method])=>path===cashRoot&&method==='POST');expect(calls).toHaveLength(2);expect(calls[0][2]).toEqual(calls[1][2]);expect(calls[0][2]).toMatchObject({amount:'123.45',paid_on:'2026-10-15',period:'2026-09-01',account:'synthetic-bank',kind:'opex'});
});
it('does not automatically apply a statement preview',async()=>{
 vi.mocked(api).mockImplementation(async(path)=>path===cashRoot+'/imports/source'?imported:path===cashRoot+'/imports/import/apply'?{created:2,invalid:1,unchanged:false}:base(path));
 mount('imports');await screen.findByRole('option',{name:'Тестовый документ'});fireEvent.change(screen.getByLabelText('Документ выписки'),{target:{value:'source'}});fireEvent.click(screen.getByRole('button',{name:'Проверить документ'}));
 await screen.findByRole('button',{name:'Применить проверенные операции'});expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/apply'))).toBe(false);
 fireEvent.click(screen.getByRole('button',{name:'Применить проверенные операции'}));await screen.findByText(/Добавлено операций: 2/);expect(api).toHaveBeenCalledWith(cashRoot+'/imports/import/apply','POST',{version:2});
});
it('inserts only valid Excel rows after explicit preview and uses stable row identities',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path===cashRoot+'/paste/preview'?{items:[{line:1,operation:{paid_on:'2026-10-10',period:'2026-10-01',amount:'123.45',category_code:'services',kind:'opex',counterparty:'Synthetic',note:''},errors:[]},{line:2,operation:null,errors:['Не распознана дата']}]}:path===cashRoot&&method==='POST'?row:base(path));
 mount();fireEvent.click(await screen.findByRole('button',{name:'Вставить из Excel'}));fireEvent.change(screen.getByLabelText('Строки из Excel'),{target:{value:'10.10.2026\t123,45\tуслуги\tSynthetic\nunknown\t10\tуслуги'}});fireEvent.click(screen.getByRole('button',{name:'Проверить вставленные строки'}));
 fireEvent.click(await screen.findByRole('button',{name:'Сохранить проверенные строки · 1'}));await screen.findByText('Данные сохранены.');const writes=vi.mocked(api).mock.calls.filter(([path,method])=>path===cashRoot&&method==='POST');expect(writes).toHaveLength(1);expect(writes[0][2]).toMatchObject({amount:'123.45',account:'synthetic-bank',direction:'out'});
});
it('creates a recurring plan with a stable identity and leaves it planned',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path===cashRoot+'/recurring'&&method==='POST'?{id:'recurring',created:1}:base(path));
 mount();fireEvent.click(await screen.findByRole('button',{name:'Повторяющийся платёж'}));fireEvent.change(screen.getByLabelText('Сумма регулярного платежа, ₽'),{target:{value:'100,01'}});fireEvent.click(screen.getByRole('button',{name:'Создать плановые платежи'}));await screen.findByText('Данные сохранены.');const body=vi.mocked(api).mock.calls.find(([path,method])=>path===cashRoot+'/recurring'&&method==='POST')?.[2];expect(body).toMatchObject({amount:'100.01',category_code:'rent',kind:'opex'});expect(body).toHaveProperty('id');
});
it('keeps unconfirmed cash balances unknown and explains missing coverage',async()=>{
 mount('cashflow');await screen.findByText('Входящий остаток не подтверждён. Суммы платежей видны, итоговый баланс пока неизвестен.');
 expect(screen.getAllByText('Не подтверждён')).toHaveLength(2);expect(screen.getByText(/Не завершена проверка 2 строк/)).toBeTruthy();
});
it('hides creation tools from a reader',async()=>{
 session.permissions=['finance.read'];mount();await screen.findByText('Синтетический контрагент');expect(screen.queryByRole('button',{name:'Добавить операцию'})).toBeNull();
 expect(screen.queryByLabelText(/Действия с операцией/)).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Синтетический контрагент'}));expect(screen.getByText('Синтетическая операция')).toBeTruthy();expect(screen.queryByRole('menuitem',{name:'Изменить'})).toBeNull();
});
it('retains the original version after an editing conflict',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PATCH')throw Object.assign(Error('Данные изменились'),{status:409});return base(path)});
 mount();await screen.findByText('Синтетический контрагент');fireEvent.click(screen.getByLabelText('Действия с операцией: Синтетический контрагент'));fireEvent.click(screen.getByRole('menuitem',{name:'Изменить'}));
 fireEvent.change(screen.getByLabelText('Сумма, ₽'),{target:{value:'200,01'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить операцию'}));await screen.findByText('Данные изменились');
 expect(screen.getByLabelText('Сумма, ₽')).toHaveProperty('value','200,01');expect(screen.getByRole('button',{name:'Сохранить операцию'})).toHaveProperty('disabled',true);
 const body=vi.mocked(api).mock.calls.find(([,method])=>method==='PATCH')?.[2];expect(body).toMatchObject({version:3,amount:'200.01'});
});
it('requires an explicit corrected date and month for a skipped statement row',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path===cashRoot+'/dictionary'?{...dictionary,payroll_access:true}:path===cashRoot+'/imports'?{items:[{...imported,applied:true,payroll_access:true}]}:path===cashRoot+'/imports/import/review'?{id:'import',version:2,items:[{source_key:'synthetic-key',paid_on:null,period:null,amount:'50.00',account:'synthetic-bank',kind:'opex',category_code:'services',counterparty:'Synthetic review',issues:[{code:'invalid_date'}],source:{sheet:'csv',line:3}}]}:path===cashRoot+'/imports/import/review/synthetic-key'&&method==='POST'?row:base(path));
 mount('imports');fireEvent.click(await screen.findByRole('button',{name:'Проверить результат'}));fireEvent.click(screen.getByRole('button',{name:'Проверить пропущенные строки'}));await screen.findByText('Synthetic review');fireEvent.click(screen.getByText('Подробнее'));fireEvent.click(screen.getByRole('button',{name:'Исправить строку'}));
 expect(screen.getByLabelText('Дата платежа')).toHaveProperty('value','');expect(screen.getByLabelText('Месяц начисления')).toHaveProperty('value','');
 fireEvent.change(screen.getByLabelText('Дата платежа'),{target:{value:'2026-10-16'}});fireEvent.change(screen.getByLabelText('Месяц начисления'),{target:{value:'2026-10'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить операцию'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path,method])=>path.endsWith('/review/synthetic-key')&&method==='POST')).toBe(true));
 expect(vi.mocked(api).mock.calls.find(([path,method])=>path.endsWith('/review/synthetic-key')&&method==='POST')?.[2]).toMatchObject({paid_on:'2026-10-16',period:'2026-10-01',import_version:2});
});
it('confirms a payout proposal only on request and carries both source versions',async()=>{
 vi.mocked(api).mockImplementation(async(path)=>path===cashRoot+'/payouts'?{proposals:[{receipt:{id:'receipt',version:4,day:'2026-10-10',amount:'100.01',account:'synthetic-bank',channel:'WB'},expected:{id:'expected',version:7,day:'2026-10-09',amount:'100.01',channel:'WB'}}],unmatched_receipts:[],unmatched_periods:[]}:base(path));
 mount('payouts');const button=await screen.findByRole('button',{name:'Подтвердить сопоставление'});expect(vi.mocked(api).mock.calls.some(([,method])=>method==='POST')).toBe(false);fireEvent.click(button);
 await screen.findByText('Поступление связано с выплатой площадки.');expect(vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/payouts/confirm'))?.[2]).toMatchObject({operation_id:'receipt',operation_version:4,expected_id:'expected',expected_version:7});
});
it('retries a receipt upload without creating the saved expense again',async()=>{
 const upload=vi.spyOn(cash,'uploadCashReceipt').mockRejectedValueOnce(Error('Не удалось передать чек')).mockResolvedValueOnce(undefined);
 vi.mocked(api).mockImplementation(async(path,method)=>path===cashRoot&&method==='POST'?row:base(path));
 mount();fireEvent.click(await screen.findByRole('button',{name:'Добавить операцию'}));fireEvent.change(screen.getByLabelText('Сумма, ₽'),{target:{value:'123,45'}});
 fireEvent.change(screen.getByLabelText('Фото или PDF чека'),{target:{files:[new File(['%PDF-synthetic'],'receipt.pdf',{type:'application/pdf'})]}});await screen.findByText('Чек подготовлен: receipt.pdf');
 fireEvent.click(screen.getByRole('button',{name:'Сохранить операцию'}));await screen.findByText('Операция уже сохранена. Не удалось завершить добавление чека.');fireEvent.click(screen.getByRole('button',{name:'Повторить добавление чека'}));await screen.findByText('Данные сохранены.');
 expect(vi.mocked(api).mock.calls.filter(([path,method])=>path===cashRoot&&method==='POST')).toHaveLength(1);expect(upload).toHaveBeenCalledTimes(2);
});
it('leaves the advertising policy unresolved until the owner explicitly confirms a source',async()=>{
 let policy={version:0,ads_source:'unresolved',can_edit:true};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(path===cashRoot+'/policy'){if(method==='PUT')policy={version:1,ads_source:'bank',can_edit:true};return policy}return base(path)});
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CashAdvertisingPolicy scope="synthetic" open/></QueryClientProvider>);const select=await screen.findByLabelText('Источник рекламных расходов');expect(select).toHaveProperty('value','unresolved');fireEvent.change(select,{target:{value:'bank'}});expect(vi.mocked(api).mock.calls.some(([,method])=>method==='PUT')).toBe(false);fireEvent.click(screen.getByRole('button',{name:'Подтвердить источник рекламы'}));await waitFor(()=>expect(api).toHaveBeenCalledWith(cashRoot+'/policy','PUT',{version:0,ads_source:'bank'}));
});
it('lets the personally permitted owner confirm an opening balance with its original version and basis',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path===cashRoot+'/dictionary'?{...dictionary,payroll_access:true}:path===cashRoot+'/accounts/synthetic-bank'&&method!=='PATCH'?{code:'synthetic-bank',name:'Тестовый счёт',version:5,opening_on:'2026-10-01',opening_balance:'0.00',opening_verified:false}:base(path));
 mount('cashflow');fireEvent.click(await screen.findByRole('button',{name:'Указать входящий остаток'}));await screen.findByLabelText('Входящий остаток, ₽');fireEvent.change(screen.getByLabelText('Входящий остаток, ₽'),{target:{value:'4242,07'}});fireEvent.change(screen.getByLabelText('Основание подтверждения остатка'),{target:{value:'Синтетическая сверка начального остатка'}});fireEvent.click(screen.getByRole('button',{name:'Подтвердить входящий остаток'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith(cashRoot+'/accounts/synthetic-bank','PATCH',{version:5,opening_on:'2026-10-01',opening_balance:'4242.07',note:'Синтетическая сверка начального остатка'}));
});
it('shows the category matrix with row headers, a zero for a missing month and exact totals in the footer',async()=>{
 const matrix=[{period:'2026-09-01',actual:'300.00',plan:'350.00',categories:[{category:'Аренда',actual:'100.00',plan:'150.00',difference:'-50.00'},{category:'Услуги',actual:'200.00',plan:'200.00',difference:'0.00'}]},{period:'2026-10-01',actual:'40.10',plan:'40.00',categories:[{category:'Аренда',actual:'40.10',plan:'40.00',difference:'0.10'}]}];
 vi.mocked(api).mockImplementation(async path=>{const result=base(path);return path.startsWith(cashRoot+'/analytics')?{...result,matrix}:result});
 mount('matrix');const table=within(await screen.findByRole('region',{name:'Матрица статей'}));
 expect(table.getAllByRole('rowheader').map(th=>th.textContent)).toEqual(['Аренда','Услуги']);
 const services=table.getByRole('rowheader',{name:'Услуги'}).closest('tr')!;expect(within(services).getAllByRole('cell').map(td=>td.textContent)).toEqual([cash.cashMoney('200.00')+cash.cashMoney('200.00')+' / '+cash.cashMoney('0.00'),cash.cashMoney('0.00')+cash.cashMoney('0.00')+' / '+cash.cashMoney('0.00'),cash.cashMoney('200.00')+cash.cashMoney('200.00')]);
 const footer=document.querySelector('tfoot tr')!;expect(footer.textContent).toContain('Всего');expect(Array.from(footer.querySelectorAll('td')).slice(1).map(td=>td.textContent)).toEqual([cash.cashMoney('300.00')+cash.cashMoney('350.00'),cash.cashMoney('40.10')+cash.cashMoney('40.00'),cash.cashMoney('340.10')+cash.cashMoney('390.00')]);
});
it('shows known monthly movements while withholding a chart for an unknown opening balance',async()=>{
 vi.mocked(api).mockImplementation(async path=>{const result=base(path);if(path.startsWith(cashRoot+'/analytics'))return {...result,cashflow:[{code:'synthetic-bank',name:'Тестовый счёт',opening:null,closing:null,opening_verified:false,planned_30:'0.00',planned_60:'0.00',months:[{period:'2026-10-01',opening:null,income:'123.45',payments:'23.45',closing:null}],forecast:null}]};return result});
 mount('cashflow');fireEvent.click(await screen.findByText('Поступления и платежи по месяцам'));expect(screen.getByText(/Пришло 123,45/)).toBeTruthy();expect(screen.getByText(/Ушло 23,45/)).toBeTruthy();expect(charts.render).not.toHaveBeenCalled();
});

it('opens a concrete bank operation from a P&L source link and removes only that link on close',async()=>{
 const identity='91000000-0000-4000-8000-000000000001';
 window.history.replaceState({},'', '/finance/expenses?tab=journal&from=2026-10-01&operation='+identity);
 vi.mocked(api).mockImplementation(async(path)=>path===cashRoot+'/operations/'+identity?{...row,id:identity}:base(path));
 try{
  mount();const dialog=await screen.findByRole('dialog',{name:'Банковская операция'});
  await within(dialog).findByRole('heading',{name:'Синтетический контрагент'});
  expect(within(dialog).getByText('2026-10')).toBeTruthy();
  expect(vi.mocked(api).mock.calls.some(([path])=>path===cashRoot+'/operations/'+identity)).toBe(true);
  fireEvent.click(within(dialog).getByRole('button',{name:'Закрыть'}));
  await waitFor(()=>expect(screen.queryByRole('dialog',{name:'Банковская операция'})).toBeNull());
  expect(window.location.search).toBe('?tab=journal&from=2026-10-01');
 }finally{window.history.replaceState({},'', '/');}
});
