import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {FinanceCashCalendar} from '../features/finance/FinanceCashCalendar';
import {exactMoney,financeCents,financeSum,type CashCalendar} from '../features/finance/financeManagement';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const state=vi.hoisted(()=>({query:'since=2026-10-01',user:{id:'finance-user',tenant_id:'tenant-a',roles:['finance'],permissions:['finance.read','finance.write'],role_names:{finance:'Финансист'},demo:false}}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(state.query),usePathname:()=>'/finance/calendar',useRouter:()=>({push:vi.fn()})}));
vi.mock('../features/workspace/SessionBoundary',()=>({useSession:()=>state.user}));
const report:CashCalendar={since:'2026-10-01',until:'2026-12-30',as_of:'2026-10-01T12:00:00Z',opening_balance:null,opening_complete:false,complete:false,
 warnings:[{code:'opening',title:'Подтвердите начальный остаток',href:'/finance/expenses?tab=cashflow'}],
 weeks:[{since:'2026-10-01',until:'2026-10-07',income:'5000.10',outgoing:'7000.20',net:'-2000.10',balance:null,
 entries:[{id:'expense-1',day:'2026-10-05',label:'Подписка на сервис',amount:'7000.20',direction:'out',source:'Заявка на расход',confidence:'expected',href:'/finance/requests?request=expense-1'}]}]};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><FinanceCashCalendar/></QueryClientProvider>)}
beforeEach(()=>{state.query='since=2026-10-01';state.user.permissions=['finance.read','finance.write'];vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue(report)});

it('keeps unconfirmed cash balances unknown while showing known expected movements',async()=>{
 mount();await screen.findByText('Подписка на сервис');
 const totals=within(screen.getByLabelText('Деньги за 13 недель'));
 expect(screen.getByRole('region',{name:'Полнота календаря'})).toBeTruthy();
 expect(screen.getByText('Нужно подтвердить начальный остаток')).toBeTruthy();
 expect(screen.getByText('Не подтверждён')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Подписка на сервис'}).getAttribute('href')).toBe('/finance/requests?request=expense-1');
 expect(screen.getByText('Ожидается')).toBeTruthy();
 expect(totals.getByText('—')).toBeTruthy();
 expect(vi.mocked(api).mock.calls.every(([,method])=>method==='GET')).toBe(true);
});

it('applies a new calendar date only on explicit submission and preserves it on a source failure',async()=>{
 let fail=false;vi.mocked(api).mockImplementation(async()=>{if(fail)throw Object.assign(new Error('Календарь недоступен'),{status:503});return report});
 mount();await screen.findByText('Подписка на сервис');
 fireEvent.change(screen.getByLabelText('Начало календаря'),{target:{value:'2026-11-01'}});
 expect(vi.mocked(api)).toHaveBeenCalledTimes(1);fail=true;
 fireEvent.click(screen.getByRole('button',{name:'Показать 13 недель'}));await screen.findByText('Календарь недоступен');
 expect((screen.getByLabelText('Начало календаря') as HTMLInputElement).value).toBe('2026-11-01');
 expect(vi.mocked(api).mock.calls[1][0]).toBe('/v2/finance/management/cash-calendar?since=2026-11-01');
 fail=false;fireEvent.click(screen.getByRole('button',{name:'Повторить'}));await screen.findByText('Подписка на сервис');
});

it('does not request financial data without finance read permission',async()=>{
 state.user.permissions=[];mount();await screen.findByText('Нет доступа к финансовому календарю');expect(vi.mocked(api)).not.toHaveBeenCalled();
});

it('uses exact cents for split validation and never rounds or guesses malformed inputs',()=>{
 expect(exactMoney('12 345,67')).toBe('12345.67');expect(financeSum(['0.10','0.20'])).toBe('0.30');
 expect(exactMoney('−2 000,10')).toBe('-2000.10');
 for(const value of ['', '1e3','1.001','NaN','Infinity'])expect(financeCents(value)).toBeNull();
 expect(financeSum(['1.00',''])).toBeNull();
});

it('keeps marketplace receipts without a due date outside weekly totals and links to their source',async()=>{
 vi.mocked(api).mockResolvedValue({...report,unscheduled:[{id:'wb-accrual',label:'Начисления WB',amount:'25000.25',source:'Финансовый отчёт WB',confidence:'expected',href:'/finance/wb'}]});
 mount();const block=within(await screen.findByRole('region',{name:'Поступления без подтверждённой даты'}));
 expect(block.getByRole('link',{name:'Начисления WB'}).getAttribute('href')).toBe('/finance/wb');
 expect(block.getByText(/не включены в недельный остаток/)).toBeTruthy();
 expect(block.getByRole('link',{name:'Открыть журнал денег'}).getAttribute('href')).toBe('/finance/expenses?tab=journal');
});

it('gives unnamed calendar operations and undated receipts meaningful visible links',async()=>{
 vi.mocked(api).mockResolvedValue({...report,weeks:[{...report.weeks[0],entries:[{...report.weeks[0].entries[0],label:'  ',source:'Журнал денег',href:'/finance/expenses?tab=journal'}]}],unscheduled:[{id:'receipt',label:'',amount:'10.00',source:'Отчёт WB',confidence:'expected',href:'/finance/wb'}]});
 mount();
 expect(await screen.findByRole('link',{name:'Платёж · Журнал денег'})).toBeTruthy();
 expect(screen.getByRole('link',{name:'Поступление · Отчёт WB'})).toBeTruthy();
 expect(screen.getAllByRole('link').every(link=>link.textContent?.trim())).toBe(true);
 expect(vi.mocked(api).mock.calls.every(([,method])=>method==='GET')).toBe(true);
});

it('shows a negative confirmed weekly balance without treating it as missing',async()=>{
 vi.mocked(api).mockResolvedValue({...report,opening_balance:'1000.00',opening_complete:true,complete:true,warnings:[],weeks:[{...report.weeks[0],balance:'-1000.10'}]});
 mount();await screen.findByText('Подписка на сервис');expect(screen.queryByText('Не подтверждён')).toBeNull();
 await waitFor(()=>expect(screen.getByText(/−?1[\s\u00a0\u202f]?000,1/)).toBeTruthy());
});
