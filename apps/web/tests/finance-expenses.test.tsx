import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {Expenses} from '../features/finance/Expenses';
import {OpexJournal} from '../features/finance/OpexJournal';
import {useState} from 'react';
import {opexAmount,opexMoney,type OpexEntry,type OpexReport} from '../features/finance/opex';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({permissions:['finance.read','finance.write']}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../features/finance/FinancialChart',()=>({FinancialChart:()=> <div>График расходов</div>}));
vi.mock('../ui/PeriodPicker',()=>({usePeriod:()=>'',PeriodPicker:()=>null}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/finance/CashWorkspace',()=>({CashWorkspace:()=>null}));
vi.mock('../features/finance/FinanceMonthPicker',()=>({FinanceMonthPicker:()=>null}));
const entry:OpexEntry={id:'expense',day:'2026-10-17',amount:'123.45',category:'Аренда',note:'Офис',version:3,created_by:'owner'};
const empty:OpexReport={since:'2026-10-01',until:'2026-10-31',count:0,total:'0.00',months:1,monthly_average:'0.00',categories:[],suggestions:[],items:[],pagination:{offset:0,limit:100,total:0,has_more:false}};
const report:OpexReport={...empty,count:1,total:'123.45',monthly_average:'123.45',categories:[{category:'Аренда',amount:'123.45',count:1}],suggestions:['Аренда','Сервисы'],items:[entry],pagination:{...empty.pagination,total:1}};
const ledger={since:'2026-01-01',until:'2026-10-31',total:'-45',summary:{debits:'100',credits:'55',net_expense:'45',operations:3,unmatched:0},articles:[{key:'ads',label:'Реклама',amount:'-60'},{key:'compensation',label:'Компенсации',amount:'15'}],unmatched:0,imports:[{id:'r',source:'Счёт логистики',channel:'WB',account:'Кабинет',rows:1,unmatched:0,revision:1,updated_at:'2026-10-17'}],policies:[]};
function LegacyJournal(){const [open,setOpen]=useState(false);return <>{session.permissions.includes('finance.write')&&<button onClick={()=>setOpen(true)}>Добавить расход</button>}<OpexJournal createOpen={open} onCreateClose={()=>setOpen(false)} onAdd={()=>setOpen(true)}/></>}
function show(page=false){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{page?<Expenses/>:<LegacyJournal/>}</QueryClientProvider>)}
beforeEach(()=>{session.permissions=['finance.read','finance.write'];vi.mocked(api).mockReset().mockImplementation(async(path)=>path.startsWith('/v2/finance/opex')?report:ledger)});
const add=()=>fireEvent.click(screen.getAllByRole('button',{name:'Добавить расход'})[0]);
function fill(){fireEvent.change(screen.getByLabelText('Дата расхода'),{target:{value:'2026-10-17'}});fireEvent.change(screen.getByLabelText('Сумма, ₽'),{target:{value:'123,45'}});fireEvent.change(screen.getByLabelText('Статья'),{target:{value:' Аренда '}});fireEvent.change(screen.getByLabelText('Комментарий'),{target:{value:'Офис'}})}
describe('operating expense journal',()=>{
 it('keeps exact cents beyond JavaScript numeric precision and rejects invalid values',()=>{
  expect(opexAmount('1234567890123456,79')).toBe('1234567890123456.79');expect(opexMoney('1234567890123456.79').replace(/\s/g,'')).toBe('1234567890123456,79₽');
  for(const value of ['1.001','-10','Infinity','0','1e9','12345678901234567.89'])expect(()=>opexAmount(value)).toThrow();
 });
 it('keeps the compatible operating journal with exact totals and category suggestions',async()=>{
  show();await screen.findByRole('region',{name:'Операционные расходы'});expect(api).toHaveBeenCalledWith('/v2/finance/opex?offset=0');expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('/ledger/'))).toBe(false);
  add();expect(screen.getByLabelText('Статья').tagName).toBe('INPUT');expect(screen.getByLabelText('Статья').getAttribute('required')).not.toBeNull();expect(screen.getByLabelText('Сумма, ₽').getAttribute('inputMode')).toBe('decimal');expect(document.querySelector('datalist option[value=Сервисы]')).toBeTruthy();
 });
 it('creates a comma amount in the new journal, never in the marketplace ledger',async()=>{
  vi.mocked(api).mockImplementation(async(path,method)=>method==='POST'?entry:path.includes('/opex')?report:ledger);show();await screen.findByRole('region',{name:'Операционные расходы'});add();fill();fireEvent.click(screen.getByRole('button',{name:'Сохранить расход'}));await screen.findByText('Расход сохранён.');
  const write=vi.mocked(api).mock.calls.find(([,method])=>method==='POST')!;expect(write[0]).toBe('/v2/finance/opex');expect(write[2]).toMatchObject({day:'2026-10-17',amount:'123.45',category:'Аренда',note:'Офис'});expect(write[2]).toHaveProperty('id');
 });
 it('shows required fields and validates a blank article and invalid amount without writes',async()=>{
  show();await screen.findByRole('region',{name:'Операционные расходы'});add();const form=screen.getByRole('dialog').querySelector('form')!;expect(form.checkValidity()).toBe(false);fireEvent.submit(form);expect(await screen.findByText('Укажите дату и статью расхода.')).toBeTruthy();fill();fireEvent.change(screen.getByLabelText('Сумма, ₽'),{target:{value:'1.001'}});fireEvent.submit(form);expect(await screen.findByText('Укажите положительную сумму, не более двух знаков после запятой.')).toBeTruthy();expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
 it('keeps draft and original version on a 409 instead of overwriting another edit',async()=>{
  vi.mocked(api).mockImplementation(async(_path,method)=>{if(method==='PATCH')throw Object.assign(Error('Конфликт'),{status:409});return report});show();await screen.findByRole('region',{name:'Операционные расходы'});const menu=screen.getByLabelText('Действия с расходом: Аренда');fireEvent.click(menu);fireEvent.click(screen.getByRole('menuitem',{name:'Изменить'}));fireEvent.change(screen.getByLabelText('Сумма, ₽'),{target:{value:'125,50'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить расход'}));await screen.findByText('Запись изменили — обновите');expect(screen.getByLabelText('Сумма, ₽')).toHaveProperty('value','125,50');expect(screen.getByRole('button',{name:'Сохранить расход'})).toHaveProperty('disabled',true);expect(vi.mocked(api).mock.calls.find(([,method])=>method==='PATCH')?.[2]).toMatchObject({version:3,amount:'125.50'});
 });
 it('retries an uncertain POST with the same identity and payload',async()=>{
  let calls=0;vi.mocked(api).mockImplementation(async(_path,method)=>{if(method==='POST'){if(++calls===1)throw Error('Связь прервана');return entry}return report});show();await screen.findByRole('region',{name:'Операционные расходы'});add();fill();fireEvent.click(screen.getByRole('button',{name:'Сохранить расход'}));await screen.findByText('Связь прервана');expect((screen.getByLabelText('Сумма, ₽').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);fireEvent.click(screen.getByRole('button',{name:'Повторить сохранение'}));await screen.findByText('Расход сохранён.');const writes=vi.mocked(api).mock.calls.filter(([,method])=>method==='POST');expect(writes).toHaveLength(2);expect(writes[1][2]).toEqual(writes[0][2]);
 });
 it('requires a delete confirmation and passes its exact version',async()=>{
  vi.mocked(api).mockImplementation(async(path,method)=>method==='DELETE'?{deleted:true}:path.includes('/opex')?report:ledger);show();await screen.findByRole('region',{name:'Операционные расходы'});fireEvent.click(screen.getByLabelText('Действия с расходом: Аренда'));fireEvent.click(screen.getByRole('menuitem',{name:'Удалить'}));expect(vi.mocked(api).mock.calls.some(([,method])=>method==='DELETE')).toBe(false);fireEvent.click(within(screen.getByRole('dialog',{name:'Удалить расход'})).getByRole('button',{name:'Удалить расход'}));await screen.findByText('Расход удалён из журнала и итогов.');expect(api).toHaveBeenCalledWith('/v2/finance/opex/expense?version=3','DELETE');
 });
 it('shows the empty state with a create action and no misleading zero indicators',async()=>{
  vi.mocked(api).mockResolvedValue(empty);show();await screen.findByText('Операционных расходов пока нет');expect(screen.queryByRole('region',{name:'Операционные расходы'})).toBeNull();expect(screen.getAllByRole('button',{name:'Добавить расход'}).length).toBeGreaterThan(0);
 });
 it('hides all writes for a finance reader',async()=>{
  session.permissions=['finance.read'];show();await screen.findByRole('region',{name:'Операционные расходы'});expect(screen.queryByRole('button',{name:'Добавить расход'})).toBeNull();expect(screen.queryByLabelText('Действия с расходом: Аренда')).toBeNull();
 });
 it('retains the old deductions overview and source search behind its own tabs',async()=>{
  show(true);fireEvent.click(screen.getByRole('button',{name:'Удержания площадок'}));await screen.findByText('График расходов');expect(Array.from(document.querySelectorAll('[data-ui=metric-value]')).map(el=>el.textContent?.replace(/\s/g,''))).toEqual(['100₽','55₽','45₽','0']);fireEvent.click(screen.getByRole('button',{name:'Источники'}));await screen.findByText('Счёт логистики');fireEvent.change(screen.getByRole('textbox',{name:'Поиск источника расходов'}),{target:{value:'не существует'}});expect(screen.getByText('Источники не найдены')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Сбросить поиск'}));expect(screen.getByText('Счёт логистики')).toBeTruthy();
 });
});
