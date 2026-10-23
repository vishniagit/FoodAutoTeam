import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Finance,type FinanceOverview} from '../features/finance/Finance';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/finance',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['finance.read']})}));
vi.mock('../features/finance/FinanceAnalytics',()=>({FinanceAnalytics:()=>null}));
vi.mock('../ui/PeriodPicker',()=>({usePeriod:()=>'&since=2026-01-01&until=2026-01-31',PeriodPicker:()=>null}));
const base:FinanceOverview={since:'2026-01-01',until:'2026-01-31',providers:[],total:{revenue:'100.00',fees:'-20.00',payout:'80.00',cogs:'20.00',cost_coverage:'100',profit:'60.00',profit_known:'60.00',complete:true,opex:'30.33',opex_count:2,profit_after_opex:'29.67'},products:[],gaps:[],groups:[]};
beforeEach(()=>{vi.mocked(api).mockReset()});
async function show(total:Partial<FinanceOverview['total']>={}){vi.mocked(api).mockResolvedValue({...base,total:{...base.total,...total}});render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><Finance/></QueryClientProvider>);return await screen.findByRole('region',{name:'Общие расходы и прибыль'})}
it('shows both business totals below profit and retains the selected period in expense links',async()=>{
 const section=within(await show());expect(section.getByText('30,33 ₽')).toBeTruthy();expect(section.getByText('29,67 ₽')).toBeTruthy();for(const link of section.getAllByRole('link').filter(link=>['Операционные расходы','Прибыль после расходов'].includes(link.textContent??''))){expect(link.getAttribute('href')).toBe('/finance/expenses?from=2026-01-01&to=2026-01-31')}
});
it('does not display an empty journal as zero or invent a profit after expenses',async()=>{
 const section=within(await show({opex:null,opex_count:0,profit_after_opex:null}));expect(section.getByText('Операционные расходы не внесены')).toBeTruthy();expect(section.queryByText('0,00 ₽')).toBeNull();expect(section.getByText('—')).toBeTruthy();
});
it('keeps unknown profit unknown while showing the entered expenses',async()=>{
 const section=within(await show({profit:null,profit_after_opex:null}));expect(section.getByText('30,33 ₽')).toBeTruthy();expect(section.getByText('—')).toBeTruthy();expect(section.getByText('Для прибыли после расходов сначала укажите себестоимость товаров.')).toBeTruthy();
});
it('shows the server supplied known profit including exact cents and marks missing goods',async()=>{
 const section=within(await show({profit:null,profit_after_opex:null,profit_after_opex_known:'-10.12',cost_missing_count:1,cost_missing_revenue_share:'1.4'}));
 expect(section.getByText('−10,12 ₽')).toBeTruthy();expect(section.getByText(/Неполная: без 1 товаров без себестоимости \(1,4 % выручки\)/)).toBeTruthy();
 expect(section.queryByText('Для прибыли после расходов сначала укажите себестоимость товаров.')).toBeNull();
});
it('shows prorated expenses only as a server supplied estimate with a full month link',async()=>{
 const section=within(await show({accrual_compatible_window:false,opex_prorated:'20.55',profit_after_opex:null}));
 expect(section.getByText(/Пропорционально дням: 20,55 ₽/)).toBeTruthy();expect(section.getByText('оценка')).toBeTruthy();
 expect(section.getByRole('link',{name:'Показать полный месяц'}).getAttribute('href')).toBe('/finance?period=month&from=2026-01-01&to=2026-01-31');
});
it('opens advertising choice from the profit quality list without saving on selection',async()=>{
 vi.mocked(api).mockImplementation(async path=>path.endsWith('/policy')?{version:0,ads_source:'unresolved',can_edit:true}:{...base,gaps:[{key:'ads_source',title:'Источник рекламы не выбран',description:'Нужно решение владельца'}]});
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><Finance/></QueryClientProvider>);
 fireEvent.click(await screen.findByRole('button',{name:'Выбрать источник рекламы'}));
 const select=await screen.findByLabelText('Источник рекламных расходов');expect(select).toHaveProperty('value','unresolved');
 fireEvent.change(select,{target:{value:'bank'}});
 expect(vi.mocked(api).mock.calls.some(([,method])=>method==='PUT')).toBe(false);
});
