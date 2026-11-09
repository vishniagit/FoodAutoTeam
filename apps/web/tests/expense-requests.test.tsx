import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {ExpenseRequests} from '../features/finance/ExpenseRequests';
import {expenseRoot,type ExpenseOptions,type ExpenseRequest} from '../features/finance/financeManagement';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const state=vi.hoisted(()=>({query:'',user:{id:'finance-user',tenant_id:'tenant-a',roles:['finance'],permissions:['finance.read','finance.write'],role_names:{finance:'Финансист'},demo:false}}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(state.query),usePathname:()=>'/finance/requests',useRouter:()=>({push:vi.fn()})}));
vi.mock('../features/workspace/SessionBoundary',()=>({useSession:()=>state.user}));
const options:ExpenseOptions={currency:'RUB',can_payroll:false,can_write:true,pnl_codes:[{code:'company_opex',label:'Команда, офис и сервисы'},{code:'advertising',label:'Реклама'}]};
const initial:ExpenseRequest={id:'expense-1',version:2,title:'Подписка на сервис',counterparty:'Поставщик услуг',amount:'12000.00',currency:'RUB',pnl_code:'company_opex',
 allocations:[{month:'2026-10',amount:'12000.00'}],payment_schedule:[{id:'advance',label:'Аванс',due_on:'2026-09-20',amount:'5000.00'},{id:'remainder',label:'Доплата',due_on:'2026-11-20',amount:'7000.00'}],
 source_note:'Договор услуг за октябрь',documents:['Счёт123'],is_payroll:false,correction_of:null,status:'draft',approval_id:null,approval_version:null,payment_request_id:'expense-1',paid:'0.00',remaining:'12000.00',net_amount:'12000.00',overpaid:'0.00',accruals:[],payments:[],created_at:'2026-09-10T12:00:00Z',updated_at:'2026-09-10T12:00:00Z',
 can:{edit:true,submit:true,confirm:false,cancel:true,pay:false,correct:false}};
let request:ExpenseRequest;
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><ExpenseRequests/></QueryClientProvider>)}
async function detail(){mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть заявку'}));const dialog=within(screen.getByRole('dialog',{name:'Заявка на расход'}));await dialog.findByRole('heading',{name:'Подписка на сервис'});return dialog}
beforeEach(()=>{
 state.query='';state.user.roles=['finance'];state.user.permissions=['finance.read','finance.write'];request=structuredClone(initial);vi.mocked(api).mockReset();
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===expenseRoot+'/options')return options;
  if(path.startsWith(expenseRoot+'?'))return {items:[request],offset:0,limit:25,has_more:false};
  if(path===expenseRoot+'/expense-1'&&(!method||method==='GET'))return request;
  if(path===expenseRoot+'/expense-1/history')return {items:[{id:'history-1',revision:2,action:'created',reason:'Внесён документ',created_at:initial.created_at,snapshot:request}]};
  if(path.startsWith(expenseRoot+'/payment-options'))return {items:[{id:'cash-1',version:3,paid_on:'2026-09-20',amount:'5000.00',available:'5000.00',counterparty:'Поставщик услуг',category:'Сервисы'}],has_more:false};
  if(path===expenseRoot&&method==='POST')return {...request,...body as object};
  throw new Error('Unexpected API: '+method+' '+path);
 });
});

it('shows recognition and cash separately with source links and no writes on opening',async()=>{
 const dialog=await detail();expect(dialog.getByText('Распределение по месяцам')).toBeTruthy();
 expect(dialog.getByRole('link',{name:'2026-10'}).getAttribute('href')).toBe('/finance/pnl?month=2026-10');
 expect(dialog.getByText(/Аванс ·/)).toBeTruthy();expect(dialog.getByText(/Доплата ·/)).toBeTruthy();
 expect(dialog.getByText('Фактические платежи ещё не связаны.')).toBeTruthy();
 expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});

it('creates an exact decimal draft with independent recognition and payment dates',async()=>{
 mount();fireEvent.click(await screen.findByRole('button',{name:'Новая заявка'}));
 const dialog=within(screen.getByRole('dialog',{name:'Новая заявка на расход'}));
 fireEvent.change(dialog.getByLabelText('Название расхода'),{target:{value:'Годовая подписка'}});
 fireEvent.change(dialog.getByLabelText('Контрагент'),{target:{value:'Сервис'}});
 fireEvent.change(dialog.getByLabelText('Сумма заявки, ₽'),{target:{value:'12 000,10'}});
 fireEvent.change(dialog.getByLabelText('Месяц начисления 1'),{target:{value:'2026-10'}});
 fireEvent.change(dialog.getByLabelText('Дата платежа 1'),{target:{value:'2026-09-20'}});
 fireEvent.change(dialog.getByLabelText('Документ или основание'),{target:{value:'Договор за октябрь'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить черновик'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([,method])=>method==='POST')).toBe(true));
 const call=vi.mocked(api).mock.calls.find(([path,method])=>path===expenseRoot&&method==='POST')!;
 expect(call[2]).toMatchObject({title:'Годовая подписка',counterparty:'Сервис',amount:'12000.10',currency:'RUB',pnl_code:'company_opex',allocations:[{month:'2026-10',amount:'12000.10'}],payment_schedule:[{amount:'12000.10',due_on:'2026-09-20'}],source_note:'Договор за октябрь',correction_of:null,is_payroll:false,request_key:expect.any(String)});
 expect((call[2] as {request_key:string}).request_key).toMatch(/^[0-9a-f-]{36}$/);
});

it('rejects inconsistent monthly splits before posting and preserves all entered values',async()=>{
 mount();fireEvent.click(await screen.findByRole('button',{name:'Новая заявка'}));const dialog=within(screen.getByRole('dialog',{name:'Новая заявка на расход'}));
 fireEvent.change(dialog.getByLabelText('Название расхода'),{target:{value:'Расход с распределением'}});fireEvent.change(dialog.getByLabelText('Контрагент'),{target:{value:'Сервис'}});fireEvent.change(dialog.getByLabelText('Сумма заявки, ₽'),{target:{value:'100'}});
 fireEvent.change(dialog.getByLabelText('Сумма за месяц 1, ₽'),{target:{value:'80'}});fireEvent.change(dialog.getByLabelText('Документ или основание'),{target:{value:'Документ на сто'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить черновик'}));await dialog.findByText('Сумма по месяцам должна совпадать с суммой заявки.');
 expect((dialog.getByLabelText('Сумма за месяц 1, ₽') as HTMLInputElement).value).toBe('80');expect(vi.mocked(api).mock.calls.some(([,method])=>method==='POST')).toBe(false);
});

it('keeps edited data after a version conflict and submits the observed version',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>{if(method==='PATCH')throw Object.assign(new Error('Исходная версия изменилась'),{status:409});return original(path,method,body)});
 const dialog=await detail();fireEvent.click(dialog.getByRole('button',{name:'Изменить заявку'}));const editor=within(screen.getByRole('dialog',{name:'Редактирование заявки'}));
 fireEvent.change(editor.getByLabelText('Название расхода'),{target:{value:'Мой новый черновик'}});fireEvent.click(editor.getByRole('button',{name:'Сохранить черновик'}));await editor.findByText('Исходная версия изменилась');
 expect((editor.getByLabelText('Название расхода') as HTMLInputElement).value).toBe('Мой новый черновик');
 expect(vi.mocked(api).mock.calls.find(([,method])=>method==='PATCH')?.[2]).toMatchObject({version:2,title:'Мой новый черновик'});
});

it('only a head can approve and sends the current approval version',async()=>{
 state.user.roles=['head'];request={...request,status:'submitted',approval_id:'approval-1',approval_version:4,can:{...request.can,submit:false}};
 const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>{if(path==='/approvals/approval-1/decision'){request={...request,status:'approved',can:{...request.can,confirm:true}};return {ok:true}}return original(path,method,body)});
 const dialog=await detail();fireEvent.click(dialog.getByRole('button',{name:'Согласовать расход'}));
 fireEvent.change(dialog.getByLabelText('Комментарий или причина'),{target:{value:'Бюджет согласован'}});fireEvent.click(dialog.getByRole('button',{name:'Согласовать расход'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path])=>path==='/approvals/approval-1/decision')?.[2]).toEqual({version:4,decision:'approve',comment:'Бюджет согласован',role:'head'}));
 expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/confirm'))).toBe(false);
});

it('finance confirms a documented fact separately and can link a partial historical payment',async()=>{
 request={...request,status:'approved',approval_id:'approval-1',approval_version:4,can:{...request.can,submit:false,confirm:true,pay:true}};
 const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>{if(path.endsWith('/payments')&&method==='POST')return {...request,paid:'2500.10',remaining:'9499.90'};return original(path,method,body)});
 const dialog=await detail();expect(dialog.getByRole('button',{name:'Подтвердить факт расхода'})).toBeTruthy();expect(dialog.queryByRole('button',{name:'Согласовать расход'})).toBeNull();
 fireEvent.click(dialog.getByRole('button',{name:'Связать оплату'}));await dialog.findByLabelText('Фактический платёж');
 fireEvent.change(dialog.getByLabelText('Фактический платёж'),{target:{value:'cash-1'}});fireEvent.change(dialog.getByLabelText('Сумма для этого расхода, ₽'),{target:{value:'2 500,10'}});
 fireEvent.change(dialog.getByLabelText('Этап графика оплаты'),{target:{value:'advance'}});fireEvent.change(dialog.getByLabelText('Основание связи'),{target:{value:'Часть аванса по договору'}});fireEvent.click(dialog.getByRole('button',{name:'Связать платёж'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path,method])=>path.endsWith('/payments')&&method==='POST')?.[2]).toMatchObject({version:2,cash_entry_id:'cash-1',cash_version:3,amount:'2500.10',stage_id:'advance',reason:'Часть аванса по договору',request_key:expect.any(String)}));
});

it('creates a signed corrective document without a second payment schedule',async()=>{
 request={...request,status:'confirmed',accruals:[{id:'accrual-1',month:'2026-10',amount:'12000.00',pnl_code:'company_opex'}],can:{...request.can,edit:false,submit:false,correct:true}};
 const dialog=await detail();fireEvent.click(dialog.getByRole('button',{name:'Создать корректировку'}));const editor=within(screen.getByRole('dialog',{name:'Корректировка расхода'}));
 fireEvent.change(editor.getByLabelText('Сумма корректировки, ₽'),{target:{value:'-2 000'}});fireEvent.change(editor.getByLabelText('Документ или основание'),{target:{value:'Сторно лишней услуги'}});
 expect(editor.queryByText('Когда планируется оплата')).toBeNull();fireEvent.click(editor.getByRole('button',{name:'Сохранить черновик'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path,method])=>path===expenseRoot&&method==='POST')?.[2]).toMatchObject({amount:'-2000.00',correction_of:'expense-1',payment_schedule:[],pnl_code:'company_opex',counterparty:'Поставщик услуг'}));
});

it('does not offer mutation controls to finance readers',async()=>{
 state.user.permissions=['finance.read'];mount();await screen.findByRole('button',{name:'Открыть заявку'});expect(screen.queryByRole('button',{name:'Новая заявка'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Открыть заявку'}));const dialog=within(screen.getByRole('dialog',{name:'Заявка на расход'}));await dialog.findByRole('heading',{name:'Подписка на сервис'});
 expect(dialog.queryByRole('button',{name:'Изменить заявку'})).toBeNull();expect(dialog.queryByRole('button',{name:'Отправить на согласование'})).toBeNull();
});

it('requires fact evidence and sends an idempotent confirmation instead of creating cash',async()=>{
 request={...request,status:'approved',approval_id:'approval-1',approval_version:4,can:{...request.can,submit:false,confirm:true}};
 const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>{if(path.endsWith('/confirm'))return {...request,status:'confirmed'};return original(path,method,body)});
 const dialog=await detail();fireEvent.click(dialog.getByRole('button',{name:'Подтвердить факт расхода'}));
 expect((dialog.getByRole('button',{name:'Подтвердить факт расхода'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(dialog.getByLabelText('Основание подтверждения факта'),{target:{value:'Акт услуг за октябрь проверен'}});fireEvent.click(dialog.getByRole('button',{name:'Подтвердить факт расхода'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/confirm'))?.[2]).toMatchObject({version:2,reason:'Акт услуг за октябрь проверен',request_key:expect.any(String)}));
 expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('cash-ledger'))).toBe(false);
});

it('keeps a new draft and stops duplicate creation after an uncertain response',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>{if(path===expenseRoot&&method==='POST')throw Object.assign(new Error('Сервер не ответил'),{status:503});return original(path,method,body)});
 mount();fireEvent.click(await screen.findByRole('button',{name:'Новая заявка'}));const dialog=within(screen.getByRole('dialog',{name:'Новая заявка на расход'}));
 fireEvent.change(dialog.getByLabelText('Название расхода'),{target:{value:'Сохранить этот черновик'}});fireEvent.change(dialog.getByLabelText('Контрагент'),{target:{value:'Сервис'}});fireEvent.change(dialog.getByLabelText('Сумма заявки, ₽'),{target:{value:'100'}});fireEvent.change(dialog.getByLabelText('Документ или основание'),{target:{value:'Документ расхода'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить черновик'}));await dialog.findByText('Сервер не ответил');
 expect((dialog.getByLabelText('Название расхода') as HTMLInputElement).value).toBe('Сохранить этот черновик');
 await dialog.findByText(/Повторная отправка остановлена/);fireEvent.click(dialog.getByRole('button',{name:'Сохранить черновик'}));
 expect(vi.mocked(api).mock.calls.filter(([path,method])=>path===expenseRoot&&method==='POST')).toHaveLength(1);
});

it('shows supplier orders in execution with actual source links',async()=>{
 state.query='view=execution';const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>path.startsWith('/v2/finance/management/expenses?')?{since:'2026-10-01',until:'2026-10-31',totals:{requested:'100',approved:'100',accrued:'0',paid:'25',remaining:'75',overdue:'0'},items:[{id:'po-1',title:'Заказ сырья',counterparty:'Поставщик',status:'confirmed',amount:'100',approved_amount:'100',accrued_amount:'0',paid_amount:'25',remaining_amount:'75',overdue_amount:'0',href:'/supply/orders/po-1',source:'purchase_order'}]}:original(path,method,body));
 mount();await screen.findByRole('link',{name:'Заказ сырья'});expect(screen.getByRole('link',{name:'Заказ сырья'}).getAttribute('href')).toBe('/supply/orders/po-1');expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});

it('shows a team aggregate through P&L without offering a private request detail',async()=>{
 state.query='view=execution';const original=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation(async(path,method,body)=>path.startsWith('/v2/finance/management/expenses?')?{since:'2026-10-01',until:'2026-10-31',totals:{requested:'100',approved:'100',accrued:'100',paid:'25',remaining:'75',overdue:'0'},items:[{id:'team-aggregate',title:'Расходы команды без персональной детализации',counterparty:'',status:'aggregate',amount:'100',approved_amount:'100',accrued_amount:'100',paid_amount:'25',remaining_amount:'75',overdue_amount:'0',href:'/finance/pnl',source:'expense_request'}]}:original(path,method,body));
 mount();const link=await screen.findByRole('link',{name:'Расходы команды без персональной детализации'});expect(link.getAttribute('href')).toBe('/finance/pnl');expect(screen.getByText('Сводно')).toBeTruthy();
 expect(screen.queryByRole('button',{name:'Расходы команды без персональной детализации'})).toBeNull();expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/team-aggregate'))).toBe(false);
});
