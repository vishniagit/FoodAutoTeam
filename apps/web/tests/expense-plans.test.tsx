import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {UnitEconomics} from '../features/finance/UnitEconomics';
import {expenseFields,type ExpensePlan,type UnitExpenseReport} from '../features/finance/expensePlans';
import {api} from '../lib/api';

const state=vi.hoisted(()=>({query:'',permissions:['finance.read','finance.write'],push:vi.fn()}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/finance/unit',useSearchParams:()=>new URLSearchParams(state.query),useRouter:()=>({push:state.push})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:state.permissions,roles:['head']})}));
vi.mock('../features/finance/UnitAnalytics',()=>({UnitAnalytics:()=>null}));
const plan:ExpensePlan={id:'plan-1',revision:1,effective_on:'2027-01-01',source_ref:'Будущий тариф',overrides:Object.fromEntries(expenseFields.map(f=>[f.key,f.key==='commission_pct'?'35':null])) as ExpensePlan['overrides']};
function report(mode:'fact'|'plan'='fact',stored=false):UnitExpenseReport{
 return {since:'2026-01-01',until:'2026-01-31',mode,can_write:true,scenario:{mode,configured:stored?1:0,applied:mode==='plan'&&stored?1:0,blocked:0},shared:[{provider:'wb',amount:'30',label:'Общие расходы'}],quality:[],note:'До собственных расходов бизнеса.',
  items:[{id:'sku',code:'TEST-1',name:'Синтетический товар',provider:'wb',units:1,seller_price:'1000',payout:mode==='plan'&&stored?'530':'600',cost:'100',profit:mode==='plan'&&stored?'430':'500',margin:mode==='plan'&&stored?43:50,includes_logistics:true,period_revenue:'1000',period_profit:mode==='plan'&&stored?'430':'500',source_complete:true,ads_override_allowed:true,plan:stored?plan:null,scenario_state:mode==='plan'&&stored?'plan':'fact',scenario_reason:null,
   expense_details:expenseFields.map(f=>({key:f.expense,label:f.label,amount:f.key==='commission_pct'?'280':'20',actual_amount:f.key==='commission_pct'?'280':'20',share:f.key==='commission_pct'?'28':'2',per_unit:f.key==='commission_pct'?'280':'20',actual_share:f.key==='commission_pct'?'28':'2',actual_per_unit:f.key==='commission_pct'?'280':'20',planned:mode==='plan'&&stored&&f.key==='commission_pct'}))}]};
}
function wrapper(client:QueryClient){return <QueryClientProvider client={client}><UnitEconomics/></QueryClientProvider>}
function show(){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});return {client,...render(wrapper(client))}}
beforeEach(()=>{state.query='view=report';state.permissions=['finance.read','finance.write'];state.push.mockReset();vi.mocked(api).mockReset().mockImplementation(async()=>report())});

it('uses the complete-finance unit endpoint and links matching expenses with the same period',async()=>{
 show();await screen.findByRole('button',{name:'Расходы и план'});
 expect(vi.mocked(api)).toHaveBeenCalledWith('/v2/finance/unit-economics?provider=all&mode=fact');
 expect(screen.getByRole('link',{name:'Структура расходов'}).getAttribute('href')).toBe('/finance/structure?from=2026-01-01&to=2026-01-31');
 expect(screen.getByText('Нераспределённые расходы площадок')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Плановые расходы'}));expect(state.push).toHaveBeenCalledWith('/finance/unit?view=report&expenses=plan',{scroll:false});
 expect(vi.mocked(api).mock.calls.every(c=>!c[1])).toBe(true);
});

it('keeps saved future rates separate from current values across mode changes',async()=>{
 vi.mocked(api).mockImplementation(async url=>report(String(url).includes('mode=plan')?'plan':'fact',true));
 const view=show();await screen.findByRole('button',{name:'Расходы и план'});
 fireEvent.click(screen.getByRole('button',{name:'Расходы и план'}));
 const dialog=within(screen.getByRole('dialog'));expect((dialog.getByLabelText('Комиссия, %') as HTMLInputElement).value).toBe('35');
 expect(dialog.getAllByText(/280/).length).toBeGreaterThan(0);
 fireEvent.click(dialog.getByRole('button',{name:'Закрыть'}));
 state.query='view=report&expenses=plan';view.rerender(wrapper(view.client));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(c=>String(c[0]).includes('mode=plan'))).toBe(true));
 expect((await screen.findByRole('link',{name:'Структура расходов'})).getAttribute('href')).toContain('expenses=plan');
 expect(vi.mocked(api).mock.calls.every(c=>!c[1])).toBe(true);
});

it('saves only explicit overrides with a source, date, version and idempotency key',async()=>{
 vi.mocked(api).mockImplementation(async(_url,method)=>method==='PUT'?plan:report());
 show();fireEvent.click(await screen.findByRole('button',{name:'Расходы и план'}));
 const dialog=within(screen.getByRole('dialog'));
 fireEvent.change(dialog.getByLabelText('Комиссия, %'),{target:{value:'35'}});
 fireEvent.change(dialog.getByLabelText('Планируется с'),{target:{value:'2027-01-01'}});
 fireEvent.change(dialog.getByLabelText('Основание плана'),{target:{value:'Будущий тариф'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить план'}));
 await dialog.findByText(/План сохранён/);
 const calls=vi.mocked(api).mock.calls.filter(c=>c[1]==='PUT');expect(calls).toHaveLength(1);
 expect(calls[0][0]).toBe('/v2/finance/unit-economics/sku/wb/plan');
 expect(calls[0][2]).toMatchObject({expected_id:null,effective_on:'2027-01-01',source_ref:'Будущий тариф',overrides:{commission_pct:'35',acquiring_pct:null,ads_pct:null}});
 expect((calls[0][2] as {request_key:string}).request_key).toMatch(/^[0-9a-f-]{36}$/);
});

it('an uncertain save retries the same snapshot and cannot submit edited values',async()=>{
 let count=0;vi.mocked(api).mockImplementation(async(_url,method)=>{if(method==='PUT'){if(++count===1)throw Object.assign(Error('Связь прервана'),{status:503});return plan}return report()});
 show();fireEvent.click(await screen.findByRole('button',{name:'Расходы и план'}));const dialog=within(screen.getByRole('dialog'));
 fireEvent.change(dialog.getByLabelText('Комиссия, %'),{target:{value:'35'}});fireEvent.change(dialog.getByLabelText('Основание плана'),{target:{value:'Будущий тариф'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить план'}));await dialog.findByText('Связь прервана');
 expect((dialog.getByLabelText('Комиссия, %').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
 fireEvent.click(dialog.getByRole('button',{name:'Повторить сохранение с тем же ключом'}));await dialog.findByText(/План сохранён/);
 const calls=vi.mocked(api).mock.calls.filter(c=>c[1]==='PUT');expect(calls).toHaveLength(2);expect(calls[1][2]).toEqual(calls[0][2]);
});

it('read-only users can inspect actual and plan expenses but cannot save',async()=>{
 state.permissions=['finance.read'];show();fireEvent.click(await screen.findByRole('button',{name:'Расходы и план'}));
 const dialog=within(screen.getByRole('dialog'));expect(dialog.queryByRole('button',{name:'Сохранить план'})).toBeNull();
 expect((dialog.getByLabelText('Комиссия, %').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
});

it('unknown sources retain unknown profit and block the advertising field when its source is bank',async()=>{
 const value=report();value.items[0]={...value.items[0],profit:null,margin:null,payout:null,source_complete:false,ads_override_allowed:false};vi.mocked(api).mockResolvedValue(value);
 show();fireEvent.click(await screen.findByRole('button',{name:'Расходы и план'}));const dialog=within(screen.getByRole('dialog'));
 expect(dialog.getByText(/Полного финансового основания нет/)).toBeTruthy();expect((dialog.getByLabelText('Реклама площадки, %') as HTMLInputElement).disabled).toBe(true);
});
