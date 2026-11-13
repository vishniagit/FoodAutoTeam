import {render,screen,fireEvent,within} from '@testing-library/react';
import {describe,it,expect,vi,beforeEach} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Pnl} from '../features/finance/Pnl';
import {parsePnlTable,monthsBetween,shiftMonth} from '../features/finance/PnlTools';
import {cents} from '../features/finance/pnlEditor';
import {short} from '../features/finance/PnlTable';
import type {PnlPeriod,PnlReport} from '../features/finance/pnl';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
let path='/finance/pnl/manual';
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('month=2026-09&layout=classic'),usePathname:()=>path,useRouter:()=>({push:vi.fn()})}));
const manual={mode:'auto' as const,amount:null,source_note:'',verified:false};
const data=():PnlReport=>({id:'month-1',month:'2026-09',since:'2026-09-01',until:'2026-09-30',as_of:'2026-10-24',version:1,status:'draft',
 settings:{recognition_basis:'accrual',tax_regime:'',vat_status:'unknown',tax_rate:null,vat_rate:null,tax_effective_from:null,business_expenses_confirmed:false,delivery_treatment:'unconfirmed',self_buyouts:'unconfirmed',accounting_note:''},source_hash:'a'.repeat(64),
 rows:[{code:'sales',label:'Выручка от продаж',group:'revenue',sign:1,auto:{amount:'1000.00',complete:true,source:'Отчёт',href:'/finance'},manual,amount:'1000.00',complete:true,plan:'1200.00'},
  {code:'cogs',label:'Себестоимость проданного товара',group:'goods',sign:-1,auto:{amount:null,complete:false,source:'Нет',href:'/products/costs'},manual,amount:null,complete:false,plan:null},
  {code:'taxes',label:'Начисленные налоги месяца',group:'tax',sign:-1,auto:{amount:null,complete:false,source:'Документ',href:'/finance/pnl/manual'},manual,amount:null,complete:false}],
 totals:[{key:'net_revenue',label:'Чистая выручка',amount:'1000.00',draft_amount:'1000.00',complete:true,formula:'',row_codes:['sales'],known_count:1,plan:'1200.00'},
  {key:'gross_profit',label:'Валовая прибыль',amount:null,draft_amount:'1000.00',complete:false,formula:'',row_codes:['sales','cogs'],known_count:1,plan:'1200.00'},
  {key:'net_profit',label:'Чистая прибыль',amount:null,draft_amount:'1000.00',complete:false,formula:'',row_codes:['sales','cogs','taxes'],known_count:1,plan:'1200.00'}],
 quality:[],bank_tax_payments:null,payroll_access:false,cost_method:'',blockers:[],can_close:false,can_write:true,history_count:0,budget:{version:2,lines:{sales:'1200.00'}},attachments:[{id:'file-1',file_name:'akt.pdf',size:2048,code:'taxes',created_at:'2026-10-24'}],
 channels:{accounts:[{id:'wb',label:'Wildberries · основной',provider:'wb',complete:true},{id:'ozon',label:'Ozon · основной',provider:'ozon',complete:true}],
  rows:[{code:'sales',label:'Выручка от продаж',sign:1,values:{wb:'700.00',ozon:'300.00'},unallocated:'0.00',amount:'1000.00',complete:true}],result:{wb:'700.00',ozon:'300.00'},missing:['Себестоимость проданного товара'],note:'Сумма распределённых строк.'}});
const period:PnlPeriod={since:'2026-07',until:'2026-09',months:['2026-07','2026-08','2026-09'].map((month,index)=>({month,status:index===0?'closed':'draft',can_close:false,
 rows:{sales:{amount:String(1000+index*100)+'.00',complete:true}},totals:{net_revenue:{amount:String(1000+index*100)+'.00',draft_amount:null,complete:true,known_count:1}}})),
 rows:[{code:'sales',label:'Выручка от продаж',sign:1,group:'revenue'}],stages:[{key:'net_revenue',label:'Чистая выручка'}],
 total:{rows:{sales:{amount:'3300.00',draft_amount:'3300.00',complete:true,known_count:3}},totals:{net_revenue:{amount:'3300.00',draft_amount:'3300.00',complete:true,known_count:3}}}};
function mount(view:'report'|'manual'|'plan'|'period',value=data()){
 path=view==='report'?'/finance/pnl':'/finance/pnl/'+view;
 vi.mocked(api).mockImplementation(async(url,method)=>url.startsWith('/v2/finance/economics/scenarios')?{items:[]}:url.startsWith('/pnl/period')?period:method==='PUT'?{...value,version:value.version+1,budget:{version:3,lines:{sales:'1300.00'}}}:url==='/pnl/2026-08'?{...value,month:'2026-08',totals:value.totals.map(total=>({...total,amount:'800.00'}))}:value);
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Pnl view={view}/></QueryClientProvider>);
}
beforeEach(()=>{vi.mocked(api).mockReset()});
describe('P&L for reports and manual input',()=>{
 it('keeps the same amount inputs while typing, so focus stays in the field',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  fireEvent.change(screen.getByRole('combobox',{name:'Статус статей'}),{target:{value:'all'}});
  const label='Начисленные налоги месяца — ручная сумма, ₽ за месяц',amount=screen.getByLabelText(label);
  amount.focus();fireEvent.change(amount,{target:{value:'4'}});fireEvent.change(amount,{target:{value:'48'}});
  expect(screen.getByLabelText(label)).toBe(amount);expect(document.activeElement).toBe(amount);
 });
 it('keeps the plan input while typing a plan',async()=>{
  mount('plan');const plan=await screen.findByLabelText(/Себестоимость проданного товара/);
  plan.focus();fireEvent.change(plan,{target:{value:'5'}});fireEvent.change(plan,{target:{value:'500'}});
  expect(screen.getByLabelText(/Себестоимость проданного товара/)).toBe(plan);expect(document.activeElement).toBe(plan);
  expect((plan as HTMLInputElement).value).toBe('500');
 });
 it('switches a row to manual entry as soon as a sum is typed and returns it when cleared',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  fireEvent.change(screen.getByRole('combobox',{name:'Статус статей'}),{target:{value:'all'}});
  const amount=screen.getByLabelText('Начисленные налоги месяца — ручная сумма, ₽ за месяц');
  fireEvent.change(amount,{target:{value:'48 000'}});
  expect((screen.getByLabelText('Начисленные налоги месяца — способ заполнения') as HTMLSelectElement).value).toBe('replace');
  expect(screen.getByRole('textbox',{name:'Начисленные налоги месяца — документ или основание'})).toBeTruthy();
  expect(screen.getByRole('link',{name:'akt.pdf'}).getAttribute('href')).toBe('/api/attachments/file-1/download');
  fireEvent.change(amount,{target:{value:''}});
  expect((screen.getByLabelText('Начисленные налоги месяца — способ заполнения') as HTMLSelectElement).value).toBe('auto');
 });
 it('requires a marketplace split to add up to the manual sum before saving',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  fireEvent.change(screen.getByRole('combobox',{name:'Статус статей'}),{target:{value:'all'}});
  fireEvent.change(screen.getByLabelText('Себестоимость проданного товара — ручная сумма, ₽ за месяц'),{target:{value:'100,00'}});
  fireEvent.change(screen.getByRole('textbox',{name:'Себестоимость проданного товара — документ или основание'}),{target:{value:'Расчёт склада'}});
  fireEvent.click(screen.getByLabelText('Разделить по площадкам'));
  fireEvent.change(screen.getByLabelText('Wildberries · основной'),{target:{value:'60'}});
  expect(screen.getByText(/Осталось распределить/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Сохранить и пересчитать'}));
  expect(await screen.findByText('Сумма по площадкам должна совпадать с ручной суммой.')).toBeTruthy();
  expect(vi.mocked(api).mock.calls.some(call=>call[1]==='PUT')).toBe(false);
  fireEvent.change(screen.getByLabelText('Ozon · основной'),{target:{value:'40'}});
  expect(screen.getByText('Распределено полностью')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Сохранить и пересчитать'}));
  await screen.findByText('Сохранено. Итоги пересчитаны.');
  const body=vi.mocked(api).mock.calls.find(call=>call[1]==='PUT')![2] as {lines:{code:string;allocation:Record<string,string>|null}[]};
  expect(body.lines.find(row=>row.code==='cogs')!.allocation).toEqual({wb:'60',ozon:'40'});
 });
 it('shows revenue shares, plan deviations, month comparison, exports and the marketplace split',async()=>{
  mount('report');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  expect(screen.getByRole('columnheader',{name:'% выручки'})).toBeTruthy();
  // Sales 200 below plan reduce profit: shown as an unfavourable deviation.
  const deviation=screen.getAllByTitle('Отклонение от плана').find(node=>/200,00/.test(node.textContent??''))!;expect(deviation.className).toMatch(/bad/);
  expect((await screen.findAllByText(/\+25 % к пред\. мес\./)).length).toBeGreaterThan(0);
  expect(screen.getByRole('link',{name:'Скачать Excel',hidden:true}).getAttribute('href')).toBe('/api/pnl/2026-09/export.xlsx');
  expect(screen.getByRole('link',{name:'Скачать PDF',hidden:true}).getAttribute('href')).toBe('/api/pnl/2026-09/export.pdf');
  fireEvent.click(screen.getByText('По площадкам'));
  const split=screen.getByRole('region',{name:'P&L по площадкам'});expect(within(split).getAllByText(/700,00/)).toHaveLength(2);
 });
 it('saves the plan as exact strings and omits empty articles',async()=>{
  mount('plan');await screen.findByRole('heading',{name:'План на месяц'});
  fireEvent.change(screen.getByLabelText('Выручка от продаж'),{target:{value:'1 300,00'}});
  fireEvent.change(screen.getByLabelText('− Себестоимость проданного товара'),{target:{value:'1,005'}});
  expect(screen.getByRole('alert').textContent).toContain('до копеек');
  fireEvent.change(screen.getByLabelText('− Себестоимость проданного товара'),{target:{value:''}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить план'}));
  await screen.findByText('План сохранён.');
  expect(vi.mocked(api).mock.calls.find(call=>call[1]==='PUT')).toEqual(['/pnl/2026-09/budget','PUT',{budget_version:2,lines:[{code:'sales',amount:'1300.00'}]}]);
 });
 it('puts months side by side without loading the monthly form',async()=>{
  mount('period');await screen.findByRole('heading',{name:'Динамика по месяцам'});
  expect(vi.mocked(api).mock.calls.map(call=>call[0])).toEqual(['/pnl/period?since=2026-07&until=2026-09']);
  expect((await screen.findAllByText(/3.*300,00/)).length).toBeGreaterThan(0);
  expect(screen.getByRole('link',{name:'Скачать факт Excel'}).getAttribute('href')).toBe('/api/pnl/period/export.xlsx?since=2026-07&until=2026-09');
  fireEvent.click(screen.getByLabelText('Сравнить с прошлым годом'));
  await screen.findByRole('columnheader',{name:'Изменение'});
  expect(vi.mocked(api).mock.calls.map(call=>call[0])).toContain('/pnl/period?since=2025-07&until=2025-09');
 });
 it('saves one article into several months separately, splitting kopecks exactly and skipping closed months',async()=>{
  mount('manual');await screen.findByRole('heading',{name:'Отчёт за месяц'});
  vi.mocked(api).mockImplementation(async(url,method,body)=>url==='/pnl/2026-07'?{...data(),month:'2026-07',status:'closed'}:method==='PUT'?{...data(),month:url.slice(5),version:9,body}:{...data(),month:url.slice(5)});
  fireEvent.click(screen.getByRole('button',{name:'За несколько месяцев'}));
  const dialog=await screen.findByRole('dialog',{name:'Сумма за несколько месяцев'});
  fireEvent.change(within(dialog).getByLabelText('Как вносить сумму'),{target:{value:'divide'}});
  fireEvent.change(within(dialog).getByLabelText('Общая сумма за период, ₽'),{target:{value:'100'}});
  fireEvent.change(within(dialog).getByLabelText('Документ или основание'),{target:{value:'Декларация за квартал'}});
  expect(within(dialog).getByText(/33,33.*33,33.*33,34/)).toBeTruthy();
  fireEvent.click(within(dialog).getByRole('button',{name:'Проверить месяцы'}));
  fireEvent.click(await within(dialog).findByRole('button',{name:'Сохранить в 2 мес.'}));
  await within(dialog).findByText(/2026-09/,{selector:'span'});
  await vi.waitFor(()=>expect(vi.mocked(api).mock.calls.filter(call=>call[1]==='PUT')).toHaveLength(2));
  const puts=vi.mocked(api).mock.calls.filter(call=>call[1]==='PUT') as [string,string,{custom_articles:null;lines:{code:string;amount:string|null;mode:string;source_note:string;verified:boolean}[]}][];
  expect(puts.map(call=>call[0])).toEqual(['/pnl/2026-08','/pnl/2026-09']);
  expect(puts.map(call=>call[2].lines.find(line=>line.code==='taxes'))).toEqual([{code:'taxes',mode:'replace',amount:'33.33',source_note:'Декларация за квартал',verified:false,source_proof:null,allocation:null},{code:'taxes',mode:'replace',amount:'33.34',source_note:'Декларация за квартал',verified:false,source_proof:null,allocation:null}]);
  expect(puts.every(call=>call[2].custom_articles===null)).toBe(true);
  expect(await within(dialog).findByText(/Пропущен · месяц закрыт/)).toBeTruthy();
 });
 it('parses pasted Excel rows and CSV, matching articles by name and skipping a header',()=>{
  const rows=parsePnlTable('Статья\tСумма\tОснование\nНачисленные налоги месяца\t48 000,50\tДекларация\nамортизация;1200;Расчёт\nНеизвестно\t1\nСебестоимость продаж\tабв',data(),[{id:'a1',name:'Сертификация',parent_code:'company_opex',active:true,version:1}],short);
  expect(rows.map(row=>[row.line,row.error??'ok',row.amount])).toEqual([[2,'ok','48000.50'],[3,'Статья не найдена','1200'],[4,'Статья не найдена','1'],[5,'Сумма не распознана','абв']]);
  expect(parsePnlTable('Сертификация;150,10;Акт',data(),[{id:'a1',name:'Сертификация',parent_code:'company_opex',active:true,version:1}],short)[0].target).toMatchObject({article:{id:'a1'}});
 });
 it('counts months and kopecks exactly',()=>{
  expect(monthsBetween('2026-11','2027-02')).toEqual(['2026-11','2026-12','2027-01','2027-02']);
  expect(shiftMonth('2026-01',-1)).toBe('2025-12');
  expect(cents('1 234,5')).toBe(123450n);expect(cents('-0,01')).toBe(-1n);expect(cents('1,005')).toBeNull();
 });
});

it('does not silently skip an unknown first row or confuse a custom article with a base label',()=>{
 const value=data();
 expect(parsePnlTable('Неизвестная статья;10,01;Акт',value,[],short)[0].error).toBe('Статья не найдена');
 const catalog=[{id:'own',name:'Выручка от продаж',parent_code:'sales',active:true,version:1}];
 expect(parsePnlTable('Выручка от продаж;10,01;Акт',value,catalog,short)[0].error).toMatch(/неоднозначно/);
 expect(parsePnlTable('custom:own;10,01;Акт',value,catalog,short)[0].target).toMatchObject({article:{id:'own'}});
 expect(parsePnlTable('sales;"1 234,01";"Акт; за месяц"',value,[],short)[0]).toMatchObject({amount:'1234.01',note:'Акт; за месяц'});
});
