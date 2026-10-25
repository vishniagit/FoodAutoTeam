import {render,screen,fireEvent} from '@testing-library/react';
import {it,expect,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Pnl} from '../features/finance/Pnl';
import type {PnlReport} from '../features/finance/pnl';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('month=2026-09'),usePathname:()=>'/finance/pnl/manual'}));
const entry={id:'certification',version:1,name:'Сертификация',parent_code:'sales',active:true};
function mount(){
 const value:PnlReport={month:'2026-09',since:'2026-09-01',until:'2026-09-30',as_of:'2026-10-24',version:0,status:'draft',settings:{recognition_basis:'accrual',tax_regime:'',vat_status:'unknown',tax_rate:null,vat_rate:null,tax_effective_from:null,business_expenses_confirmed:false,delivery_treatment:'unconfirmed',self_buyouts:'unconfirmed',accounting_note:''},source_hash:'a'.repeat(64),
 rows:[{code:'sales',label:'Продажи',group:'revenue',sign:1,source_proof:'b'.repeat(64),auto:{amount:'1000.12',complete:true,source:'Отчёт',href:'/finance'},manual:{mode:'auto',amount:null,source_note:'',verified:false},amount:'1000.12',complete:true}],layout:[{kind:'row',code:'sales'},{kind:'total',code:'net_profit'}],totals:[{key:'net_profit',label:'Чистая прибыль',amount:'1000.12',draft_amount:'1000.12',complete:true,formula:'Продажи',row_codes:['sales']}],quality:[],bank_tax_payments:null,payroll_access:false,cost_method:'Версии',blockers:[],can_close:false,can_write:true,history_count:0};
 vi.mocked(api).mockImplementation(async(url,method,body)=>{
  if(url==='/pnl/articles')return method==='POST'?{...entry,id:'created',name:(body as {name:string}).name}:{items:[entry],parents:[{code:'sales',label:'Продажи',group:'revenue',sign:1}]};
  if(method==='PUT')return {...value,version:1};return value;
 });
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Pnl view="manual"/></QueryClientProvider>);
}
async function attach(effect='additional'){
 fireEvent.click(await screen.findByRole('button',{name:'Добавить статью'}));
 fireEvent.change(await screen.findByRole('combobox',{name:'Статья из справочника'}),{target:{value:entry.id}});
 fireEvent.change(screen.getByRole('combobox',{name:'Как учитывать сумму'}),{target:{value:effect}});
 fireEvent.click(screen.getByRole('button',{name:'Добавить в черновик месяца'}));
}
it('attaches to the draft, resets edited verification and sends exact money only on Save',async()=>{
 mount();await attach();const amount=await screen.findByLabelText('Сертификация — ручная сумма, ₽ за месяц');
 fireEvent.change(amount,{target:{value:'20,01'}});fireEvent.click(screen.getByRole('button',{name:'Основание: Сертификация'}));
 fireEvent.change(screen.getByRole('textbox',{name:'Сертификация — документ или основание'}),{target:{value:'Акт за месяц'}});
 const check=screen.getByLabelText('Сумма проверена и не включена в основной итог') as HTMLInputElement;
 fireEvent.click(check);expect(check.checked).toBe(true);fireEvent.change(amount,{target:{value:'20,02'}});expect(check.checked).toBe(false);fireEvent.click(check);
 expect(vi.mocked(api).mock.calls.filter(call=>call[1]&&call[1]!=='GET')).toHaveLength(0);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить и пересчитать'}));await screen.findByText('Сохранено. Итоги пересчитаны.');
 const body=vi.mocked(api).mock.calls.find(call=>call[1]==='PUT')![2] as {custom_articles:unknown[];lines:unknown[]};
 expect(body.custom_articles).toEqual([{article_id:entry.id,catalog_version:1,effect:'additional',amount:'20.02',source_note:'Акт за месяц',verified:true,source_proof:'b'.repeat(64)}]);expect(body.lines).toHaveLength(1);
});
it('saves an empty detail draft as unknown, without assuming zero',async()=>{
 mount();await attach('detail');fireEvent.click(await screen.findByRole('button',{name:'Сохранить и пересчитать'}));await screen.findByText('Сохранено. Итоги пересчитаны.');
 const body=vi.mocked(api).mock.calls.find(call=>call[1]==='PUT')![2] as {custom_articles:unknown[]};expect(body.custom_articles).toEqual([expect.objectContaining({amount:null,effect:'detail',verified:false})]);
});
it('creates the catalog entry explicitly without writing monthly financial data',async()=>{
 mount();fireEvent.click(await screen.findByRole('button',{name:'Добавить статью'}));fireEvent.click(await screen.findByRole('button',{name:'Создать статью в справочнике'}));
 fireEvent.change(screen.getByRole('textbox',{name:'Название статьи'}),{target:{value:'Новый доход'}});fireEvent.change(screen.getByRole('combobox',{name:'Основная статья P&L'}),{target:{value:'sales'}});
 fireEvent.click(screen.getByRole('button',{name:'Создать в справочнике'}));await screen.findByRole('combobox',{name:'Статья из справочника'});
 expect(vi.mocked(api).mock.calls.filter(call=>call[1]==='POST')).toHaveLength(1);expect(vi.mocked(api).mock.calls.some(call=>call[1]==='PUT')).toBe(false);
 expect((screen.getByRole('combobox',{name:'Статья из справочника'}) as HTMLSelectElement).value).toBe('created');
});
it('removes a draft attachment without deleting its catalog entry',async()=>{
 mount();await attach();fireEvent.click(await screen.findByRole('button',{name:'Основание: Сертификация'}));fireEvent.click(screen.getByRole('button',{name:'Убрать из месяца: Сертификация'}));
 expect(screen.queryByLabelText('Сертификация — ручная сумма, ₽ за месяц')).toBeNull();expect(vi.mocked(api).mock.calls.some(call=>call[1]==='DELETE'||call[1]==='PATCH'||call[1]==='PUT')).toBe(false);
});
