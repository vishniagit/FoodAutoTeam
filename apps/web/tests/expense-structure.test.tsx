import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {ExpenseStructure} from '../features/finance/ExpenseStructure';
import {waterfallRows,type ExpenseStructureReport,type StructureRow} from '../features/finance/expenseStructure';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/finance/structure',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['finance.read'],roles:['head']})}));
vi.mock('../ui/PeriodPicker',()=>({usePeriod:()=>'&since=2026-01-01&until=2026-01-31',PeriodPicker:()=>null}));
vi.mock('../features/finance/ExpenseStructureChart',()=>({ExpenseStructureChart:()=> <p>Водопад</p>}));
const row=(key:string,group:string,label:string,amount:string,share:string):StructureRow=>({key,group,label,amount,share,per_unit:amount,previous_share:'10',source:'журнал',complete:true});
export function structureFixture():ExpenseStructureReport{
 const rows=[{...row('commission','marketplace','Комиссия','200','20'),source:'отчёт WB, отчёт Ozon',providers:[{provider:'wb',amount:'100',share:'25',revenue:'400',per_unit:'20',previous_share:'20',complete:true,estimate:false}]},row('cogs','goods','Начисленная себестоимость','300','30'),row('team_other','team','Команда и прочие операционные','100','10')];
 const total={revenue:'1000',units:10,profit_net:'400',profit_net_known:'400',profit_net_share:'40',profit_net_known_share:'40',cost_coverage:'100',ads_source:'marketplace'};
 const group_totals=rows.map(r=>({key:r.group,label:r.label,amount:r.amount,share:r.share,previous_share:'10',complete:true,source:r.source}));
 return {since:'2026-01-01',until:'2026-01-31',partial:false,rows,total,group_totals:[...group_totals,{key:'business',label:'Расходы бизнеса',amount:'100',share:'10',previous_share:'8',complete:true,source:'журнал'}],groups:group_totals.map(g=>({key:g.key,label:g.label})),quality:[],payroll_access:false,previous:{since:'2025-12-01',until:'2025-12-31',total:{...total,profit_net_share:'42'}},months:[{since:'2026-01-01',until:'2026-01-31',rows,total,quality:[],partial:false}]};
}
function show(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><ExpenseStructure/></QueryClientProvider>)}
beforeEach(()=>{vi.mocked(api).mockReset().mockResolvedValue(structureFixture())});
it('keeps complete shares including profit equal to 100 and never invents the unknown endpoint',()=>{
 const data=structureFixture(),rows=waterfallRows(data);expect(rows.filter(r=>r.key!=='revenue').reduce((sum,r)=>sum+Number(r.share),0)).toBeCloseTo(100,6);
 data.total.profit_net=null;data.total.profit_net_share=null;expect(waterfallRows(data).at(-1)?.share).toBeNull();
});
it('shows four KPIs, exact source amounts, provider shares and the XLSX route without payroll disclosure',async()=>{
 const view=show();await screen.findByRole('heading',{name:'Статьи расходов'});
 expect(screen.getByText('Площадкам')).toBeTruthy();expect(view.container.textContent).not.toContain('Зарплата');
 fireEvent.click(screen.getByRole('button',{name:/^WB$/}));
 const table=within(screen.getByRole('region',{name:'Статьи расходов'}));expect(table.getByText('25 %')).toBeTruthy();expect(table.getByText('+5')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Скачать XLSX'}).getAttribute('href')).toBe('/api/v2/finance/structure.xlsx?since=2026-01-01&until=2026-01-31&months=6');
});
it('labels estimates, absent data, incomplete cost and partial month cells',async()=>{
 const data=structureFixture();data.rows[0].complete=false;data.rows[0].estimate=true;data.rows[1].complete=false;data.rows[1].coverage='98';data.total.profit_net=null;data.total.profit_net_share=null;data.months[0].partial=true;
 data.months[0].quality=[{key:'access:wb',title:'Нет отчёта WB'}];vi.mocked(api).mockResolvedValue(data);show();
 await screen.findByText('Неполный итог · известная часть');expect(screen.getAllByText('оценка').length).toBeGreaterThan(0);expect(screen.getAllByText('неполный месяц').length).toBeGreaterThan(0);expect(screen.getAllByRole('link',{name:'Нет отчёта WB'})[0]).toBeTruthy();
});
it('has useful empty and error states',async()=>{
 const data=structureFixture();data.total.revenue='0';vi.mocked(api).mockResolvedValue(data);const view=show();await screen.findByText('Нет продаж за период');view.unmount();
 vi.mocked(api).mockRejectedValue(Error('Недоступна структура'));show();expect(await screen.findByText('Недоступна структура')).toBeTruthy();
});

it('distinguishes common accruals from manual P&L adjustments and links to that month',async()=>{
 const data=structureFixture();data.total.profit_basis='source_accruals_before_pnl_adjustments';data.pnl_bridge={month:'2026-01',status:'draft',version:2,basis:'shared_business_accruals',pnl_net_profit:'350.00',draft_net_profit:'350.00',complete:false,rows:[{code:'company_opex',label:'Расходы компании',automatic_amount:'100.00',pnl_amount:'150.00',manual_effect:'50.00',mode:'add',complete:false}],href:'/finance/pnl?month=2026-01',note:'Общее основание начислений'};vi.mocked(api).mockResolvedValue(data);show();const bridge=await screen.findByRole('region',{name:'Связь структуры с P&L'});expect(within(bridge).getByText(/до ручных поправок P&L/)).toBeTruthy();expect(within(bridge).getByRole('link',{name:'Открыть P&L за этот месяц'}).getAttribute('href')).toBe('/finance/pnl?month=2026-01');fireEvent.click(within(bridge).getByText('Сравнить статьи с P&L'));expect(within(bridge).getByText(/^50,00\s*₽$/)).toBeTruthy();
});
it('labels a closed snapshot and preserves an unknown historical unit count',async()=>{
 const data=structureFixture();data.total.units=null;data.total.profit_basis='closed_pnl_snapshot';data.pnl_bridge={month:'2026-01',status:'closed',version:4,basis:'closed_pnl_snapshot',pnl_net_profit:'400.00',draft_net_profit:'400.00',complete:true,rows:[],href:'/finance/pnl?month=2026-01',note:'Сохранённый снимок месяца'};vi.mocked(api).mockResolvedValue(data);const view=show();await screen.findByText('Закрытый снимок');expect(view.container.textContent).toContain('— шт.');expect(view.container.textContent).not.toContain('0 шт.');expect(screen.getByText('Закрытый P&L')).toBeTruthy();
});
