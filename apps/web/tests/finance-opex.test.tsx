import {render,screen,within} from '@testing-library/react';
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
 const section=within(await show());expect(section.getByText('30,33 ₽')).toBeTruthy();expect(section.getByText('29,67 ₽')).toBeTruthy();for(const link of section.getAllByRole('link')){expect(link.getAttribute('href')).toBe('/finance/expenses?from=2026-01-01&to=2026-01-31')}
});
it('does not display an empty journal as zero or invent a profit after expenses',async()=>{
 const section=within(await show({opex:null,opex_count:0,profit_after_opex:null}));expect(section.getByText('Операционные расходы не внесены')).toBeTruthy();expect(section.queryByText('0,00 ₽')).toBeNull();expect(section.getByText('—')).toBeTruthy();
});
it('keeps unknown profit unknown while showing the entered expenses',async()=>{
 const section=within(await show({profit:null,profit_after_opex:null}));expect(section.getByText('30,33 ₽')).toBeTruthy();expect(section.getByText('—')).toBeTruthy();expect(section.getByText('Для прибыли после расходов сначала укажите себестоимость товаров.')).toBeTruthy();
});
